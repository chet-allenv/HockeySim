# Crossover Hockey League 2.0

A local commissioner application for fictional crossover hockey management. It includes event-based seasons and playoffs, offseason development, annual drafts, established free agency, deterministic GM agents and trades, optional AI drafts, historical records, Excel exports, portraits and verified recovery checkpoints. SQLite is authoritative. No cloud service or API key is required.

Unresolved league choices remain proposals for commissioner review. No real franchises, characters or results are seeded. See docs/LEAGUE_RULES.md.

## Run the installed checkout

The repository is in HockeySim; the parent hockeysim directory has no package.json. Run commands from the correct project directories.

```powershell
Set-Location 'C:\Users\cheta\Desktop\hockeysim\HockeySim\backend'
..\.venv\Scripts\python.exe -m alembic upgrade head
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

With frontend/dist present at startup, open http://127.0.0.1:8000. For frontend development, use another terminal:

```powershell
Set-Location 'C:\Users\cheta\Desktop\hockeysim\HockeySim\frontend'
npm run dev
```

Open http://127.0.0.1:5173. API docs are at http://127.0.0.1:8000/docs. Both servers bind locally. Authentication is not included; use for local single-commissioner work.

## New checkout

Use Python 3.12+ and Node 22.12+ or 24. From the repository root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".\backend[dev]"
Set-Location frontend
npm ci
npm run build
```

Copy backend/.env.example to backend/.env only when changing defaults. Package installation requires registry access; runtime league management is local.

## Commissioner workflow

Create the approved sixteen franchises, conferences, GMs and founding rosters. In Rules & ratings, inspect the full proposal, calibrate it, then explicitly approve rules and setup. Run regular season and playoffs as separate operations, reviewing standings, stats, injuries, events and replay. In Offseason, review development/retirement, established free agents, trades and draft prospects; make one approved selection per franchise, complete lineups/GM assignments, then advance. Nothing simulates or advances automatically.

## History and recovery

Career history, champions, season records, awards, roster intervals and GM tenures preserve canonical IDs. The 22-sheet workbook derives from SQLite. Checkpoints create verified SQLite, matching Excel, and local portrait archives. Restore creates an independent fork and provides CHL_DATA_DIR activation instructions without overwriting the live database. See docs/DATABASE.md.

Optional AI requires OPENAI_API_KEY and CHL_AI_MODEL in the backend environment. Explicit structured requests have bounded retries, timeouts and budgets; drafts require commissioner review. No AI calls run automatically.

## Validation

From backend: `..\\.venv\\Scripts\\python.exe -m pytest -p no:cacheprovider` and `..\\.venv\\Scripts\\python.exe -m alembic check`.
From frontend: `npm test`, `npm run typecheck`, `npm run build`. `scripts/check.ps1` runs project checks. Exports refuse overwrite. See docs/VERIFICATION.md for evidence and limits.
