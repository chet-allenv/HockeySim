from dataclasses import asdict
import logging
from types import SimpleNamespace
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from sqlalchemy import func, select

from app.api.routes import DB, Limit, Offset
from app.models import League, LeagueOperation, LeagueRulesVersion, LeagueSeason, PlayerInjury, PlayoffSeries, RosterMembership, SeasonGame, SimulationCheckpoint
from app.schemas.seasons import CalendarAdvance, GameOut, OperationOut, RulesApproval, RulesOut, RulesSubmission, RunPhase, SeasonOut, SeriesGameOut, SeriesOut
from app.services.league import DomainError, LeagueService, write_transaction
from app.services.newsroom import archive_workflow_report
from app.services.seasons import RulesService, SeasonService
from app.services.workflows import ensure_no_active_job
from app.services.analytics import indexed_statistics
from app.simulation.game import SUPPORTED_ENGINE_VERSIONS, PlayedGame, RatedPlayer, TeamLineup, simulate_game
from app.simulation.policy import RulesProposal
from app.simulation.standings import aggregate_players, standings, validate_season
from app.simulation.calendar import regular_season_end_date, season_start_date

router = APIRouter(prefix="/api/v1")


@router.get("/rules/proposed-defaults")
def proposed_defaults():
    return {"status": "proposed_not_approved", "proposal": RulesProposal().payload(), "notes": [
        "The proposed format is 16 teams, two conferences, and a 40-game regular season.",
        "Opponent balancing, tiebreakers, home ice, overtime, draft order and progression values are proposals for commissioner review.",
        "Season 1 starts on September 1, 2000. Each new season advances one in-game year; regular-season games run from September through March.",
        "A balanced home/away schedule is proposed; schedule rounds are spread across the in-game regular-season window.",
        "Playoff home ice follows regular-season ranking with a 2-2-1-1-1 pattern and unlimited sudden-death overtime (a safety limit rejects unresolved runs).",
        "Regular overtime is followed by paired best-of-three shootout attempts and sudden death. The deciding team goal is excluded from individual/goalie statistics.",
        "The draft has no pick trades, and contracts/salary caps are not active in this proposed version.",
        "Morale and consistency affect game form; injury proneness scales injury risk. They remain distinct public season traits with neutral initial defaults of 50.",
        "Each GM has a separate persisted private preference profile seeded from their identity and public philosophy; exact preferences and valuations stay out of ordinary API responses.",
    ]}


@router.get("/leagues/{league_id}/rules", response_model=list[RulesOut])
def league_rules(league_id: int, db: DB):
    LeagueService(db).require(League, league_id)
    return db.scalars(select(LeagueRulesVersion).where(LeagueRulesVersion.league_id == league_id).order_by(LeagueRulesVersion.version.desc())).all()


@router.post("/leagues/{league_id}/rules", response_model=RulesOut, status_code=201)
def propose_rules(league_id: int, data: RulesSubmission, db: DB):
    return RulesService(db).submit(league_id, data.proposal)


@router.post("/leagues/{league_id}/rules/{rules_id}/approve", response_model=RulesOut)
def approve_rules(league_id: int, rules_id: int, data: RulesApproval, db: DB):
    return RulesService(db).approve(league_id, rules_id, data)


@router.post("/leagues/{league_id}/rules/{rules_id}/calibrate", response_model=RulesOut)
def calibrate_rules(league_id: int, rules_id: int, db: DB):
    return RulesService(db).calibrate(league_id, rules_id)


@router.get("/leagues/{league_id}/seasons", response_model=list[SeasonOut])
def seasons(league_id: int, db: DB):
    LeagueService(db).require(League, league_id)
    return db.scalars(select(LeagueSeason).where(LeagueSeason.league_id == league_id).order_by(LeagueSeason.season.desc())).all()


@router.get("/leagues/{league_id}/operations", response_model=list[OperationOut])
def operations(league_id: int, db: DB):
    LeagueService(db).require(League, league_id)
    return db.scalars(select(LeagueOperation).where(LeagueOperation.league_id == league_id).order_by(LeagueOperation.id.desc())).all()


@router.post("/leagues/{league_id}/run/{action}", response_model=OperationOut)
def run_phase(league_id: int, action: Literal["regular", "playoffs"], data: RunPhase, request: Request):
    result = SeasonService(request.app.state.session_factory, request.app.state.settings.data_dir).run(league_id, action, data)
    if result.status == "complete":
        publish_phase_recap(request, league_id, result.season, action)
    return result


