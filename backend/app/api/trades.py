from fastapi import APIRouter, Query
from sqlalchemy import select

from app.agents.deterministic import ScoutedPlayer
from app.api.routes import DB, Limit, Offset
from app.models import DraftProspect, DraftSelection, Franchise, League, TradeNegotiationRecord
from app.schemas.transactions import TradeCreate, TradeOut
from app.services.activity import record_activity
from app.services.league import DomainError, LeagueService, write_transaction
from app.services.offseason import OffseasonService
from app.services.trades import TradeService, gm_agent

router = APIRouter(prefix="/api/v1")


@router.get("/leagues/{league_id}/trades", response_model=list[TradeOut])
def trades(league_id: int, db: DB, offset: Offset = 0, limit: Limit = 50):
    LeagueService(db).require(League, league_id)
    return db.scalars(select(TradeNegotiationRecord).where(TradeNegotiationRecord.league_id == league_id).order_by(TradeNegotiationRecord.id.desc()).offset(offset).limit(limit)).all()


@router.post("/leagues/{league_id}/trades", response_model=TradeOut, status_code=201)
def propose_trade(league_id: int, data: TradeCreate, db: DB):
    return TradeService(db).create(league_id, data)


@router.post("/leagues/{league_id}/trades/{trade_id}/negotiate", response_model=TradeOut)
def negotiate_trade(league_id: int, trade_id: int, db: DB):
    return TradeService(db).negotiate(league_id, trade_id)


@router.post("/leagues/{league_id}/trades/{trade_id}/execute", response_model=TradeOut)
def execute_trade(league_id: int, trade_id: int, db: DB):
    return TradeService(db).execute(league_id, trade_id)


@router.post("/leagues/{league_id}/agents/propose-trades", response_model=list[TradeOut])
def autonomous_trade_proposals(league_id: int, db: DB, limit: int = Query(default=4, ge=1, le=8)):
    return TradeService(db).autonomous_proposals(league_id, limit)


@router.post("/franchises/{franchise_id}/gm-lineup-plan")
def gm_lineup_plan(franchise_id: int, db: DB):
    with write_transaction(db):
        service = LeagueService(db)
        agent = gm_agent(db, franchise_id)
        evaluation = agent.evaluate_team(franchise_id)
        decision = agent.choose_roster(evaluation)
        memberships = {member.player_id: member for member in service.repo.roster(franchise_id)}
        team = service.require(Franchise, franchise_id)
        record_activity(db, "gm_lineup_reviewed", "The general manager prepared a lineup recommendation for commissioner review.", league=service.require(League, team.league_id), franchise_id=franchise_id, gm_id=agent.gm_id)
        return {"assignments": [{"player_id": player_id, "membership_id": memberships[player_id].id, "assigned_position": position} for player_id, position in decision.assignments], "rationale": decision.rationale, "needs": list(evaluation.needs)}


@router.post("/leagues/{league_id}/draft/gm-recommendation")
def gm_draft_recommendation(league_id: int, db: DB):
    with write_transaction(db):
        service = OffseasonService(db)
        league = service.league(league_id)
        order = service.draft_order(league)
        picks = db.scalars(select(DraftSelection.id).where(DraftSelection.league_id == league_id, DraftSelection.season == league.current_season + 1)).all()
        if len(picks) >= 16:
            raise DomainError("This annual draft is complete")
        team_id = order[len(picks)]
        agent = gm_agent(db, team_id)
        prospects = db.scalars(select(DraftProspect).where(DraftProspect.league_id == league_id, DraftProspect.season == league.current_season + 1, DraftProspect.eligible_franchise_id == team_id, DraftProspect.status == "approved")).all()
        if not prospects:
            raise DomainError("Approve eligible prospects for the selecting franchise before asking its GM to choose")
        for prospect in prospects:
            profile = prospect.profile
            agent.players[-prospect.id] = ScoutedPlayer(-prospect.id, profile["primary_position"], tuple(profile["secondary_positions"]), profile["overall_rating"], profile["potential_rating"], 0, profile["character_universe"])
        decision = agent.choose_draft(tuple(-prospect.id for prospect in prospects))
        record_activity(db, "gm_draft_reviewed", "The selecting GM recommended an approved prospect for commissioner review.", league=league, franchise_id=team_id, gm_id=agent.gm_id)
        return {"prospect_id": -decision.prospect_id, "franchise_id": team_id, "selection_number": len(picks) + 1, "rationale": decision.rationale}
