# Verification record

Observed in the Windows workspace on 2026-11-24. Backend dependencies run from the project virtual environment. Synthetic data is isolated to tests or in-memory calibration.

| Check | Result |
|---|---|
| Backend suite | 61 passed, 1 Starlette/httpx deprecation warning (109.06s). |
| Migrations | Fresh upgrade/downgrade/re-upgrade and ORM schema comparison pass through revision 0007. The separate `alembic check` against the empty development DB first reported it was not upgraded; after upgrading, `alembic check` passed. |
| Full season | 640 regular games, seven playoff series, offseason development, sixteen draft picks and advancement pass in integration tests. |
| Recovery | Restored end-regular checkpoint resumed playoffs and reproduced the champion; source database unchanged. |
| Long history | Sparse 51-season event fixture retains career totals and export rows; not a full endurance benchmark. |
| Calibration | event-engine-3, seed 42: 640 synthetic games, 3.100 goals/team/game, leader 108 points/56 goals, 109 overtime games. Injuries disabled to isolate scoring. |
| TypeScript | `npm run typecheck` passed after latest frontend changes. |
| Frontend tests/build | Earlier user report said both passed. Final new files require user rerun; managed execution is blocked by esbuild `spawn EPERM`. |
| Browser QA | Not available in this session. |
| AI | Fake providers tested; no paid API call. |

Run final frontend checks from `C:\Users\cheta\Desktop\hockeysim\HockeySim\frontend` with `npm test` and `npm run build`. Rebuild before relying on the static frontend served by FastAPI. Browser responsiveness and upload/download flows still merit manual review.
