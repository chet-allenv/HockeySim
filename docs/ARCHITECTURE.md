# Architecture

HockeySim remains a local FastAPI/SQLAlchemy/Alembic/SQLite application with a React/TypeScript/Vite client. SQLite owns identities, ratings, roster intervals, GM tenures, events, standings projections, awards, drafts, trades, narratives and workflow receipts. Excel and checkpoints derive from that data. Approved domain behavior lives in LEAGUE_RULES.md.

## Domain and simulation

Routes use explicit schemas; services validate eligibility and commit cross-row mutations under BEGIN IMMEDIATE. Public activity commits with its domain change. Private GM profiles stay out of ordinary responses and exports. Permanent player identities, retirement, affiliation intervals and historical rating snapshots are preserved.

The event engine derives scores and statistics from events. Engine 4 adds centered physicality and endurance effects and uses all goalie attributes. Frozen engines 3 and 4 remain available for historical replay and continuation. Engine 5 is the current proposal: it reduces positional shot-selection bias and secondary-assist frequency without imposing player-stat caps. Readiness requires a valid, fingerprint-matched calibration for a supported engine. New seasons select the engine from their approved calibration; existing approved engines remain valid until explicitly replaced by a reviewed calibration. Existing seasons retain their recorded engine. Checkpoint metadata uses the recorded season engine and seed. Engine 5 has only pure policy/version tests so far; no simulation calibration was run in this change, so a commissioner must calibrate and approve it before a league uses it.

## Durable local workflows

Run one backend process per database. A single local worker executes persisted jobs for regular seasons, playoffs, founding generation and the coordinated offseason. POST /api/v1/leagues/{id}/jobs/{regular|playoffs|founding-rosters|offseason} returns HTTP 202 with a public receipt. GET jobs and GET jobs/{job_id} expose real progress. POST resume and cancel are explicit actions.

The worker persists stage cursors and uses domain idempotency markers plus stable request keys. Simulation commits each game and checks cancellation between games. Offseason cancellation stops between stages; advancement and its final checkpoint must finish together. Restart marks queued/running work blocked; it does not automatically invoke providers. Browser refresh does not stop the worker. A global HTTP mutation guard protects the single worker from conflicting commissioner changes; reads and job controls remain available. A blocked final checkpoint retains ownership of the boundary until resumed.

Offseason stages: verify end-playoff checkpoint; open offseason; prepare development; optionally generate draft classes; choose draft/complete legal roster transactions; bounded mutually accepted GM trades; established free agency and lineups; advance; verify end-offseason checkpoint. Reviewed mode uses approved existing prospects and no provider. AI mode explicitly generates eligible candidates. Missing prospects, impossible legal lineups or rule gates stop safely. Registered-pool executive employment is bounded and preserves tenure intervals. Contextual strategies use recorded standings and roster trajectory while retaining the executive identity.

## AI and founding review

Optional providers generate typed proposals outside write transactions. League-wide founding/draft requests coordinate independent franchise requests. Successful child receipts persist; a retry reserves a fresh bounded attempt only for failed/interrupted children. Provider budgets include context/schema/retry bounds. Sibling identities are excluded from later requests and aggregate uniqueness is validated. Python computes proposed position-weighted OVR before review using approved weights or explicitly proposed defaults. Founding package corrections create new review receipts, preserving original output and public review notes. An optional AI-strategy checkbox defaults off. Explicitly enabling it requests typed franchise strategy choices, applies validated choices to actual draft/trade valuation, reuses completed paid receipts on retry, and records deterministic fallback honestly. It does not silently make hybrid management the default.

The existing local ChatGPT DevKit bridge remains optional. Its URL is constrained to explicit loopback HTTP origins and raw upstream error bodies are hidden. API credentials remain server-side. This refactor did not exercise live authentication or establish commercial/provider entitlement.

## History and presentation

Season, franchise, player and GM views use canonical records. The dashboard presents the next phase action. Founding generation supports review, package editing and individual franchise regeneration before bulk approval. Offseason manual controls remain in an advanced area. Workflow completion archives deterministic reports with event references; the newsroom also displays reviewed AI stories. Rivalry indicators count actual playoff meetings, championship meetings and completed trades.

SQLite native backups are checked for integrity, foreign keys and restore counts. Restoration creates an independent fork rather than overwriting the live league. Checkpoint workbooks and approved local portrait archives remain supported. See DATABASE.md, DEVELOPMENT.md and VERIFICATION_REPORT.md for operational details and measured limits.

Historical workbook game scores and standings are counted directly from stored events using SQLite JSON queries; no duplicate score authority is persisted. Reconciliation tests compare regulation, overtime and shootout results against full-event calculations. This avoids repeatedly reconstructing every historical event during exports.