@router.post("/leagues/{league_id}/calendar/advance", response_model=OperationOut)
def advance_calendar(league_id: int, data: CalendarAdvance, request: Request, db: DB):
    ensure_no_active_job(db, league_id)
    already_complete = db.scalar(select(LeagueOperation).where(LeagueOperation.league_id == league_id, LeagueOperation.season == data.expected_season, LeagueOperation.action == "regular"))
    already_complete = bool(already_complete and already_complete.status == "complete")
    db.rollback()
    result = SeasonService(request.app.state.session_factory, request.app.state.settings.data_dir).advance_calendar(league_id, data)
    if result.status == "complete" and not already_complete:
        with request.app.state.session_factory() as session:
            season = SeasonService.season(session, league_id, result.season)
            available = request.app.state.settings.data_dir is not None
            seed = season.random_seed
        if available:
            from app.services.checkpoints import CheckpointService
            CheckpointService(request.app.state.session_factory, request.app.state.settings.data_dir).create(league_id, result.season, "end_regular", seed)
        publish_phase_recap(request, league_id, result.season, "regular")
    return result


def publish_phase_recap(request: Request, league_id: int, season: int, phase: str) -> None:
    """Publish after a manual phase has committed its results."""
    try:
        with request.app.state.session_factory() as session, write_transaction(session):
            archive_workflow_report(session, SimpleNamespace(league_id=league_id, season=season, kind=phase))
        request.app.state.workflow_runner.submit_phase_recap(league_id, season, phase, getattr(request.app.state, "ai_provider", None))
    except Exception as error:
        logging.getLogger(__name__).error("Could not publish %s recap for season %s (%s)", phase, season, type(error).__name__)


def get_season(db, league_id, number):
    LeagueService(db).require(League, league_id)
    return SeasonService.season(db, league_id, number)


@router.get("/leagues/{league_id}/seasons/{number}/standings")
def season_standings(league_id: int, number: int, db: DB):
    season = get_season(db, league_id, number)
    return standings(SeasonService.season_team_ids(db, season.id), SeasonService.completed_games(db, season.id))


@router.get("/leagues/{league_id}/seasons/{number}/statistics")
def season_statistics(league_id: int, number: int, db: DB, competition: Literal["regular", "playoffs"] = "regular"):
    season = get_season(db, league_id, number)
    return indexed_statistics(db, league_id, competition, season.id)


@router.get("/leagues/{league_id}/seasons/{number}/games", response_model=list[GameOut])
def season_games(league_id: int, number: int, db: DB, offset: Offset = 0, limit: Limit = 50, competition: Literal["regular", "playoffs"] = "regular"):
    season = get_season(db, league_id, number)
    games = db.scalars(select(SeasonGame).where(SeasonGame.season_id == season.id, SeasonGame.competition == competition).order_by(SeasonGame.game_number).offset(offset).limit(limit)).all()
    result = []
    for game in games:
        played = PlayedGame.from_payload(game.payload) if game.payload else None
        home, away = played.score() if played else (None, None)
        result.append(GameOut(id=game.id, competition=game.competition, game_number=game.game_number, schedule_round=game.schedule_round, scheduled_date=game.scheduled_date, series_id=game.series_id, home_franchise_id=game.home_franchise_id, away_franchise_id=game.away_franchise_id, home_goals=home, away_goals=away, decision=played.decision if played else None, played_at=game.played_at))
    return result


@router.get("/leagues/{league_id}/seasons/{number}/calendar")
def season_calendar(league_id: int, number: int, db: DB):
    season = get_season(db, league_id, number)
    league = LeagueService(db).require(League, league_id)
    games = db.scalars(select(SeasonGame).where(SeasonGame.season_id == season.id, SeasonGame.competition == "regular").order_by(SeasonGame.scheduled_date, SeasonGame.game_number)).all()
    result = []
    for game in games:
        played = PlayedGame.from_payload(game.payload) if game.payload else None
        home, away = played.score() if played else (None, None)
        result.append(GameOut(id=game.id, competition=game.competition, game_number=game.game_number, schedule_round=game.schedule_round, scheduled_date=game.scheduled_date, series_id=game.series_id, home_franchise_id=game.home_franchise_id, away_franchise_id=game.away_franchise_id, home_goals=home, away_goals=away, decision=played.decision if played else None, played_at=game.played_at))
    if league.current_season == number:
        current_date = league.current_date
    else:
        current_date = db.scalar(select(func.max(SeasonGame.scheduled_date)).where(SeasonGame.season_id == season.id, SeasonGame.played_at.is_not(None))) or season_start_date(number)
    return {"season": season.season, "status": season.status, "current_date": current_date, "start_date": season_start_date(number), "regular_season_end_date": regular_season_end_date(number), "games": result}


