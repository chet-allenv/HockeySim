"""Read-only source connection and SQLite native backup before any migration."""
from datetime import datetime
import argparse
import json
from pathlib import Path
import sqlite3

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--database", type=Path, default=root / "backend/data/league.sqlite3", help="Existing SQLite file; set this for a custom CHL_DATA_DIR")
source = parser.parse_args().database.resolve()
if not source.is_file():
    raise SystemExit("The existing database file was not found; no backup or migration was performed")
folder = root / ".runtime/refactor-backups" / datetime.now().strftime("%Y%m%d-%H%M%S")
folder.mkdir(parents=True)
destination = folder / source.name
with sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True) as live:
    with sqlite3.connect(destination) as backup:
        live.backup(backup)
        report = {
            "source": str(source), "backup": str(destination),
            "schema_version": backup.execute("SELECT version_num FROM alembic_version").fetchall(),
            "integrity": backup.execute("PRAGMA integrity_check").fetchall(),
            "foreign_keys": backup.execute("PRAGMA foreign_key_check").fetchall(),
        }
(folder / "manifest.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
print(json.dumps(report))
if report["integrity"] != [("ok",)] or report["foreign_keys"]:
    raise SystemExit("Backup validation failed; do not migrate until the recorded errors are resolved")
