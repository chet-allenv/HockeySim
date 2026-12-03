from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.exports.workbook import export_league
from app.models import CommissionerActivity, Franchise, GeneralManager, GeneralManagerTenure, League, Player, PlayerAttributes, PlayerGameStatistics, RosterMembership, SeasonAward, WorkflowJob
from app.repositories.directory import DirectoryRepository
from app.schemas import FranchiseCreate, FranchiseOut, FranchisePatch, GMCreate, GMOut, LeagueCreate, LeagueOut, PlayerCreate, PlayerOut, PlayerPatch, Position, RosterOut, ValidationReport
from app.services.league import LeagueService
from app.schemas import AssignmentResult, LineupUpdate, RosterAssignment
from app.services.roster import RosterService
from app.schemas import ActivityOut, GMAppointment, GMAppointmentResult, GMTenureOut
from app.services.general_managers import GeneralManagerService

router = APIRouter(prefix="/api/v1")


def get_session(request: Request):
    with request.app.state.session_factory() as session:
        yield session


DB = Annotated[Session, Depends(get_session)]
Offset = Annotated[int, Query(ge=0)]
Limit = Annotated[int, Query(ge=1, le=100)]


@router.get("/health")
def health(db: DB):
    db.execute(text("SELECT 1"))
    # Query a migrated table so an uninitialized database is not marked healthy.
    db.execute(select(League.id).limit(1))
    db.execute(select(GeneralManagerTenure.id).limit(1))
    db.execute(select(CommissionerActivity.id).limit(1))
    db.execute(select(PlayerGameStatistics.id).limit(1))
    db.execute(select(SeasonAward.id).limit(1))
    db.execute(select(WorkflowJob.id).limit(1))
    db.execute(select(Player.morale, PlayerAttributes.consistency).select_from(Player).join(PlayerAttributes).limit(1))
    return {"status": "ok", "database": "connected", "version": "0.1.0"}


@router.get("/leagues", response_model=list[LeagueOut])
def leagues(db: DB, offset: Offset = 0, limit: Limit = 50):
    return DirectoryRepository(db).list(League, offset, limit)


@router.post("/leagues", response_model=LeagueOut, status_code=201)
def create_league(data: LeagueCreate, db: DB):
    return LeagueService(db).create_league(data)


@router.get("/leagues/{entity_id}", response_model=LeagueOut)
def league(entity_id: int, db: DB):
    return LeagueService(db).require(League, entity_id)


@router.get("/leagues/{entity_id}/validation", response_model=ValidationReport)
def validation(entity_id: int, db: DB):
    return LeagueService(db).validation(entity_id)


@router.post("/leagues/{entity_id}/conferences/assign-defaults")
def assign_default_conferences(entity_id: int, db: DB):
    return LeagueService(db).assign_default_conferences(entity_id)


@router.get("/activity", response_model=list[ActivityOut])
def all_activity(db: DB, offset: Offset = 0, limit: Limit = 50):
    return DirectoryRepository(db).activity(offset=offset, limit=limit)


@router.get("/leagues/{entity_id}/activity", response_model=list[ActivityOut])
def league_activity(entity_id: int, db: DB, offset: Offset = 0, limit: Limit = 50):
    LeagueService(db).require(League, entity_id)
    return DirectoryRepository(db).activity(league_id=entity_id, offset=offset, limit=limit)


@router.get("/leagues/{entity_id}/summary")
def summary(entity_id: int, db: DB):
    LeagueService(db).require(League, entity_id)
    team_ids = select(Franchise.id).where(Franchise.league_id == entity_id)
    return {
        "franchise_count": db.scalar(select(func.count()).select_from(Franchise).where(Franchise.league_id == entity_id, Franchise.active.is_(True))),
        "active_player_count": db.scalar(select(func.count(func.distinct(Player.id))).join(RosterMembership).where(RosterMembership.franchise_id.in_(team_ids), RosterMembership.end_date.is_(None), RosterMembership.roster_status == "active", Player.career_status == "active")),
        "assigned_gm_count": db.scalar(select(func.count()).select_from(GeneralManager).where(GeneralManager.current_franchise_id.in_(team_ids), GeneralManager.job_status == "active")),
    }


