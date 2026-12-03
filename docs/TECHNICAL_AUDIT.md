# Technical audit

Audit date: 2026-12-01. This is a fresh local source/runtime audit against the existing repository. It does not certify live AI authentication, browser behavior, or fifty-season endurance.

## Baseline and preservation

- Initial tracked working tree was clean. Existing ignored runtime/data directories and inaccessible pytest cache directories were preserved.
- Backend baseline: **74 passed**, using SQLAlchemy's installed Python source implementations because Windows Application Control prevented loading its compiled cache-key module. No dependency files were edited to recover the test run.
- Frontend baseline: TypeScript passed. Vitest and production build could not start because the environment rejected esbuild child-process creation (`spawn EPERM`). Vite's runner config loader also hit a blocked child process in Windows realpath discovery.
- The lead added a managed component-test runner using installed TypeScript/Vitest threads; independent QA executed it successfully (**28 tests passed**). Standard production building remains blocked by the host's subprocess restrictions.
- The repository already has migrations 0001–0008, historical roster/rating/statistic records, serialized service transactions, explicit public directory projections, and verified SQLite checkpoint exports/restoration. The refactor adds migration 0009 for durable jobs; existing domain tables remain authoritative.
- The existing database was backed up with SQLite's backup API at `.runtime/refactor-backups/20261201-222738/league.sqlite3`; manifest records schema `0008_franchise_conferences_and_deletion`, integrity `ok` and no FK violations. Independent QA restored this backup to an isolated file, compared all 27 table counts, then upgraded only that copy to `0009_workflow_jobs`: all original counts remained equal, with clean integrity/FK checks. Evidence is `restore-verification.json` beside the manifest. Test databases are isolated under ignored `.runtime/pytest`.
- Final preservation evidence compares logical dump hashes, not only row counts: live and original backup both hash to `62395de296624813648246e0cfb22187a6ec5986597a6ab3971f0982a6309cdf`. The live schema remains 0008 and integrity/FK checks are clean. See `live-preservation-verification.json` beside the backup manifest.

## Confirmed investigation targets

| Area | Evidence before changes | Action / status |
| --- | --- | --- |
| Offseason orchestration | Existing API combined AI, draft, trades and advancement synchronously; intermediate state lived partly in operation JSON | Durable stage receipts, one local worker, explicit restart recovery and polling added by lead; integration verification is tracked separately |
| Founding/prospect generation | One provider result had to include all sixteen franchises; malformed/failing result discarded successful work | Each franchise now has its own persisted, validated, budgeted request; coordinator stores progress and reuses completed children |
| AI interruption | Pending usage could not be retried with the same key | Bulk coordinator retries failed/interrupted children under deterministic attempt keys, retaining the prior reservation and successful drafts |
| AI provider boundary | External calls already occurred after committing the reservation transaction | Preserved; no write transaction spans a provider call |
| GM strategy | Broad strategy classification and limited preference effects | GM agent owns differentiated strategy/value improvements; focused tests/report must establish actual effects |
| Autonomous trades | Infrastructure could accept/execute, but orchestration and market completion needed explicit coordination | Bounded market operation added by GM workstream; transactional legality retained |
| Full-roster draft | Existing automation could remove a bench player before selecting/evaluating a prospect | GM workstream audits and evaluates complete legal replacement transactions before committing |
| Injured lineup | Greedy assignment can consume a versatile substitute needed elsewhere; single unavailable goalie has no approved emergency policy | Simulation workstream adds complete legal matching and actionable failure; no emergency roster rule invented |
| Simulation attributes | Some attributes did not independently affect events | Simulation workstream adds measured attribute sensitivity and versioned engine behavior; calibration is evidence-based and reported separately |
| Runtime destination | Configurable ChatGPT bridge URL could carry its bridge credential off loopback | Settings now require an HTTP loopback origin, without userinfo/path/query/fragment |
| Runtime errors | Arbitrary provider error text could reach API errors | Runtime HTTP errors now translate known categories into fixed messages; raw payloads and reasons are not returned |
| GM season experience | Offseason active executives could receive credit without managing games while departed participants were missed | Advancement alone credits unique executives whose dated franchise games fall inside their tenure; actual event/tenure and full-cycle regressions pass |
| Existing engine approval | A new engine version could reject a valid legacy approval after a frozen offseason | Supported fingerprint-matched legacy receipts remain authoritative; new seasons use their approved engine, with explicit reviewed approval required for an upgrade |
| Superseded offseason retry | Retrying an old blocked pre-advance job after manual commissioner advancement could call a later season's management services | Stale receipts become terminal/superseded; dispatch guards the expected season, while the distinct advance-commit/checkpoint gap remains resumable |
| Launcher dependencies | Deterministic launch unnecessarily required ChatGPT SDK/runtime provisioning | Runtime provisioning is now explicit opt-in; migration-only backup/upgrade/refusal paths verified on disposable copies |

