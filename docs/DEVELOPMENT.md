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
