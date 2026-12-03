"""Start the local backend; optionally use installed pure-Python accelerators."""
import argparse
import importlib.machinery as machinery
from pathlib import Path
import os
import sys
import json
import sqlite3
from datetime import datetime, timezone
from uuid import uuid4

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--source-first", action="store_true", help="Prefer installed Python sources when optional compiled SQLAlchemy modules are unavailable")
parser.add_argument("--port", type=int, default=8000)
parser.add_argument("--migrate-only", action="store_true", help="Back up an existing schema before upgrading; do not start a server")
args = parser.parse_args()
if args.source_first:
    sys.path_hooks.insert(0, machinery.FileFinder.path_hook(
        (machinery.SourceFileLoader, machinery.SOURCE_SUFFIXES),
        (machinery.ExtensionFileLoader, machinery.EXTENSION_SUFFIXES),
        (machinery.SourcelessFileLoader, machinery.BYTECODE_SUFFIXES),
    ))
    sys.path_importer_cache.clear()
backend = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(backend))
os.chdir(backend)
if args.migrate_only:
    from alembic import command
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from app.core.config import Settings

    settings = Settings()
    config = Config(str(backend / "alembic.ini"))
    config.attributes["database_url"] = settings.database_url
    heads = set(ScriptDirectory.from_config(config).get_heads())
    database = settings.data_dir.resolve() / "league.sqlite3"
    backup_path = None
    if database.is_file() and database.stat().st_size:
        with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as existing:
            tables = {row[0] for row in existing.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
            if tables and "alembic_version" not in tables:
                raise SystemExit("The existing file is not a migrated HockeySim database; no changes were made")
            revisions = {row[0] for row in existing.execute("SELECT version_num FROM alembic_version")} if tables else set()
            if tables and revisions != heads:
                folder = backend.parent / ".runtime/migration-backups" / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid4().hex[:8])
                folder.mkdir(parents=True)
                backup_path = folder / "league.sqlite3"
                with sqlite3.connect(backup_path) as backup:
                    existing.backup(backup)
                    valid = backup.execute("PRAGMA integrity_check").fetchone()[0] == "ok" and not backup.execute("PRAGMA foreign_key_check").fetchall()
                    manifest = {"source": str(database), "backup": str(backup_path), "schema_before": sorted(revisions), "schema_target": sorted(heads), "backup_valid": valid}
                (folder / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
                if not valid:
                    raise SystemExit("Pre-migration backup validation failed; the live schema was not changed")
    command.upgrade(config, "head")
    print("Migrations complete." + (f" Verified pre-migration backup: {backup_path}" if backup_path else ""))
    raise SystemExit(0)
import uvicorn

uvicorn.run("app.main:app", host="127.0.0.1", port=args.port, workers=1)
