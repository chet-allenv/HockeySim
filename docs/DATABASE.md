# Database and history

The default database is `backend/data/league.sqlite3`, configurable with `CHL_DATA_DIR`. Relative paths resolve from the backend working directory. Generated database files and data directories are ignored by Git.

| Entity | Purpose and constraints |
| --- | --- |
| leagues | League identity, season ≥ 1, phase, creation/update timestamps; unique name |
| franchises | League FK; identity, universe, conference, colors, logo reference; unique league/name and league/abbreviation |
| players | Stable global character identity; primary/secondary positions, commissioner OVR/POT, experience, permanent career status, portrait attribution |
| player_attributes | Unique player/season snapshots of eight skater attributes plus historical OVR/POT; ratings 1–99 |
| goalie_attributes | Unique player/season goalie attributes: reflexes, positioning, glove, blocking, rebound control, movement, IQ, stamina |
| roster_memberships | Player/franchise/season and start/end dates; historical affiliation rows are closed, not overwritten |
| general_managers | Character identity, current assignment, former-player link, experience, public philosophy/status |
| gm_attributes | One-to-one public seven-attribute ratings, each 1–99 |
| gm_private_profiles | One-to-one internal JSON preferences, intentionally excluded from public schemas |
| gm_tenures | GM/franchise appointment intervals, first/last recorded season and timestamp, dismissal/replacement reason, and commissioner/snapshot provenance |
| commissioner_activity | Append-only public event type, summary, IDs, optional league/season, and UTC timestamp |
| simulation_checkpoints | League/season/phase, seed, version, backup path and validation metadata; schema only in this milestone |

All foreign keys are enforced on every SQLAlchemy connection. There are no cascade deletes of historical records. Indexes support league/franchise, player name/universe/status, player-season, roster affiliations, and checkpoint lookup. Partial unique indexes enforce one open affiliation per player, one active player per lineup slot, and one active GM per franchise. Valid slots are six starting positions and B1/B2/B3.

Tenure partial indexes independently enforce one open appointment per GM and franchise. Constraints require closed tenures to have an end season, timestamp, and dismissal/replacement reason. Current GM assignment and open tenure must agree; transactional services enforce this cross-table invariant and setup validation flags a mismatch. Activity indexes support league/franchise feed reads; SQLite triggers reject row updates/deletes.

The service normalizes player and GM identities using Unicode NFKC, case folding, and collapsed whitespace, serialized as a name/universe pair. Duplicate players are rejected even after retirement to retain one canonical career. Commissioner-approved alternate versions require a future explicit exception model. Across registries, services prevent an active GM from playing and an active player from becoming a GM. GMs linked to retired players must match the canonical character identity.

## Service invariants

At most sixteen active franchises, two conferences of at most eight, maximum nine active players, eligible lineup positions, matching founding character pools, current-season roster ratings, and GM eligibility are checked under a SQLite write lock. The public API supports founding creation during setup. Newly introduced characters cannot enter an operational season through this API. Unassigned player creation registers an identity without assigning a league or claiming free-agent eligibility; there is no free-agent signing endpoint.

Active franchises may be incomplete during setup. A validation report flags missing GMs and starters rather than silently populating them. Full simulation readiness remains false in this foundation because the engine and unresolved commissioner rules are not implemented.

## Migration workflow

From `backend/`:

```text
python -m alembic upgrade head
python -m alembic check
python -m alembic revision --autogenerate -m "describe schema change"
```

Review generated migrations. The initial migration is a frozen schema definition independent of current ORM imports. Do not use `Base.metadata.create_all()` in application startup. Tests migrate temporary databases, compare their schema to ORM metadata, exercise downgrade/re-upgrade, and enforce foreign-key/rating checks. `downgrade base` destroys data and is intended only for isolated tests.

Migration `0002_gm_tenures_activity` adds executive history and activity. It snapshots each existing active GM's current assignment at migration time using the current season and `record_source=migration_snapshot`. This is the first recorded observation, not a claim about their original hire date. It creates no historical activity or invented prior tenures. Fresh API appointments use `record_source=commissioner`. Run `upgrade head` before starting an existing checkout; the health endpoint checks the new tables.

## Long-term history

Player rows do not contain seasonal statistics. OVR/POT on the player are current values; immutable player/season snapshots preserve initial rating history. Founding creation saves both atomically. There is no rating-update endpoint until a service can add a new season snapshot and update current values together. No calculation formula is invented; ratings are explicit commissioner input until versioned formulas are approved.

Retirement closes open roster intervals and leaves the player and ratings intact. Setup assignment changes and lineup edits close prior rows and insert new rows atomically. Even a slot change within the same franchise gets its own interval. Unchanged entries keep their original IDs. Membership IDs provide optimistic concurrency checks; a full lineup request must match every current player/membership pair. All changed rows are closed and flushed before replacements are inserted, permitting swaps under the unique-slot constraint. Failed changes roll back both closures and inserts. Dates may coincide for same-day corrections; membership IDs retain their sequence.

Setup corrections require active players/franchises, current-season ratings, eligible positions, matching universes, and the setup phase for source and destination. History prevents a released player from moving to another league. Competitive trades and free agency remain deferred. History endpoints are paginated and include closed and current rows.

GM replacement/dismissal closes the current tenure and resets the old GM to unassigned. Rehiring creates a fresh tenure. Both projections and interval changes commit together with public activity events. Prior tenures remain intact. GM experience is not incremented for appointments; season progression will manage experience later.

Future event/game/statistics/awards/draft/transaction tables should reference stable IDs and explicit season/competition IDs. Preserve regular season and playoff statistics separately. Checkpoint records alone are not backups; validated SQLite backup/restore services are a future requirement.

## Export scope

Four workbook sheets derive from SQLite. League exports include all franchises in that league, all players with a historical or current roster affiliation there, and currently assigned GMs. Global unassigned characters are excluded because they have no league association. Private preferences are never exported. Strings starting with spreadsheet formula prefixes are escaped. Export generation does not mutate canonical state.