## AI provider and authentication audit

`optional_ai.py` uses the OpenAI Responses structured-output client or a local `ChatGPTPlanProvider`. The local Node bridge imports an explicitly configured DevKit module, checks plan sharing, authenticates bridge requests with a local key, binds to `127.0.0.1`, and protects stored OAuth credentials with Windows DPAPI. Source inspection found no ChatGPT.com cookie/session scraping. This is a source finding; no sign-in, account permission, model availability, or live generation was tested.

Provider calls are explicit. Missing credentials return a clear unavailable response. Request reservations enforce per-league daily call/token ceilings; failed attempts remain counted. Structured schemas validate attribute completeness, roster slots and universes. League-wide identity checks run before accepting the assembled proposals, and founding approval revalidates against the current database. Parent coordinator records reserve zero tokens and do not inflate provider-call counts. Each failed franchise is retried once per explicit resume, with the provider's bounded retry policy inside each attempt.

Each independent request receives compact character-name/universe exclusions from successful siblings. Python calculates proposed OVR from the supplied position-specific attributes using the latest approved rating weights (proposed defaults during unapproved setup); the provider cannot assign arbitrary authoritative OVR. Commissioner corrections remain separate immutable proposal receipts and retain the commissioner's explicitly reviewed ratings.

Generation cancellation is checked between franchise calls. An in-flight provider response is validated and persisted before the next boundary; successful work is retained. Cancellation records partial coordinator progress and requires an explicit same-key resume. No automatic provider call runs on restart or page load.

The supported provider boundary remains server-side. No unrestricted shell/filesystem/database tools are granted to in-application GMs. Explicit opt-in AI management now selects a typed, validated strategy from supported engine choices, stores provenance, and changes actual GM valuation/draft choices. The job flag defaults to false and is immutable on retries. Invalid, timed-out or unavailable responses retain a clearly recorded deterministic fallback. This is strategic assistance, not certification of fully AI-driven trade negotiation or player evaluation. Character eligibility beyond the structured universe/identity checks remains a commissioner responsibility; prompts alone cannot establish whether an arbitrary character is a professional hockey player.

## Contracts and remaining constraints

- One backend process per database is the supported local deployment. The generation lock and single workflow worker are process-local; SQLite persists receipts, results and domain invariants. Multiple backend processes are not supported coordination infrastructure.
- Bulk generation remains a synchronous internal service method. Durable founding/offseason jobs run it outside the HTTP request, with progress available after refresh. The legacy direct AI request endpoint remains synchronous; clients should use the durable generation endpoint for large founding requests.
- Narrative source-game IDs are validated. Free text cannot be proven factually correct by schema validation alone; manual story review and authoritative event references remain necessary.
- Approved rules remain authoritative. Hybrid management is proposed, not silently selected. Emergency injury policy, franchise concepts and other unapproved league decisions were not invented.
- Independent review identified and the lead fixed conflicting manual writes, same-season configuration mismatch, and new jobs bypassing a blocked final checkpoint. The HTTP mutation guard serializes commissioner writes; final blocked offseason boundaries retain ownership until their checkpoint completes. AIStudio review controls require complete proposals so coordinator progress cannot be rendered as story content.
- Comprehensive rivalries, media discovery, and fully AI-driven negotiation/evaluation remain partial. A synthetic full-cycle run was independently verified for 38 seasons, then paused at the commissioner's request; it is not a 50-season completion. The managed-roster run exposed elevated scoring tails (see `VERIFICATION_REPORT.md`). In response, event-engine-5 spreads shot selection across positions and lowers secondary assists without hard caps; it is a proposed, uncalibrated version and has not been simulated or activated. Historical results remain unchanged.

## Inspected sources

AGENTS.md, approved league rules, architecture/development/provider documentation, backend configuration, AI schemas/services/routes/tests, Node ChatGPT bridge, backend test fixtures, frontend package/Vite configuration, workflow models/services/routes/migration, checkpoint boundaries, and existing offseason orchestration. Other agents independently inspect simulation and GM modules; their reports belong in the execution plan and verification report.
