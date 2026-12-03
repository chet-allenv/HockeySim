# Verification report

Date: 2026-12-02. Results below distinguish tests actually executed from unverified requirements.

Continuation note (2026-12-02): the integrated tree before the scoring-rule adjustment passed **190 backend tests** in 250.86s. This run includes the large-universe AI prompt-budget and goalie-depth valuation regressions. One earlier run exposed a missing `stage_index` in a synthetic test fixture for the stale-season guard; the fixture was corrected, its targeted retry case passed, and the full rerun completed green. The later event-engine-5 policy change has a separate **10-test pure-unit suite**; no simulated games or season runs were used to test it.

AI validation diagnostics follow-up: **1 pure-unit test passed**. When structured AI output fails Pydantic validation, the public error now includes up to three field paths and messages while omitting generated input values. No provider request was made for this code change.

## Baseline

| Check | Result |
| --- | --- |
| Backend existing suite | **74 passed** in 87.66s; one FastAPI/httpx deprecation warning |
| Frontend `npm run typecheck` | **Passed** |
| Frontend `npm test -- --reporter=dot` | Blocked before collection: esbuild `spawn EPERM` |
| Frontend `npm run build` | TypeScript completed, Vite config loading blocked by esbuild `spawn EPERM` |
| Alternate Vite `build --configLoader runner` | Blocked by child-process `spawn EPERM` in Windows realpath discovery |

Later component-test recovery: `npm run test:managed` **passed 21 tests across 7 files** in 8.22s. The tracked fallback runner uses installed TypeScript transpilation and Vitest threads without spawning esbuild. This executes the component tests; it does not establish a successful production build. Independent added regressions verify that a completed playoff job cannot disable the offseason control and that mixed phase history resumes the correct offseason receipt.

Latest managed component suite, independently rerun by QA: **28 passed across 9 files** in 23.57s, including structured founding edits/goalie proposals/coverage checks, protection of unsaved franchise edits, the GM profile, and AI strategy opt-in. The AI checkbox begins unchecked, page load makes no mutation request, default submission sends false, and checking it before starting sends true. Refresh displays a saved true setting as checked/disabled, preserves the saved prospect mode, and issues no mutation request. Latest `npm run typecheck` passed.

The normal backend command initially failed during SQLAlchemy import because Windows Application Control blocked `_cache_key_cy`. The successful baseline used Python's standard import machinery to prefer installed source modules over compiled modules. No site-packages files were changed. This preserves application behavior while exercising the library's source implementation.

From `backend`, the equivalent PowerShell command is:

```powershell
..\.venv\Scripts\python.exe -c "import importlib.machinery as m, sys; hook=m.FileFinder.path_hook((m.SourceFileLoader,m.SOURCE_SUFFIXES),(m.ExtensionFileLoader,m.EXTENSION_SUFFIXES),(m.SourcelessFileLoader,m.BYTECODE_SUFFIXES)); sys.path_hooks.insert(0,hook); sys.path_importer_cache.clear(); import pytest; raise SystemExit(pytest.main(['-q','-p','no:cacheprovider']))"
```

## AI workstream verification

`tests/test_ai_generation_recovery.py` plus `tests/test_optional_ai.py`: **25 passed** in 13.07s after the scoped generation and provider-security changes.

Latest targeted integration: **48 passed** in 30.47s across `test_ai_generation_recovery.py`, `test_founding_review.py`, `test_optional_ai.py` and `test_workflows.py`. This includes the later founding jobs/corrections, Python weighted OVR, phase job cancellation/restart and final-checkpoint ownership fixes.

Subsequent cancellation-boundary check: all **18** tests in `test_ai_generation_recovery.py` passed in 1.64s. The added case cancels after the first successful franchise, verifies no further provider call occurs, then explicitly resumes the remaining fifteen without repeating the first.

Independent worker-generation integration: `test_generation_job_cancellation.py` **passed**. The provider callback writes a cancellation request during the first provider call, proving the network boundary does not hold a SQLite write transaction. The child draft persists, the job becomes cancelled, and explicit resume completes with sixteen total calls.

Verified using synthetic providers and isolated migrated SQLite databases:

