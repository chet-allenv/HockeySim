# Crossover Hockey League 2.0

A local commissioner application for fictional crossover hockey management. It includes event-based seasons and playoffs, offseason development, annual drafts, established free agency, deterministic GM agents and trades, optional AI drafts, historical records, Excel exports, portraits and verified recovery checkpoints. SQLite is authoritative. League management runs locally; optional AI can connect to ChatGPT or the OpenAI API.

Unresolved league choices remain proposals for commissioner review. No real franchises, characters or results are seeded. See docs/LEAGUE_RULES.md.

## Run the installed checkout

On Windows, double-click [Run-HockeySim.bat](Run-HockeySim.bat) to build and launch the local app. The launcher defaults to deterministic management and starts the backend in the background, with logs under `.runtime`. Stop it with `scripts/stop-services.ps1`. The optional ChatGPT bridge is enabled only with `scripts/build-and-run.ps1 -EnableChatGPT`. See [docs/CHATGPT_SETUP.md](docs/CHATGPT_SETUP.md) for details.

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

Create the approved sixteen franchises, conferences, GMs and founding rosters. In Rules & ratings, inspect the full proposal, calibrate it, then explicitly approve rules and setup. Run regular season and playoffs as separate operations, reviewing standings, stats, injuries, events and replay. The phase controls enqueue durable jobs and show saved progress. In Offseason, run one coordinated job for development, retirement, GM decisions, a legal annual draft, established free agency and lineups, then advance one season. Reviewed-prospect mode needs no AI credentials; AI mode explicitly generates eligible classes. Optional manual tools remain under Advanced commissioner controls. Each operation stops for review at its phase boundary.

## History and recovery

Career history, champions, season records, awards, roster intervals and GM tenures preserve canonical IDs. The 24-sheet workbook derives from SQLite. Checkpoints create verified SQLite, matching Excel, and local portrait archives. Restore creates an independent fork and provides CHL_DATA_DIR activation instructions without overwriting the live database. See docs/DATABASE.md.

Optional AI can use a local Sign in with ChatGPT connection (no API key) or the OpenAI API with OPENAI_API_KEY and CHL_AI_MODEL. ChatGPT setup is documented in [docs/CHATGPT_SETUP.md](docs/CHATGPT_SETUP.md). Explicit structured requests have bounded budgets and persistent per-franchise progress. Founding drafts support package corrections and individual regeneration before bulk approval. Loading a page or restarting the backend never initiates provider requests; starting or resuming an AI-enabled job authorizes its bounded generation work.

## Validation

From backend: `..\\.venv\\Scripts\\python.exe -m pytest -p no:cacheprovider` and `..\\.venv\\Scripts\\python.exe -m alembic check`.
From frontend: `npm test`, `npm run typecheck`, `npm run build`. `scripts/check.ps1` runs project checks. Exports refuse overwrite. On managed Windows hosts, `npm run test:managed` runs component tests with the installed TypeScript compiler when esbuild cannot spawn. Normal production builds still require a host that permits Vite/esbuild. See docs/VERIFICATION_REPORT.md for actual results and limits.

## Durable job recovery

Use one Uvicorn process per database; do not use multiple workers. Closing the browser leaves jobs running. Restarted backend jobs become blocked and require **Resume saved job**. Completed games and successful franchise generation results are retained. Cancellation stops at a completed game, a franchise request boundary, or an offseason stage boundary. Advancement and its final checkpoint cannot be cancelled halfway. Conflicting commissioner mutations are blocked while the single worker owns changes.

Before upgrading an existing league, stop the backend and run `.\.venv\Scripts\python.exe scripts/backup-before-refactor.py` from the repository root, then apply Alembic migrations. Migration 0009 adds workflow jobs without rebuilding historical tables. The existing database was backed up and verified during this refactor; no destructive reset is needed.

The Newsroom archives factual phase reports and reviewed AI stories, with recorded event references. Rivalry indicators count actual playoff meetings and completed trades.

Optional **AI strategy decisions** can be selected separately from the prospect source. The default remains deterministic. Validated AI strategy choices affect real GM valuations and picks; unavailable or invalid proposals retain the deterministic decision with explicit provenance. No live AI testing was performed during the refactor.

On this managed host, optional compiled Python modules may be blocked. The supported source-only fallback is:

```powershell
.\.venv\Scripts\python.exe scripts/run_backend.py --source-first --migrate-only
.\.venv\Scripts\python.exe scripts/run_backend.py --source-first
```

The migration helper creates and verifies a consistent backup before changing an existing schema. It respects the backend CHL_DATA_DIR configuration. The combined launcher accepts `-SourceFirst`; production frontend building must still run in a terminal that permits esbuild. No successful end-to-end launcher or browser test is claimed for this managed environment.

Engine upgrades preserve approval: existing valid engine-3 calibrations continue selecting engine 3, including after an already-frozen offseason. To use engine 4, submit, calibrate and explicitly approve a new rules version during the allowed review window. Historical game replay and checkpoint metadata retain their recorded engine and seed.
