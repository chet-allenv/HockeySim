# Development

See README for install/startup. Run backend commands from backend with the project venv; npm commands from frontend. `scripts/check.ps1` runs tests and frontend test/typecheck/build.

Backend configuration uses CHL_DATA_DIR, CHL_CORS_ORIGINS, and optional OPENAI_API_KEY / CHL_AI_MODEL. Keep AI credentials server-side. Vite proxies API and portraits to port 8000. FastAPI serves built frontend/dist when present at startup.

Checks:

```powershell
..\.venv\Scripts\python.exe -m pytest -p no:cacheprovider
..\.venv\Scripts\python.exe -m alembic upgrade head
..\.venv\Scripts\python.exe -m alembic check
npm test
npm run typecheck
npm run build
```

Tests use isolated databases and synthetic records; no live league is seeded. Read AGENTS.md and LEAGUE_RULES.md before changing domain rules. Persisted schema changes require migrations. Change engine version when replay semantics change. Keep public audit writes in the same transaction as the operation.

On managed Windows execution, npm test/build may fail to start child processes with `spawn EPERM`; run them in a normal terminal. npm ENOENT means the shell is not in frontend. Database 503 means migrate with the same CHL_DATA_DIR used by Uvicorn. A blocked phase retains completed games; fix the reported lineup/review issue and retry.

## Refactor workflows and verification

Run a single backend process per database. Job startup recovery marks incomplete work blocked and does not start provider calls. Use the persisted job resume/cancel endpoints or the UI; do not clear job tables to retry phases. The old offseason/automate endpoint is now a deprecated HTTP202 alias returning JobOut, not a synchronous final summary.

`npm run test:managed` uses installed TypeScript plus Vitest threads with dependency optimization disabled when the managed host cannot spawn esbuild. It runs the same component suites without changing installed dependencies. It is an alternate test transform; normal `npm test` and `npm run build` remain release checks. Browser testing is separate.

The isolated endurance harness runs from the repository root: `.\.venv\Scripts\python.exe scripts/endurance.py --seasons 50`. It never opens the live league. Its default fixture disables injuries explicitly while retaining development/retirement, full schedules, playoffs, drafts, checkpoints and workbook exports. `--injuries` enables the actual approved injury model and stops on a missing legal replacement. Inspect each report for actual completed cycles and source fingerprints; a sparse historical test is not endurance. Checkpoints accumulate substantial disk usage.

Read docs/AGENT_EXECUTION_PLAN.md for ownership and contracts. Read docs/VERIFICATION_REPORT.md for the source-import workaround needed by this managed Windows Python installation and the exact executed test evidence.

## Local launcher

`scripts/build-and-run.ps1` now defaults to a deterministic backend; DevKit download, bridge-key creation and the ChatGPT runtime require explicit `-EnableChatGPT`. Services run hidden and write local logs; `scripts/stop-services.ps1` checks recorded process names and exact start times before stopping only their process trees. Do not use it for unrelated manually started servers.

`scripts/run_backend.py --migrate-only` respects backend settings and creates an integrity/FK-verified SQLite backup under .runtime/migration-backups before applying a pending schema upgrade. `--source-first` prefers installed Python sources for optional compiled modules; it changes no installed dependency files. The combined launcher forwards `-SourceFirst` to migration and serving. The usual Vite build is still needed for production serving.

Launcher changes were parsed and helpers tested on disposable databases; do not interpret those checks as actual browser or service-start testing.
