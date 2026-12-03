"""Isolated, synthetic full-cycle endurance. Never opens the live database.

Run from repository root: .venv/Scripts/python.exe scripts/endurance.py --seasons 50
Injuries are disabled by default to isolate lifecycle persistence. Pass --injuries
for the approved injury model; a missing legal replacement must stop the run.
Retirement/development remain enabled. No provider calls are made.
Resume a stopped run with --resume <isolated-run-directory>. Create a STOP file
in that directory to pause a new process at the next completed-season boundary;
remove STOP before resuming. Still-running reports cannot be resumed concurrently.
"""
import argparse
from datetime import datetime, timezone
import importlib.machinery as machinery
import json
import hashlib
from pathlib import Path
import sys
import sqlite3
from uuid import uuid4

# Application Control may forbid installed optional native accelerators. Prefer
# packaged Python sources for this verification process without changing files.
sys.path_hooks.insert(0, machinery.FileFinder.path_hook((machinery.SourceFileLoader, machinery.SOURCE_SUFFIXES), (machinery.ExtensionFileLoader, machinery.EXTENSION_SUFFIXES), (machinery.SourcelessFileLoader, machinery.BYTECODE_SUFFIXES)))
sys.path_importer_cache.clear()
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend" / "tests")]

from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from app.core.config import Settings
from app.main import create_app
from app.models import DraftProspect, DraftSelection, Franchise, GeneralManager, League, LeagueRulesVersion, Player, PlayerAttributes, PlayoffSeries, RosterMembership, SeasonGame, SimulationCheckpoint, WorkflowJob
from app.schemas.jobs import OffseasonJobRequest
from app.schemas.seasons import RunPhase
from app.schemas.transactions import ProspectApproval, ProspectCreate
from app.services.checkpoints import verify_database
from app.services.league import LeagueService
from app.services.offseason import OffseasonService
from app.services.seasons import RulesService, SeasonService
from app.services.workflows import WorkflowService
from app.simulation.policy import POSITIONS, RulesProposal
from app.simulation.standings import validate_season
from conftest import migration_config, player_payload
from test_full_cycle import build_league


