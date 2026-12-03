from fastapi import APIRouter, Query, Request
from sqlalchemy import select

from app.api.routes import DB
from app.api.seasons import publish_phase_recap
from app.models import DevelopmentReview, DraftProspect, DraftSelection, Franchise, League, LeagueOperation, LeagueSeason, Player, RosterMembership
from app.repositories.directory import DirectoryRepository
from app.schemas import PlayerOut
from app.schemas.seasons import OperationOut, RunPhase
from app.schemas.transactions import DevelopmentApproval, DevelopmentBatch, DraftPickRequest, FreeAgentSigning, PlayerRelease, ProspectApproval, ProspectCreate
from app.services.checkpoints import CheckpointService
from app.services.league import DomainError, LeagueService
from app.services.offseason import OffseasonService
from app.services.seasons import SeasonService
from app.simulation.standings import standings
from app.schemas.jobs import JobOut, OffseasonJobRequest
from app.api.jobs import schedule, service as workflow_service

router = APIRouter(prefix="/api/v1")


@router.post("/leagues/{league_id}/offseason/automate", response_model=JobOut, status_code=202, deprecated=True)
def automate_offseason(league_id: int, data: RunPhase, request: Request):
    """Compatibility alias: automation now returns a durable, pollable job."""
    job_request = OffseasonJobRequest(expected_season=data.expected_season, request_key=data.request_key, seed=data.seed, generation_mode="ai")
    return schedule(request, workflow_service(request).create(league_id, job_request))


def prospect_out(prospect):
    return {"id": prospect.id, "league_id": prospect.league_id, "season": prospect.season, "eligible_franchise_id": prospect.eligible_franchise_id, "profile": prospect.profile, "status": prospect.status, "approval_notes": prospect.approval_notes}


def selection_out(selection):
    return {"id": selection.id, "season": selection.season, "selection_number": selection.selection_number, "franchise_id": selection.franchise_id, "prospect_id": selection.prospect_id, "player_id": selection.player_id, "ratings_at_selection": selection.ratings_at_selection}


@router.post("/leagues/{league_id}/offseason/open", response_model=OperationOut)
def open_offseason(league_id: int, data: RunPhase, request: Request):
    factory = request.app.state.session_factory
    with factory() as session:
        LeagueService(session).require(League, league_id)
        season = SeasonService.season(session, league_id, data.expected_season)
        if season.status not in ("playoffs_complete", "offseason_running", "offseason_complete"):
            raise DomainError("Complete the playoffs before creating an end-of-playoffs checkpoint")
        seed = season.random_seed
    CheckpointService(factory, request.app.state.settings.data_dir).create(league_id, data.expected_season, "end_playoffs", seed)
    with factory() as session:
        return OffseasonService(session).begin(league_id, data)


@router.post("/leagues/{league_id}/offseason/prepare-development")
def prepare_development(league_id: int, db: DB):
    records = OffseasonService(db).prepare_development(league_id)
    return [{"id": record.id, "player_id": record.player_id, "proposal": record.proposal, "status": record.status} for record in records]


@router.get("/leagues/{league_id}/offseason/development")
def development(league_id: int, db: DB):
    league = LeagueService(db).require(League, league_id)
    season = db.scalar(select(LeagueSeason).where(LeagueSeason.league_id == league.id, LeagueSeason.season == league.current_season))
    if not season:
        return []
    records = db.scalars(select(DevelopmentReview).where(DevelopmentReview.season_id == season.id).order_by(DevelopmentReview.id)).all()
    return [{"id": record.id, "player_id": record.player_id, "proposal": record.proposal, "status": record.status} for record in records]


@router.post("/leagues/{league_id}/offseason/development/{review_id}/approve")
def approve_development(league_id: int, review_id: int, data: DevelopmentApproval, db: DB):
    record = OffseasonService(db).approve_development(league_id, review_id, data)
    return {"id": record.id, "player_id": record.player_id, "proposal": record.proposal, "status": record.status}


@router.post("/leagues/{league_id}/offseason/development/approve-all")
def approve_all_development(league_id: int, data: DevelopmentBatch, db: DB):
    records = OffseasonService(db).approve_development_batch(league_id, data)
    return [{"id": record.id, "player_id": record.player_id, "proposal": record.proposal, "status": record.status} for record in records]


@router.get("/leagues/{league_id}/draft")
def draft(league_id: int, db: DB, season: int | None = Query(default=None, ge=1)):
    league = LeagueService(db).require(League, league_id)
    entering = season or league.current_season + 1
    previous = db.scalar(select(LeagueSeason).where(LeagueSeason.league_id == league.id, LeagueSeason.season == entering - 1))
    order = []
    if previous:
        order = [row["franchise_id"] for row in reversed(standings(SeasonService.season_team_ids(db, previous.id), SeasonService.completed_games(db, previous.id)))]
    prospects = db.scalars(select(DraftProspect).where(DraftProspect.league_id == league.id, DraftProspect.season == entering).order_by(DraftProspect.id)).all()
    picks = db.scalars(select(DraftSelection).where(DraftSelection.league_id == league.id, DraftSelection.season == entering).order_by(DraftSelection.selection_number)).all()
    return {"season": entering, "order": order, "prospects": [prospect_out(p) for p in prospects], "selections": [selection_out(p) for p in picks], "next_selection_number": len(picks) + 1 if len(picks) < 16 else None}


@router.post("/leagues/{league_id}/draft/prospects", status_code=201)
def create_prospect(league_id: int, data: ProspectCreate, db: DB):
    return prospect_out(OffseasonService(db).create_prospect(league_id, data))


@router.post("/leagues/{league_id}/draft/prospects/{prospect_id}/approve")
def approve_prospect(league_id: int, prospect_id: int, data: ProspectApproval, db: DB):
    return prospect_out(OffseasonService(db).approve_prospect(league_id, prospect_id, data))


@router.post("/leagues/{league_id}/draft/select")
def select_prospect(league_id: int, data: DraftPickRequest, db: DB):
    return selection_out(OffseasonService(db).pick(league_id, data))


@router.get("/leagues/{league_id}/free-agents", response_model=list[PlayerOut])
def free_agents(league_id: int, db: DB):
    LeagueService(db).require(League, league_id)
    historical_ids = select(RosterMembership.player_id).join(Franchise).where(Franchise.league_id == league_id)
    current_ids = select(RosterMembership.player_id).where(RosterMembership.end_date.is_(None))
    players = db.scalars(select(Player).where(Player.id.in_(historical_ids), Player.id.not_in(current_ids), Player.career_status == "active").order_by(Player.id)).all()
    return [DirectoryRepository(db).player_out(player) for player in players]


@router.post("/leagues/{league_id}/free-agents/sign", response_model=PlayerOut)
def sign_free_agent(league_id: int, data: FreeAgentSigning, db: DB):
    return DirectoryRepository(db).player_out(OffseasonService(db).sign(league_id, data))


@router.post("/leagues/{league_id}/free-agents/release", response_model=PlayerOut)
def release_player(league_id: int, data: PlayerRelease, db: DB):
    return DirectoryRepository(db).player_out(OffseasonService(db).release(league_id, data))


@router.post("/leagues/{league_id}/offseason/advance", response_model=OperationOut)
def advance_season(league_id: int, data: RunPhase, request: Request):
    factory = request.app.state.session_factory
    with factory() as session:
        result = OffseasonService(session).advance(league_id, data)
    CheckpointService(factory, request.app.state.settings.data_dir).create(league_id, data.expected_season, "end_offseason", data.seed)
    publish_phase_recap(request, league_id, data.expected_season, "offseason")
    return result
