# Architecture

FastAPI services own rules, eligibility, transactions and persistence. React uses typed HTTP clients and TanStack Query. SQLite is canonical; Excel and player-statistics indexes are derived. Optional AI writes only reviewable drafts.

Cross-row writes use serialized SQLite transactions, expected membership/tenure IDs and idempotent request keys. Public activity commits with its change and database triggers prevent edits/deletes. Private GM profiles are absent from ordinary responses and exports.

Rules are versioned, fingerprinted and frozen per season. A calibration uses synthetic in-memory teams. The deterministic event engine stores seed, engine, rules, input ratings, lineups and events. Scores and statistics derive from those events. Each game commits with its statistic projection and injury changes, allowing a blocked phase to resume. Replay refuses incompatible engine versions. Regular season and playoffs have separate controls.

Schedules have 640 games, 80 per team and 40 home/away. Playoffs qualify four per conference and run three first-to-four rounds. GM agents share a deterministic implementation but have distinct public skills and private persisted preferences. Trades require acceptance and explicit commissioner execution. Draft prospects require identity, universe and ratings review. Offseason advancement preserves ratings and ownership intervals.

Checkpoints use SQLite native backup, integrity/FK/count validation and workbook export from the snapshot. Portrait files are archived locally. Restore creates a new fork, and boundary rules prevent historical snapshots from being fabricated after state advances.

Indexed per-game statistics support history queries. A sparse 51-season test covers retention; it is not an endurance/performance benchmark. FastAPI serves frontend/dist with client route fallback when built. No hosting, authentication, queues or remote database are included.
