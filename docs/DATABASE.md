# Database, history and recovery

The default database is backend/data/league.sqlite3; CHL_DATA_DIR changes the data directory. Relative paths resolve from the backend working directory. SQLite is authoritative. Do not edit Excel to change league state.

## Schema and transactions

Migrations 0001?0008 define league/player/GM identities, public attributes, private GM profiles, tenure intervals, append-only activity, season-specific ratings, rules/calibration, season games/events, injury state, playoff series, draft prospects/picks, trade negotiations, AI receipts/stories, historical awards and per-game statistic projections.

Migration 0009_workflow_jobs adds only workflow_jobs. A job is unique per league/season/kind and request key. It stores status, stage cursor, validated request configuration, public result summary, sanitized error, cancellation request and timestamps. The new table references leagues; no historical tables are rebuilt or cleared. No destructive migration is needed for this refactor.

Foreign keys are enabled on every connection. Partial unique indexes protect active ownership, roster slots, active GMs and open tenures. Cross-row checks and activity records use serialized service transactions. New identities enter through approved founding or eligible annual drafts. Established free agency and trades retain player IDs and close previous roster intervals. Retirement is permanent.

Rules and calibration are versioned. Each season freezes its rules ID, engine and seed. Player/season attributes retain historical OVR/POT and traits. Game input snapshots and event payloads permit supported-version deterministic replay; per-game statistical rows are derived projections.

## Migration and backup

Stop the backend before upgrading an installed league. First create a consistent backup. The supplied scripts/backup-before-refactor.py uses SQLite's backup API with a read-only source connection and records schema/integrity/FK results under ignored .runtime/refactor-backups. Then, from backend:

```
python -m alembic upgrade head
python -m alembic check
```

Test downgrade operations only on disposable databases. Do not run downgrade base against a real league. Startup does not create or migrate tables automatically.

For this session, the real schema-0008 database was backed up consistently before changes. Independent QA restored it to an isolated copy, compared all original table counts, upgraded that copy to 0009, and checked integrity/FKs. See VERIFICATION_REPORT.md for the final live-database status and evidence.

## Checkpoints and restore

Founding/season-start, regular-season completion, playoff completion and offseason completion boundaries create verified SQLite backups plus matching workbook and approved local portrait archives. Receipts record the actual season engine and random seed. The service rejects requests that would fabricate an already-passed boundary. Failures preserve domain state for retry.

Restore creates a new directory/database, verifies integrity, FKs and counts, and restores allowed portrait paths. It never overwrites the live database. Stop the backend, set CHL_DATA_DIR to the returned restored folder, migrate if necessary, and restart. Archived checkpoint receipts in the fork are retained as not_copied; the fork creates its own new boundary checkpoints.

## Exports

The workbook includes directories, historical attributes, standings, skater/goalie statistics, game results, playoffs, seasons, roster intervals, GM tenures, drafts, awards, career leaders, injuries, checkpoints, rules, activity, trades, workflow jobs and news. Private GM preferences, provider secrets and raw worker configuration are excluded. Spreadsheet formula prefixes are escaped. Exports are read-only derived artifacts.