- Successful franchise drafts persist when another franchise times out.
- Resuming the same parent request regenerates only the failed franchise: 16 initial calls, one recovery call, zero further calls for a completed duplicate request.
- Interrupted pending child receipts remain logged as failed, and a new bounded attempt is recorded.
- All sixteen independent draft classes assemble into the compatible aggregate result.
- Provider-call accounting excludes the zero-token coordinator and includes failed attempts.
- Generation creates proposals rather than authoritative players until the approved application workflow runs.
- Existing founding generation/approval still creates the complete approved 144-player, 16-GM set.
- Existing missing-credential, malformed/universe mismatch, explicit review and synchronous offseason tests remain passing.
- Remote/ambiguous bridge URLs are rejected; explicit loopback origins are accepted.
- Arbitrary runtime error bodies are not exposed through the public error detail.
- Proposed OVR is derived from skater/goalie attributes; tests cover default weights and a customized approved policy while preserving provider model/token provenance.
- Durable founding generation completes with mocked providers, and approval creates the complete roster/GM set.
- Commissioner corrections retain the provider's original proposal, preserve explicitly reviewed ratings, are idempotent and reject invalid universe/duplicate identities and edits to an approved receipt.

The tests use mocked providers only. No paid generation, live ChatGPT sign-in, live OpenAI response, or provider retry timing was tested.

## Independent integration review

Reviewed the lead's durable workflow model, migration, service, runner and API against AI aggregate semantics. Persisted stages and explicit startup recovery are compatible with resumable per-franchise requests. Review flagged manual offseason/trade API conflict guards, duplicate-job configuration checking and blocked final-checkpoint bypass; the lead added guards and regression tests. AIStudio review controls now require complete status, preventing partial coordinator metadata from being rendered as story content.

Intermediate integrated backend run: **122 passed** in 120.44s, one deprecation warning. This was after the GM/simulation/workflow implementation, before the final founding correction and weighted-OVR tests. Latest frontend TypeScript check passed after the new phase/founding UI changes. Later targeted/final totals are recorded below when completed.

Latest complete backend snapshot: **145 passed** in 129.81s, one deprecation warning. This includes careers, draft/free-agency legal transaction planning, worker and generation cancellation, founding corrections, migration, deterministic newsroom and simulation regressions. This snapshot precedes the final opt-in AI-strategy integration; verify that addition separately.

Final complete backend integration snapshot at that point: **162 passed** in 244.96s, exit code 0, one deprecation warning. This includes opt-in AI strategy and all then-current independent contracts. The later large-seed request compatibility correction and export-memory optimization are reported with their targeted tests rather than being silently included in this snapshot. The current integrated tree has since passed the 190-test run recorded above.

Post-snapshot seed/configuration compatibility: **33 passed** in 15.23s across `test_ai_workflow_contract.py`, `test_workflows.py` and `test_ai_management.py`. Verified valid large seeds through the existing 63-bit `RunPhase` contract, rejection of an out-of-range `2**63` API request, explicit public configuration containing only seed/prospect mode/AI flag, and exclusion of arbitrary persisted payload/private fields.

Post-snapshot export optimization, independently rerun by QA: **7 passed** in 5.34s across `test_game_summaries.py` and `test_newsroom_qa.py`. Source review confirms parameterized read-only SQL derives scores from events, without a score cache or new authority. Tests reconcile regulation/overtime/shootout/scheduled results and standings with the full event engine, reject mismatched game identities, and check workbook values without reconstructing every historical event object. The simulation agent's immutable 14-season/9,535-game benchmark reports 1.547s for the shipped correlated query versus 20.907s combined old reads (13.51×); benchmark metadata is `.runtime/export-summary-benchmark.json`. Its slower grouped prototype was discarded.

GM experience history correction: **10 passed** in 91.27s across `test_gm_experience.py`, `test_gm_careers.py`, `test_full_cycle.py` and `test_founding_review.py`; the independent career recovery suite also passed **2 tests** in 0.89s. Advancement is the sole experience-credit authority. Dated event-game/tenure fixtures include departed participants, short appointments between games, hires after the last game and executives serving multiple franchises. Only actual participants receive one season credit. The full cycle verifies zero early credit despite the career marker and exactly one credit after duplicate advancement. Correction-note persistence and idempotency were also verified.

Engine approval continuity, independently rerun: **3 passed** in 71.68s. An existing supported engine-3 approval survives a complete legacy season/playoffs, frozen offseason and next-season initialization. Merely calibrating a new proposal cannot replace its authority; explicit commissioner approval selects engine 4. Unsupported engines, failed calibration and mismatched fingerprints remain unauthorized. Approved rule values and historical receipts are preserved.

Superseded-job recovery: **5 passed** in 1.58s. If advanced controls already moved the league past a blocked pre-advance offseason job, retry marks that receipt terminal/superseded without invoking the later season's draft, trades or lineup services. Repeated retry preserves work and logs one event. The separate advance-commit gap remains recoverable: the saved advance receipt is replayed and a verified checkpoint completes without a second advancement. This is targeted post-snapshot verification; the endurance normal path does not manually supersede jobs.