class PauseEndurance(Exception):
    pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seasons", type=int, choices=(1, 5, 10, 50), default=None)
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--resume", type=Path, help="Existing isolated .runtime/endurance directory; never a live database")
    parser.add_argument("--injuries", action="store_true")
    args = parser.parse_args()
    scratch_root = (ROOT / ".runtime" / "endurance").resolve()
    if args.resume:
        data = args.resume.resolve()
        if not data.is_relative_to(scratch_root) or data == scratch_root:
            parser.error("Resume target must be one isolated run directory under .runtime/endurance")
        report = json.loads((data / "report.json").read_text(encoding="utf-8"))
        if report.get("kind") != "synthetic_database_full_cycle" or Path(report["database"]).resolve() != data / "league.sqlite3":
            parser.error("Resume metadata does not identify this isolated test database")
        if report["status"] == "running":
            parser.error("This report is still running. Stop only at a safe boundary before resume.")
        args.seasons = args.seasons or report["requested_seasons"]
        if args.seasons < report["completed_seasons"]:
            parser.error("Requested milestone precedes already completed seasons")
        report["requested_seasons"] = args.seasons
        if "seed" not in report:
            with sqlite3.connect((data / "league.sqlite3").as_uri() + "?mode=ro", uri=True) as connection:
                first_seed = connection.execute("SELECT random_seed FROM league_seasons WHERE season=1").fetchone()
            if first_seed is None:
                parser.error("Original seed is unavailable; cannot safely resume")
            report["seed"] = first_seed[0] - 1
        if args.injuries and not report["injuries_enabled"]:
            parser.error("An existing run must retain its original injury configuration")
        if args.seed is not None and args.seed != report["seed"]:
            parser.error("An existing endurance run must retain its original seed")
        args.seed = report["seed"]
        args.injuries = report["injuries_enabled"]
        report.setdefault("source_snapshots", [{"from_season": 1, "through_season": report["completed_seasons"], "note": "Original process snapshot before the established-FA draft repair; exact source fingerprint was not captured."}])
        report["source_snapshots"][-1]["through_season"] = report["completed_seasons"]
        if report.get("pause_reason"):
            report.setdefault("pause_history", []).append({"after_season": report["completed_seasons"], "reason": report.pop("pause_reason")})
    else:
        args.seasons, args.seed = args.seasons or 1, args.seed if args.seed is not None else 91
        data = scratch_root / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid4().hex[:8])
        data.mkdir(parents=True)
        report = {"kind": "synthetic_database_full_cycle", "requested_seasons": args.seasons, "completed_seasons": 0, "seed": args.seed, "injuries_enabled": args.injuries, "retirement_enabled": True, "provider": "none", "database": str(data / "league.sqlite3"), "seasons": [], "status": "running", "limitations": ["Synthetic commissioner-approved test characters and prospects only; no live AI or browser QA.", "Injuries disabled to isolate persistence unless --injuries is passed."]}
    source_files = ("app/services/offseason.py", "app/services/workflows.py", "app/services/seasons.py", "app/services/trades.py", "app/agents/deterministic.py", "app/simulation/game.py", "app/simulation/legacy_v3.py", "app/services/game_summaries.py", "app/exports/workbook.py", "app/services/gm_careers.py", "app/services/newsroom.py")
    report.setdefault("source_snapshots", []).append({"from_season": report["completed_seasons"] + 1, "loaded_at": datetime.now(timezone.utc).isoformat(), "files_sha256": {name: hashlib.sha256((ROOT / "backend" / name).read_bytes()).hexdigest() for name in source_files}})
    report["status"] = "running"
    report.pop("error", None)
    url = "sqlite:///" + (data / "league.sqlite3").as_posix()
    command.upgrade(migration_config(url), "head")
    app = create_app(Settings(data_dir=data, openai_api_key=None, ai_model="", _env_file=None), database_url=url)
    output = data / "report.json"
    def save():
        output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("Report: " + str(output), flush=True)
    save()
    try:
        with TestClient(app) as client:
            factory = app.state.session_factory
            if args.resume:
                with factory() as session:
                    leagues = list(session.scalars(select(League)))
                    if len(leagues) != 1:
                        raise RuntimeError("An endurance database must contain exactly one synthetic league")
                    league = {"id": leagues[0].id}
                    teams = [{"id": row.id} for row in session.scalars(select(Franchise).where(Franchise.league_id == league["id"], Franchise.active.is_(True)).order_by(Franchise.id))]
            else:
                league, teams = build_league(client)
            if args.injuries and not args.resume:
                # New reviewed test proposal, never edits an approved version.
                with factory() as session:
                    rules = RulesService(session).submit(league["id"], RulesProposal().payload())
                    rules = RulesService(session).calibrate(league["id"], rules.id)
                    rules_id, fingerprint = rules.id, rules.fingerprint
                from app.schemas.seasons import RulesApproval
                with factory() as session:
                    RulesService(session).approve(league["id"], rules_id, RulesApproval(fingerprint=fingerprint, franchises_reviewed=True, characters_reviewed=True, ratings_reviewed=True, test_season_reviewed=True))
            seasons = SeasonService(factory, data)
            workflow = WorkflowService(factory, app.state.settings)
            with factory() as session:
                retired_ever = set(session.scalars(select(Player.id).where(Player.career_status == "retired")))
            for number in range(report["completed_seasons"] + 1, args.seasons + 1):
                if (data / "STOP").exists():
                    raise PauseEndurance("STOP file requested a pause at a completed-season boundary")
                with factory() as session:
                    already_advanced = session.get(League, league["id"]).current_season > number
                if not already_advanced:
                    print(f"Season {number}: regular season", flush=True)
                    request = RunPhase(expected_season=number, request_key=uuid4(), seed=args.seed + number)
                    regular = seasons.run(league["id"], "regular", request)
                    if regular.status != "complete":
                        raise RuntimeError(f"Season {number} regular blocked: {regular.result}")
                    playoffs = seasons.run(league["id"], "playoffs", request.model_copy(update={"request_key": uuid4()}))
                    if playoffs.status != "complete":
                        raise RuntimeError(f"Season {number} playoffs blocked: {playoffs.result}")
                    with factory() as session:
                        service = OffseasonService(session)
                        service.begin(league["id"], request.model_copy(update={"request_key": uuid4()}))
                        service.prepare_development(league["id"])
                        # One synthetic candidate for each position. The real GM
                        # chooses exactly one; nothing is signed outside the draft.
                        for team in teams:
                            for position in POSITIONS:
                                name = f"Endurance Rookie {number}-{team['id']}-{position}"
                                if session.scalar(select(DraftProspect.id).where(DraftProspect.league_id == league["id"], DraftProspect.season == number + 1, DraftProspect.profile["name"].as_string() == name)):
                                    continue
                                profile = player_payload(f"Endurance Rookie {number}-{team['id']}-{position}", position)
                                prospect = service.create_prospect(league["id"], ProspectCreate(eligible_franchise_id=team["id"], profile=profile))
                                service.approve_prospect(league["id"], prospect.id, ProspectApproval(eligibility_confirmed=True, ratings_confirmed=True, notes="Approved synthetic endurance fixture."))
                    print(f"Season {number}: autonomous reviewed offseason", flush=True)
                    job = workflow.create(league["id"], OffseasonJobRequest(expected_season=number, request_key=uuid4(), seed=args.seed + number, generation_mode="reviewed"))
                    if job.status in ("blocked", "cancelled"):
                        workflow.resume(league["id"], job.id)
                    workflow.run(job.id)
                if already_advanced:
                    with factory() as session:
                        pending = session.scalar(select(WorkflowJob).where(WorkflowJob.league_id == league["id"], WorkflowJob.season == number, WorkflowJob.kind == "offseason"))
                    if pending and pending.status in ("blocked", "cancelled"):
                        workflow.resume(league["id"], pending.id)
                        workflow.run(pending.id)
                with factory() as session:
                    job = session.scalar(select(WorkflowJob).where(WorkflowJob.league_id == league["id"], WorkflowJob.season == number, WorkflowJob.kind == "offseason"))
                    if job is None:
                        raise RuntimeError("An advanced endurance season is missing its workflow receipt")
                    if job.status != "complete":
                        raise RuntimeError(f"Season {number} offseason blocked at {job.stage_index}: {job.error}")
                    season = seasons.season(session, league["id"], number)
                    games = seasons.completed_games(session, season.id)
                    issues = validate_season(seasons.season_team_ids(session, season.id), games)
                    assert not issues, issues
                    assert len(games) == 640
                    series = list(session.scalars(select(PlayoffSeries).where(PlayoffSeries.season_id == season.id)))
                    assert len(series) == 7 and all(row.winner_franchise_id for row in series)
                    assert session.scalar(select(func.count()).select_from(DraftSelection).where(DraftSelection.league_id == league["id"], DraftSelection.season == number + 1)) == 16
                    players = list(session.scalars(select(Player)))
                    assert not any(player.id in retired_ever and player.career_status != "retired" for player in players)
                    retired_ever |= {player.id for player in players if player.career_status == "retired"}
                    assert len({player.identity_key for player in players}) == len(players)
                    for team in teams:
                        roster = LeagueService(session).repo.roster(team["id"])
                        assert 6 <= len(roster) <= 9
                        assert session.scalar(select(func.count()).select_from(GeneralManager).where(GeneralManager.current_franchise_id == team["id"], GeneralManager.job_status == "active")) == 1
                        seasons.lineup(session, session.get(Franchise, team["id"]), type("NextSeason", (), {"id": -1, "season": number + 1})())
                    assert session.get(League, league["id"]).current_season == number + 1
                    assert session.scalar(select(func.count()).select_from(PlayerAttributes).where(PlayerAttributes.season == 1)) == 144
                    checkpoints = list(session.scalars(select(SimulationCheckpoint).where(SimulationCheckpoint.league_id == league["id"], SimulationCheckpoint.season == number, SimulationCheckpoint.validation_status == "verified")))
                    assert {row.phase for row in checkpoints} >= {"end_regular", "end_playoffs", "end_offseason"}
                    assert session.execute(text("PRAGMA foreign_key_check")).all() == []
                    assert session.execute(text("PRAGMA integrity_check")).scalar() == "ok"
                    record = {"season": number, "regular_games": len(games), "playoff_series": len(series), "goals_per_team_game": round(sum(sum(game.score()) for game in games) / 1280, 3), "retired_players": len(retired_ever), "checkpoints": len(checkpoints), "valid": True}
                report["seasons"].append(record)
                report["completed_seasons"] = number
                save()
                print(json.dumps(record), flush=True)
            report["status"] = "complete"
    except PauseEndurance as error:
        report["status"] = "paused"
        report["pause_reason"] = str(error)
        print(str(error), flush=True)
    except Exception as error:
        report["status"] = "blocked"
        report["error"] = str(error)
        print("BLOCKED: " + str(error), flush=True)
    finally:
        app.state.engine.dispose()
        save()
    return 0 if report["status"] in ("complete", "paused") else 1


if __name__ == "__main__":
    raise SystemExit(main())