@router.get("/leagues/{entity_id}/export")
def export(entity_id: int, db: DB):
    return StreamingResponse(export_league(db, entity_id), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": f'attachment; filename="league-{entity_id}.xlsx"'})


@router.get("/franchises", response_model=list[FranchiseOut])
def franchises(db: DB, offset: Offset = 0, limit: Limit = 50, league_id: int | None = None):
    repo = DirectoryRepository(db)
    return [repo.franchise_out(team) for team in repo.list(Franchise, offset, limit, league_id=league_id)]


@router.post("/franchises", response_model=FranchiseOut, status_code=201)
def create_franchise(data: FranchiseCreate, db: DB):
    team = LeagueService(db).create_franchise(data)
    return DirectoryRepository(db).franchise_out(team)


@router.delete("/franchises/{entity_id}")
def delete_franchise(entity_id: int, db: DB):
    return LeagueService(db).delete_franchise(entity_id)


@router.get("/franchises/{entity_id}", response_model=FranchiseOut)
def franchise(entity_id: int, db: DB):
    return DirectoryRepository(db).franchise_out(LeagueService(db).require(Franchise, entity_id))


@router.patch("/franchises/{entity_id}", response_model=FranchiseOut)
def patch_franchise(entity_id: int, data: FranchisePatch, db: DB):
    return DirectoryRepository(db).franchise_out(LeagueService(db).patch_franchise(entity_id, data))


@router.get("/franchises/{entity_id}/roster", response_model=list[RosterOut])
def roster(entity_id: int, db: DB):
    LeagueService(db).require(Franchise, entity_id)
    return DirectoryRepository(db).roster(entity_id)


@router.put("/franchises/{entity_id}/lineup", response_model=list[RosterOut])
def update_lineup(entity_id: int, data: LineupUpdate, db: DB):
    return RosterService(db).update_lineup(entity_id, data)


@router.get("/franchises/{entity_id}/roster-history", response_model=list[RosterOut])
def franchise_roster_history(entity_id: int, db: DB, offset: Offset = 0, limit: Limit = 50):
    LeagueService(db).require(Franchise, entity_id)
    return DirectoryRepository(db).roster_history(franchise_id=entity_id, offset=offset, limit=limit)


@router.put("/franchises/{entity_id}/general-manager", response_model=GMAppointmentResult)
def appoint_general_manager(entity_id: int, data: GMAppointment, db: DB):
    return GeneralManagerService(db).appoint(entity_id, data)


@router.get("/franchises/{entity_id}/gm-history", response_model=list[GMTenureOut])
def franchise_gm_history(entity_id: int, db: DB, offset: Offset = 0, limit: Limit = 50):
    LeagueService(db).require(Franchise, entity_id)
    return DirectoryRepository(db).gm_tenures(franchise_id=entity_id, offset=offset, limit=limit)


@router.get("/franchises/{entity_id}/activity", response_model=list[ActivityOut])
def franchise_activity(entity_id: int, db: DB, offset: Offset = 0, limit: Limit = 50):
    LeagueService(db).require(Franchise, entity_id)
    return DirectoryRepository(db).activity(franchise_id=entity_id, offset=offset, limit=limit)


@router.get("/players", response_model=list[PlayerOut])
def players(db: DB, offset: Offset = 0, limit: Limit = 50, search: Annotated[str | None, Query(max_length=120)] = None, position: Position | None = None, status: Literal["active", "retired"] | None = None, franchise_id: int | None = None):
    repo = DirectoryRepository(db)
    return [repo.player_out(p) for p in repo.players(offset, limit, search, position, status, franchise_id)]


@router.post("/players", response_model=PlayerOut, status_code=201)
def create_player(data: PlayerCreate, db: DB):
    return DirectoryRepository(db).player_out(LeagueService(db).create_player(data))


@router.get("/players/{entity_id}", response_model=PlayerOut)
def player(entity_id: int, db: DB):
    return DirectoryRepository(db).player_out(LeagueService(db).require(Player, entity_id))


@router.patch("/players/{entity_id}", response_model=PlayerOut)
def patch_player(entity_id: int, data: PlayerPatch, db: DB):
    return DirectoryRepository(db).player_out(LeagueService(db).patch_player(entity_id, data))


@router.put("/players/{entity_id}/roster", response_model=AssignmentResult)
def assign_player(entity_id: int, data: RosterAssignment, db: DB):
    return RosterService(db).assign(entity_id, data)


@router.get("/players/{entity_id}/roster-history", response_model=list[RosterOut])
def player_roster_history(entity_id: int, db: DB, offset: Offset = 0, limit: Limit = 50):
    LeagueService(db).require(Player, entity_id)
    return DirectoryRepository(db).roster_history(player_id=entity_id, offset=offset, limit=limit)


@router.get("/general-managers", response_model=list[GMOut])
def gms(db: DB, offset: Offset = 0, limit: Limit = 50, franchise_id: int | None = None):
    return DirectoryRepository(db).list(GeneralManager, offset, limit, current_franchise_id=franchise_id)


@router.post("/general-managers", response_model=GMOut, status_code=201)
def create_gm(data: GMCreate, db: DB):
    return LeagueService(db).create_gm(data)


@router.get("/general-managers/{entity_id}", response_model=GMOut)
def gm(entity_id: int, db: DB):
    return LeagueService(db).require(GeneralManager, entity_id)


@router.get("/general-managers/{entity_id}/tenures", response_model=list[GMTenureOut])
def gm_tenures(entity_id: int, db: DB, offset: Offset = 0, limit: Limit = 50):
    LeagueService(db).require(GeneralManager, entity_id)
    return DirectoryRepository(db).gm_tenures(gm_id=entity_id, offset=offset, limit=limit)


@router.get("/general-managers/{entity_id}/activity", response_model=list[ActivityOut])
def gm_activity(entity_id: int, db: DB, offset: Offset = 0, limit: Limit = 50):
    LeagueService(db).require(GeneralManager, entity_id)
    return db.scalars(select(CommissionerActivity).where(CommissionerActivity.gm_id == entity_id).order_by(CommissionerActivity.id.desc()).offset(offset).limit(limit)).all()