Launcher checks: independent PowerShell parsing found zero errors in all three changed scripts, and Python launcher help completed. Disposable schema-0008 copy upgraded to 0009 with original 27 table counts intact and exactly one verified backup; rerunning at head created no duplicate backup. An unrelated SQLite database was refused with its logical state unchanged. Evidence: `.runtime/launcher-qa/e5771b556eef47689316867232f97429/report.json`. No real server/runtime process was started or stopped and no provider was called; full launcher/service lifecycle remains unverified.

Final opt-in strategy/GM route integration: **41 passed** in 23.31s across `test_ai_workflow_contract.py`, `test_ai_management.py`, `test_optional_ai.py` and `test_ai_generation_recovery.py`. Verified typed strategy choices, actual GM draft-choice influence, outside-transaction provider calls, private context exclusion, malformed/foreign-franchise/timeout fallbacks, missing-credential zero-call provenance, cancellation/resume, default-false workflow behavior, immutable retry flags and stable stage keys. Public GM activity counts/filtering match database rows and private profile markers remain absent.

Independent production-backup restoration and migration: restored the real schema-0008 backup to an isolated SQLite file under `.runtime/refactor-backups/20261201-222738`, compared all **27 table counts**, verified integrity/FK checks, then applied migration 0009 to that copy. All original table counts were preserved, workflow_jobs started empty, and integrity/FK checks remained clean. Evidence: `restore-verification.json` beside the backup manifest. The live database was not modified by QA.

Live preservation proof: `live-preservation-verification.json` records equal logical SQLite dump SHA-256 for the live database and original backup: `62395de296624813648246e0cfb22187a6ec5986597a6ab3971f0982a6309cdf`. Both retain schema `0008_franchise_conferences_and_deletion`, integrity `ok`, and no FK violations. Migration 0009 was verified on the isolated restored copy; the live database remains unmigrated until application launch.

QA independently recomputed both inputs read-only using SHA-256 of newline-joined SQLite `iterdump` output. Both matched again; `qa-logical-preservation.json` records that explicitly defined serialization method and its matching hashes.

## Endurance run paused by the commissioner

The synthetic full-cycle run `.runtime/endurance/20261202T033301-194e548a` was stopped at the commissioner's request after **38 of 50** seasons. The harness completed season 38 and paused before starting season 39. All 38 recorded seasons report 640 regular-season games, seven completed playoff series, four verified checkpoints, and valid invariants. Seed 91 was preserved. The report's goals-per-team-game average is **2.920** (range 2.777–3.057).

Independent read-only verification passed for all 38 seasons: event-derived player totals match indexed statistics in regular season and playoffs; all 266 playoff series ended only after four wins, with 4–7 games each; GM experience matches dated tenure participation; no retired player remains rostered; founding player and goalie rating rows are unchanged; SQLite integrity and foreign keys pass; and restoring the final checkpoint to a separate copy succeeds. The restored copy contains **25,871** played games. Evidence: `.runtime/endurance/20261202T033301-194e548a/final-verification.json` and `report.json`.

The saved full-cycle roster scoring distribution is a significant realism finding: among **4,194 skater-seasons**, **702 (16.74%)** reached 100 points, **518 (12.35%)** reached 50 goals, and **143 (3.41%)** reached 60 goals; the maxima were 158 points and 82 goals. This is much higher than the separate 20-seed calibration sample's 2.89% at 100 points and 5% at 50 goals, although the samples differ (the ensemble is not a managed multi-season roster run). In response, event-engine-5 reduces position-based shot concentration and secondary-assist probability without imposing hard stat caps. Its 10 tests cover pure opportunity/assist policy values and frozen-engine dispatch only; no simulated game, calibration, or season was run. It is not yet activated: a later successful calibration and explicit commissioner approval are required. Event-engine-4 remains frozen for existing seasons and replay. Historical results have not been rewritten. The goalie-depth valuation adjustment was loaded starting season 26, so seasons 1–25 do not validate that change.

This run used synthetic commissioner-approved test characters, injuries disabled, and no live AI. A separate injury-enabled fixture correctly blocked on the absence of a legal RW replacement instead of bypassing the approved roster policy. Seasons 1–14 began before source fingerprints were recorded; the report marks that limitation. The fifty-season goal was intentionally left incomplete when the commissioner asked to play the game manually.

## Verification limits

Browser smoke testing has not been performed. The standard production build and a direct Vite development-server attempt both failed at esbuild startup with `spawn EPERM`; managed component tests and TypeScript checking passed separately. No app service was started, so the live league database remains at schema 0008 and unchanged. `Run-HockeySim.bat` is the local launch path on a host where Vite/esbuild is allowed; its normal build happens before migration. No fifty-season endurance completion or live AI test was performed. The 38-season run and separately seeded calibration evidence have the distinct scopes documented above. Existing sparse historical-retention tests are not a fifty-season full-cycle endurance test.
