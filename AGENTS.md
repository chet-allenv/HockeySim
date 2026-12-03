# Repository conventions

Read docs/LEAGUE_RULES.md before changing domain behavior. It is the commissioner-approved design baseline; never seed invented franchises or characters.

- Python 3.12+, FastAPI, SQLAlchemy 2 typed models, migration-driven SQLite. Run backend tests with `python -m pytest` from backend.
- React/TypeScript/Vite with npm. Run `npm test`, `npm run typecheck`, and `npm run build` from frontend.
- Keep transactions and domain validation in services, routes thin, and public response schemas explicit. Never serialize ORM objects generically or expose GM private profiles.
- Preserve player identities, retired careers, roster intervals, and historical ratings. Changes to persisted schema require Alembic migrations and migration tests.
- Change GM assignments together with tenure intervals in one transaction. Appointment writes must check the expected open tenure ID.
- Record public commissioner activity in the same transaction as its domain change. Never copy arbitrary ORM/private-profile payloads into logs; activity rows are append-only.
- Keep generated databases, exports, backups, secrets, and dependencies out of Git. Do not make automatic OpenAI requests.
- Simulation must derive results from events; do not fabricate statistics or implement random-score placeholders.
- Local-only application: no cloud infrastructure. Validate changes and state verification limits honestly.

- Coordinate refactor ownership in docs/AGENT_EXECUTION_PLAN.md. Shared schema changes have one owner; independently review integrated work and preserve uncommitted changes.
- Durable workflows require one local backend process per database. Protect manual mutations from active jobs, preserve stable stage/request identities, and test interruption after a domain commit before its progress receipt.
- Never hold a write transaction across provider calls. Retain successful franchise results, account for failed attempts, and resume paid/provider work only after an explicit action.
- Preserve supported historical engine implementations when simulation formulas change. New engine calibration requires commissioner review. A season selects its supported engine from the approved calibration, preserving legacy approvals; do not relabel historical checkpoints with the current engine.
- Do not call a sparse history fixture fifty-season endurance. Report completed full cycles, fixture constraints, browser testing, mocked providers and live-provider tests separately.
