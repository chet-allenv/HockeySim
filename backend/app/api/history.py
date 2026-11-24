from typing import Literal

from fastapi import APIRouter
from pydantic import Field, model_validator
from sqlalchemy import select

from app.api.routes import DB
from app.models import Franchise, GeneralManager, GeneralManagerTenure, League, LeagueSeason, Player, PlayerGameStatistics, SeasonAward, SeasonGame
from app.schemas import Name, Schema
from app.services.activity import record_activity
from app.services.analytics import STATISTICS, awards, career_leaders, historical_games, indexed_statistics, season_records
from app.services.league import DomainError, LeagueService, write_transaction
from app.services.seasons import SeasonService
from app.simulation.standings import aggregate_players

router = APIRouter(prefix="/api/v1")


class AwardCreate(Schema):
    season: int = Field(ge=1)
    competition: Literal["regular", "playoffs"]
    name: Name
    player_id: int | None = Field(default=None, gt=0)
    franchise_id: int | None = Field(default=None, gt=0)
    description: str = Field(default="", max_length=3000)

    @model_validator(mode="after")
    def one_winner(self):
        if (self.player_id is None) == (self.franchise_id is None):
            raise ValueError("Choose exactly one player or franchise winner")
        return self


def award_out(record):
    return {"id": record.id, "season": record.season, "competition": record.competition, "name": record.name, "player_id": record.player_id, "franchise_id": record.franchise_id, "description": record.description, "created_at": record.created_at}


@router.get("/leagues/{league_id}/history/records")
def records(league_id: int, db: DB, competition: Literal["regular", "playoffs"] = "regular"):
    LeagueService(db).require(League, league_id)
    return season_records(db, league_id, competition)


@router.get("/leagues/{league_id}/history/careers")
def careers(league_id: int, db: DB, competition: Literal["regular", "playoffs"] = "regular"):
    LeagueService(db).require(League, league_id)
    return career_leaders(db, league_id, competition)


@router.get("/leagues/{league_id}/awards")
def league_awards(league_id: int, db: DB):
    LeagueService(db).require(League, league_id)
    return [award_out(record) for record in awards(db, league_id)]


@router.post("/leagues/{league_id}/awards", status_code=201)
def grant_award(league_id: int, data: AwardCreate, db: DB):
    with write_transaction(db):
        service = LeagueService(db)
        league = service.require(League, league_id)
        season = SeasonService.season(db, league_id, data.season)
        if data.competition == "regular" and season.status == "regular_running" or data.competition == "playoffs" and season.status not in ("playoffs_complete", "offseason_running", "offseason_complete"):
            raise DomainError("Complete the selected competition before granting its awards")
        if data.player_id:
            service.require(Player, data.player_id)
            participants = {row["player_id"] for row in aggregate_players(historical_games(db, league_id, data.competition, season.id))}
            if data.player_id not in participants:
                raise DomainError("The award winner did not participate in this league competition")
        else:
            team = service.require(Franchise, data.franchise_id)
            if team.league_id != league.id or team.id not in SeasonService.season_team_ids(db, season.id):
                raise DomainError("The franchise did not participate in this league season")
        record = SeasonAward(league_id=league.id, **data.model_dump())
        db.add(record)
        db.flush()
        record_activity(db, "award_granted", f"The commissioner granted {record.name} for season {record.season} {record.competition}.", league=league, player_id=record.player_id, franchise_id=record.franchise_id)
        return award_out(record)


@router.get("/players/{player_id}/history")
def player_career_history(player_id: int, db: DB):
    LeagueService(db).require(Player, player_id)
    involved = db.scalars(select(LeagueSeason).join(SeasonGame).join(PlayerGameStatistics).where(PlayerGameStatistics.player_id == player_id).distinct().order_by(LeagueSeason.league_id, LeagueSeason.season)).all()
    rows = []
    totals = {competition: {key: 0 for key in STATISTICS} for competition in ("regular", "playoffs")}
    for season in involved:
        for competition in ("regular", "playoffs"):
            statistics = indexed_statistics(db, season.league_id, competition, season.id, player_id)
            if not statistics:
                continue
            row = statistics[0]
            rows.append({"league_id": season.league_id, "season": season.season, "competition": competition, **row})
            for key in STATISTICS:
                totals[competition][key] += row[key]
    for row in totals.values():
        row["save_percentage"] = round(row["saves"] / row["shots_against"], 4) if row["shots_against"] else 0
    executives = db.scalars(select(GeneralManager).where(GeneralManager.former_player_id == player_id)).all()
    return {"player_id": player_id, "seasons": rows, "career": totals, "executive_roles": [{"gm_id": gm.id, "name": gm.character_name, "executive_experience": gm.executive_experience, "current_franchise_id": gm.current_franchise_id, "job_status": gm.job_status} for gm in executives]}
