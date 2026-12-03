"""Independently reconcile a stopped synthetic endurance run; never opens live data.

Usage: .venv/Scripts/python.exe scripts/verify-endurance.py .runtime/endurance/RUN
Source database connections are read-only. The final checkpoint is restored into
an isolated copy under this run directory, without replacing canonical files.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import importlib.machinery as machinery
import json
from pathlib import Path
import sqlite3
import sys

sys.path_hooks.insert(0, machinery.FileFinder.path_hook((machinery.SourceFileLoader, machinery.SOURCE_SUFFIXES), (machinery.ExtensionFileLoader, machinery.EXTENSION_SUFFIXES), (machinery.SourcelessFileLoader, machinery.BYTECODE_SUFFIXES)))
sys.path_importer_cache.clear()
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker
from app.models import GeneralManager, GeneralManagerTenure, League, LeagueSeason, Player, RosterMembership, SeasonGame, SimulationCheckpoint, WorkflowJob
from app.services.analytics import indexed_statistics
from app.services.checkpoints import CheckpointService, verify_database
from app.services.game_summaries import event_game_summaries
from app.services.gm_careers import executive_season_participants
from app.services.seasons import SeasonService
from app.simulation.standings import aggregate_players


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_directory", type=Path)
    args = parser.parse_args()
    folder = args.run_directory.resolve()
    allowed = (ROOT / ".runtime" / "endurance").resolve()
    if not folder.is_relative_to(allowed) or folder == allowed:
        parser.error("Select one isolated endurance run under .runtime/endurance")
    run = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    if run["kind"] != "synthetic_database_full_cycle" or run["status"] == "running":
        parser.error("Wait for a stopped synthetic run before final verification")
    database = (folder / "league.sqlite3").resolve()
    if database != Path(run["database"]).resolve():
        parser.error("Run metadata references a different database")
    engine = create_engine("sqlite://", creator=lambda: sqlite3.connect(database.as_uri() + "?mode=ro", uri=True))
    factory = sessionmaker(engine, expire_on_commit=False)
    result = {"kind": "independent_full_event_persistence_verification", "started_at": datetime.now(timezone.utc).isoformat(), "verified_seasons": 0, "season_results": [], "valid": False, "run_status": run["status"], "source_snapshots": run.get("source_snapshots", []), "limitations": ["Synthetic test characters; injuries disabled in the main run; no live AI or browser QA."]}
    try:
        verify_database(database)
        with factory() as session:
            leagues = list(session.scalars(select(League)))
            assert len(leagues) == 1
            league = leagues[0]
            positions = {row.id: row.primary_position for row in session.scalars(select(Player))}
            seasons = list(session.scalars(select(LeagueSeason).where(LeagueSeason.league_id == league.id, LeagueSeason.season <= run["completed_seasons"]).order_by(LeagueSeason.season)))
            assert len(seasons) == run["completed_seasons"]
            summaries = event_game_summaries(session, league.id)
            by_id = {row["id"]: row for row in summaries}
            expected_gm_experience = Counter()
            scoring_rows = []
            for season in seasons:
                assert season.status == "offseason_complete"
                for competition in ("regular", "playoffs"):
                    games = SeasonService.completed_games(session, season.id, competition)
                    expected = {row["player_id"]: row for row in aggregate_players(games)}
                    actual = {row["player_id"]: row for row in indexed_statistics(session, league.id, competition, season.id)}
                    assert expected == actual, f"Season {season.season} {competition} event/indexed player totals disagree"
                expected_gm_experience.update(executive_season_participants(session, season))
                scoring_rows.extend(
                    row for row in indexed_statistics(session, league.id, "regular", season.id)
                    if positions.get(row["player_id"]) != "G"
                )
                from app.models import PlayoffSeries
                series_rows = list(session.scalars(select(PlayoffSeries).where(PlayoffSeries.season_id == season.id)))
                assert len(series_rows) == 7
                lengths = []
                for series in series_rows:
                    ids = list(session.scalars(select(SeasonGame.id).where(SeasonGame.series_id == series.id).order_by(SeasonGame.game_number)))
                    assert 4 <= len(ids) <= 7
                    wins = Counter()
                    for index, game_id in enumerate(ids):
                        row = by_id[game_id]
                        assert row["played_at"] is not None
                        winner = row["home_id"] if row["home_score"] > row["away_score"] else row["away_id"]
                        wins[winner] += 1
                        assert max(wins.values()) < 4 or index == len(ids) - 1
                    assert wins[series.winner_franchise_id] == 4 and max(wins.values()) == 4
                    lengths.append(len(ids))
                job = session.scalar(select(WorkflowJob).where(WorkflowJob.league_id == league.id, WorkflowJob.season == season.season, WorkflowJob.kind == "offseason"))
                assert job and job.status == "complete"
                result["season_results"].append({"season": season.season, "regular_and_playoff_player_totals_reconcile": True, "series_lengths": lengths})
                result["verified_seasons"] += 1
                print(f"Verified event/indexed totals and series for season {season.season}", flush=True)
            skater_seasons = len(scoring_rows)
            result["managed_roster_scoring_distribution"] = {
                "basis": "persisted regular-season per-player totals reconciled against all recorded event payloads above",
                "skater_seasons": skater_seasons,
                "at_least_100_points": sum(row["points"] >= 100 for row in scoring_rows),
                "at_least_50_goals": sum(row["goals"] >= 50 for row in scoring_rows),
                "at_least_60_goals": sum(row["goals"] >= 60 for row in scoring_rows),
                "maximum_points": max((row["points"] for row in scoring_rows), default=0),
                "maximum_goals": max((row["goals"] for row in scoring_rows), default=0),
                "share_100_point": round(sum(row["points"] >= 100 for row in scoring_rows) / skater_seasons, 4) if skater_seasons else 0,
                "share_50_goal": round(sum(row["goals"] >= 50 for row in scoring_rows) / skater_seasons, 4) if skater_seasons else 0,
            }
            # Synthetic founding executives begin at experience zero. Each
            # receives exactly one credit for each actual season participated.
            for gm in session.scalars(select(GeneralManager)):
                assert gm.executive_experience == expected_gm_experience[gm.id]
            assert session.scalar(select(func.count()).select_from(GeneralManagerTenure).where(GeneralManagerTenure.ended_at.is_(None))) == 16
            assert session.scalar(select(func.count()).select_from(Player).join(RosterMembership).where(Player.career_status == "retired", RosterMembership.end_date.is_(None))) == 0
            final_number = run["completed_seasons"]
            assert league.current_season == final_number + 1
            founding = session.scalar(select(SimulationCheckpoint).where(SimulationCheckpoint.league_id == league.id, SimulationCheckpoint.phase == "founding", SimulationCheckpoint.validation_status == "verified"))
            latest = session.scalar(select(SimulationCheckpoint).where(SimulationCheckpoint.league_id == league.id, SimulationCheckpoint.season == final_number, SimulationCheckpoint.phase == "end_offseason", SimulationCheckpoint.validation_status == "verified"))
            assert founding and latest
            founding_path, checkpoint_id, league_id = Path(founding.database_backup_path).resolve(), latest.id, league.id
            assert founding_path.is_relative_to(folder), "Founding archive is outside this isolated run"
        with sqlite3.connect(founding_path.resolve().as_uri() + "?mode=ro", uri=True) as original, sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as final:
            for table in ("player_attributes", "goalie_attributes"):
                original_rows = original.execute(f'SELECT * FROM "{table}" WHERE season=1 ORDER BY player_id').fetchall()
                final_rows = final.execute(f'SELECT * FROM "{table}" WHERE season=1 ORDER BY player_id').fetchall()
                assert original_rows == final_rows, f"Historical {table} changed after founding"
                result["founding_" + table + "_rows_unchanged"] = len(final_rows)
        restored, validation = CheckpointService(factory, folder).restore_copy(league_id, checkpoint_id)
        assert validation["valid"]
        with sqlite3.connect(restored.as_uri() + "?mode=ro", uri=True) as copy:
            assert copy.execute("SELECT current_season FROM leagues WHERE id=?", (league_id,)).fetchone()[0] == run["completed_seasons"] + 1
            result["restored_game_count"] = copy.execute("SELECT count(*) FROM season_games WHERE played_at IS NOT NULL").fetchone()[0]
        result["restored_checkpoint"] = str(restored)
        result["restoration_valid"] = True
        result["valid"] = True
    except Exception as error:
        result["error"] = str(error)
        print("VERIFICATION FAILED: " + str(error), flush=True)
    finally:
        engine.dispose()
        result["finished_at"] = datetime.now(timezone.utc).isoformat()
        destination = folder / "final-verification.json"
        destination.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(str(destination), flush=True)
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
