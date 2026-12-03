"""Consistent SQLite backup/verification and non-destructive restore copies."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4
import os
import sqlite3
from zipfile import ZipFile, ZIP_DEFLATED

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.db.session import make_engine
from app.exports.workbook import export_league
from app.models import League, LeagueSeason, Player, SeasonGame, SimulationCheckpoint
from app.services.activity import record_activity
from app.services.league import DomainError, LeagueService, write_transaction
from app.simulation.game import ENGINE_VERSION


def verify_database(path: Path) -> dict:
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as connection:
        if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("SQLite integrity validation failed")
        if connection.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("SQLite foreign-key validation failed")
        tables = [row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        counts = {name: connection.execute('SELECT count(*) FROM "' + name.replace('"', '""') + '"').fetchone()[0] for name in tables}
        if "leagues" not in counts or "alembic_version" not in counts:
            raise ValueError("This is not a migrated league database")
        return {"valid": True, "table_counts": counts}


class CheckpointService:
    def __init__(self, factory: sessionmaker[Session], data_dir: Path):
        self.factory = factory
        self.data_dir = data_dir.resolve()

    def target(self, folder: str, name: str) -> Path:
        directory = (self.data_dir / folder).resolve()
        if not directory.is_relative_to(self.data_dir):
            raise DomainError("Checkpoint directory resolves outside the configured data directory")
        directory.mkdir(parents=True, exist_ok=True)
        return directory / name

    @staticmethod
    def reserve(path: Path) -> None:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.close(descriptor)

    @staticmethod
    def boundary_available(session: Session, league: League, number: int, phase: str) -> bool:
        season = session.scalar(select(LeagueSeason).where(LeagueSeason.league_id == league.id, LeagueSeason.season == number))
        if season is None:
            return False
        if phase in ("founding", "season_start"):
            return not session.scalar(select(SeasonGame.id).where(SeasonGame.season_id == season.id, SeasonGame.played_at.is_not(None)).limit(1))
        if phase == "end_regular":
            if season.status == "regular_complete":
                return True
            return season.status == "playoffs_running" and not session.scalar(select(SeasonGame.id).where(SeasonGame.season_id == season.id, SeasonGame.competition == "playoffs", SeasonGame.played_at.is_not(None)).limit(1))
        if phase == "end_playoffs":
            return season.status == "playoffs_complete"
        if phase == "end_offseason":
            return season.status == "offseason_complete" and league.current_season == number + 1 and not session.scalar(select(LeagueSeason.id).where(LeagueSeason.league_id == league.id, LeagueSeason.season == number + 1))
        return False

    def create(self, league_id: int, season: int, phase: str, seed: int = 0) -> SimulationCheckpoint:
        with self.factory() as session, write_transaction(session):
            league = LeagueService(session).require(League, league_id)
            existing = session.scalar(select(SimulationCheckpoint).where(SimulationCheckpoint.league_id == league_id, SimulationCheckpoint.season == season, SimulationCheckpoint.phase == phase, SimulationCheckpoint.validation_status.in_(["verified", "pending"])).order_by(SimulationCheckpoint.id.desc()))
            if existing and existing.validation_status == "verified":
                path = Path(existing.database_backup_path).resolve()
                if not path.is_relative_to(self.data_dir) or not path.is_file():
                    raise DomainError("The recorded checkpoint file is missing or outside the configured data directory")
                verify_database(path)
                return existing
            if existing:
                created = existing.created_at.replace(tzinfo=timezone.utc) if existing.created_at.tzinfo is None else existing.created_at
                if datetime.now(timezone.utc) - created < timedelta(minutes=5):
                    raise DomainError("A checkpoint is being prepared. Retry after it finishes.")
                existing.validation_status = "failed"
            if not self.boundary_available(session, league, season, phase):
                raise DomainError("This historical boundary has already advanced; its original checkpoint cannot be fabricated from later state")
            path = self.target("backups", f"league-{league_id}-season-{season}-{phase}-{uuid4().hex}.sqlite3")
            recorded = session.scalar(select(LeagueSeason).where(LeagueSeason.league_id == league_id, LeagueSeason.season == season))
            checkpoint = SimulationCheckpoint(league_id=league_id, season=season, phase=phase, engine_version=recorded.engine_version, random_seed=recorded.random_seed, database_backup_path=str(path), validation_status="pending")
            session.add(checkpoint)
            session.flush()
            checkpoint_id = checkpoint.id
        try:
            self.reserve(path)
            with self.factory() as session:
                source = session.get_bind().raw_connection()
                try:
                    with sqlite3.connect(path) as destination:
                        source.driver_connection.backup(destination)
                finally:
                    source.close()
            verify_database(path)
            with sqlite3.connect(path) as copy:
                copy.execute("UPDATE simulation_checkpoints SET validation_status='verified' WHERE id=?", (checkpoint_id,))
            # Export from the copied database, so the workbook matches the
            # checkpoint snapshot even if another tab changes the live league.
            engine = make_engine("sqlite:///" + path.as_posix())
            try:
                with Session(engine) as snapshot, path.with_suffix(".xlsx").open("xb") as output:
                    output.write(export_league(snapshot, league_id).getvalue())
                    with ZipFile(path.with_suffix(".assets.zip"), "x", compression=ZIP_DEFLATED) as assets:
                        references = set(snapshot.scalars(select(Player.portrait_path).where(Player.portrait_path.is_not(None))))
                        for reference in references:
                            if reference.startswith("/portraits/"):
                                source_asset = (self.data_dir / reference.lstrip("/")).resolve()
                                if source_asset.is_relative_to(self.data_dir) and source_asset.is_file():
                                    assets.write(source_asset, arcname=reference.lstrip("/"))
            finally:
                engine.dispose()
            with self.factory() as session, write_transaction(session):
                checkpoint = session.get(SimulationCheckpoint, checkpoint_id)
                checkpoint.validation_status = "verified"
                league = session.get(League, league_id)
                record_activity(session, "checkpoint_created", f"A verified season {season} checkpoint was created at {phase}.", league=league)
                return checkpoint
        except Exception as error:
            with self.factory() as session, write_transaction(session):
                session.get(SimulationCheckpoint, checkpoint_id).validation_status = "failed"
            raise DomainError(f"Checkpoint creation failed ({type(error).__name__}); the phase is preserved and can be retried", 503) from None

    def restore_copy(self, league_id: int, checkpoint_id: int) -> tuple[Path, dict]:
        with self.factory() as session:
            checkpoint = LeagueService(session).require(SimulationCheckpoint, checkpoint_id)
            if checkpoint.league_id != league_id:
                raise DomainError("Checkpoint not found in this league", 404)
            if checkpoint.validation_status != "verified":
                raise DomainError("Only verified checkpoints can be restored")
            source_path = Path(checkpoint.database_backup_path).resolve()
            if not source_path.is_relative_to(self.data_dir) or not source_path.is_file():
                raise DomainError("Checkpoint file is unavailable in this data directory")
        before = verify_database(source_path)
        restored_root = self.target("restored", f"checkpoint-{checkpoint_id}-{uuid4().hex}")
        restored_root.mkdir()
        destination = restored_root / "league.sqlite3"
        self.reserve(destination)
        with sqlite3.connect(source_path.as_uri() + "?mode=ro", uri=True) as source, sqlite3.connect(destination) as target:
            source.backup(target)
        report = verify_database(destination)
        if before["table_counts"] != report["table_counts"]:
            raise DomainError("Restored row counts do not match the checkpoint", 503)
        # Archived files belong to the original data directory. Retain receipt
        # provenance, but allow the restored fork to establish its own copies.
        with sqlite3.connect(destination) as restored:
            restored.execute("UPDATE simulation_checkpoints SET validation_status='not_copied'")
        restored_assets = 0
        archive = source_path.with_suffix(".assets.zip")
        if archive.is_file():
            with ZipFile(archive) as assets:
                if assets.testzip() is not None:
                    raise DomainError("Checkpoint portrait archive failed validation", 503)
                for info in assets.infolist():
                    asset = (restored_root / info.filename).resolve()
                    if not info.filename.startswith("portraits/") or not asset.is_relative_to(restored_root.resolve()) or info.is_dir():
                        raise DomainError("Checkpoint portrait archive contains an invalid asset path", 503)
                    asset.parent.mkdir(parents=True, exist_ok=True)
                    with assets.open(info) as source, asset.open("xb") as target:
                        while chunk := source.read(65536):
                            target.write(chunk)
                    restored_assets += 1
        report["portrait_assets_restored"] = restored_assets
        report["checkpoint_receipts"] = "Original archive receipts retained as not_copied; this restored fork will create its own verified boundary checkpoints."
        return destination, report