@router.get("/leagues/{league_id}/seasons/{number}/playoffs", response_model=list[SeriesOut])
def season_playoffs(league_id: int, number: int, db: DB):
    season = get_season(db, league_id, number)
    result = []
    for series in db.scalars(select(PlayoffSeries).where(PlayoffSeries.season_id == season.id).order_by(PlayoffSeries.round_number, PlayoffSeries.series_number)):
        games = db.scalars(select(SeasonGame).where(SeasonGame.series_id == series.id, SeasonGame.played_at.is_not(None)).order_by(SeasonGame.game_number)).all()
        played_games = [PlayedGame.from_payload(game.payload) for game in games]
        wins = [game.winner_id for game in played_games]
        scores = [SeriesGameOut(id=record.id, game_number=index, scheduled_date=record.scheduled_date, home_franchise_id=record.home_franchise_id, away_franchise_id=record.away_franchise_id, home_goals=played.score()[0], away_goals=played.score()[1], decision=played.decision) for index, (record, played) in enumerate(zip(games, played_games), start=1)]
        result.append(SeriesOut(id=series.id, round_number=series.round_number, series_number=series.series_number, home_franchise_id=series.home_franchise_id, away_franchise_id=series.away_franchise_id, winner_franchise_id=series.winner_franchise_id, home_wins=wins.count(series.home_franchise_id), away_wins=wins.count(series.away_franchise_id), games=scores))
    return result


@router.get("/leagues/{league_id}/seasons/{number}/validation")
def season_validation(league_id: int, number: int, db: DB):
    season = get_season(db, league_id, number)
    rule = db.get(LeagueRulesVersion, season.rules_id)
    policy = RulesProposal.from_payload(rule.proposal)
    issues = validate_season(SeasonService.season_team_ids(db, season.id), SeasonService.completed_games(db, season.id), policy.regular_games)
    return {"valid": not issues, "issues": issues, "engine_version": season.engine_version}


@router.get("/games/{game_id}/events")
def game_events(game_id: int, db: DB):
    game = LeagueService(db).require(SeasonGame, game_id)
    return (game.payload or {"status": "scheduled", "events": [], "home_id": game.home_franchise_id, "away_id": game.away_franchise_id}) | {"id": game.id, "competition": game.competition, "game_number": game.game_number, "scheduled_date": game.scheduled_date, "random_seed": game.random_seed}


@router.post("/games/{game_id}/replay")
def replay_game(game_id: int, db: DB):
    game = LeagueService(db).require(SeasonGame, game_id)
    if not game.payload:
        raise DomainError("This game has not been played")
    def lineup(value):
        return TeamLineup(value["id"], {slot: RatedPlayer(**player) for slot, player in value["starters"].items()}, tuple(RatedPlayer(**player) for player in value["bench"]))
    season = db.get(LeagueSeason, game.season_id)
    if season.engine_version not in SUPPORTED_ENGINE_VERSIONS:
        raise DomainError("Use the recorded engine version to replay this historical game")
    rules = db.get(LeagueRulesVersion, season.rules_id)
    inputs = game.payload["inputs"]
    result = simulate_game(lineup(inputs["home"]), lineup(inputs["away"]), game.random_seed, RulesProposal.from_payload(rules.proposal), game.competition == "playoffs", engine_version=season.engine_version)
    return {"matches": result == PlayedGame.from_payload(game.payload), "engine_version": season.engine_version}


@router.get("/leagues/{league_id}/injuries")
def injuries(league_id: int, db: DB):
    LeagueService(db).require(League, league_id)
    rows = db.execute(select(PlayerInjury, LeagueSeason.season).join(LeagueSeason).where(LeagueSeason.league_id == league_id).order_by(PlayerInjury.id.desc())).all()
    result = []
    for injury, season in rows:
        membership = db.scalar(select(RosterMembership).where(RosterMembership.player_id == injury.player_id, RosterMembership.franchise_id == injury.franchise_id, RosterMembership.end_date.is_(None)).order_by(RosterMembership.id.desc()))
        result.append({"id": injury.id, "player_id": injury.player_id, "franchise_id": injury.franchise_id, "season": season, "game_id": injury.game_id, "remaining_games": injury.remaining_games, "description": injury.description, "injured_reserve": bool(membership and membership.injured_reserve), "replacement_player_id": injury.replacement_player_id})
    return result


@router.get("/leagues/{league_id}/checkpoints")
def checkpoints(league_id: int, db: DB):
    LeagueService(db).require(League, league_id)
    records = db.scalars(select(SimulationCheckpoint).where(SimulationCheckpoint.league_id == league_id).order_by(SimulationCheckpoint.id.desc())).all()
    return [{"id": record.id, "season": record.season, "phase": record.phase, "created_at": record.created_at, "engine_version": record.engine_version, "random_seed": record.random_seed, "validation_status": record.validation_status} for record in records]


@router.post("/leagues/{league_id}/checkpoints/{checkpoint_id}/restore-copy")
def restore_checkpoint_copy(league_id: int, checkpoint_id: int, request: Request):
    from app.services.checkpoints import CheckpointService
    destination, report = CheckpointService(request.app.state.session_factory, request.app.state.settings.data_dir).restore_copy(league_id, checkpoint_id)
    folder = destination.parent.relative_to(request.app.state.settings.data_dir.resolve()).as_posix()
    return {"restored_filename": destination.name, "folder": folder, "validation": report, "live_database_changed": False, "activation": f"Stop the backend, set CHL_DATA_DIR to {destination.parent.as_posix()}, and restart to use the verified restored fork. The live database has not been overwritten."}
