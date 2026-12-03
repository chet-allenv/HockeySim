# Refactor execution plan

The commissioner brief is `HOCKEYSIM_AGENTIC_REFACTOR.md` (2026-12-01). Approved domain rules remain in LEAGUE_RULES.md; hybrid management, emergency players and new draft mechanics are not approved by this refactor.

Repository inspection found a clean Git tree, migrations 0001–0008, existing event simulation, retained historical data, deterministic agents, optional AI, checkpoint exports and React routes. No reset, remote push or live provider calls are authorized or performed. Shared working directory is used with disjoint file ownership; no isolated worktree integration is claimed.

| Workstream / owner | Scope and forbidden changes | Dependencies / acceptance | Status / tests |
|---|---|---|---|
| A / simulation subagent | Simulation attributes, legal injury substitutions, versioned replay; no schema or injury rule amendments | Preserve legacy games and legal roster constraints | Implemented and independently tested; engine sensitivity, injury, legacy continuation/replay; 38/50 full-cycle endurance seasons independently reconciled, paused at the commissioner's request; scoring distribution flagged for follow-up |
| B / GM intelligence subagent | Agent strategies, trade market, draft transaction planning; no schema or private data exposure | Existing offseason operation markers; bounded mutually accepted trades | Implemented and tested: differentiated valuations, bounded trades, legal draft/FA recovery, contextual strategy and bounded employment; opt-in AI strategy integration independently verified with mocked providers |
| C / AI integration subagent (initial QA owner) | Per-franchise resumable generation, typed validation, retry progress; no automatic provider calls | Existing AIUsageRecord, aggregate response compatibility | Implemented and tested: independent franchise receipts, recovery, cancellation, weighted proposed OVR, loopback security; no live provider calls |
| D/E / lead | Persistent job model/migration, coordinated offseason, restart/retry/cancellation, consistent backup | Serialize schema/API changes; idempotent stages; no transaction across AI | Implemented and tested: additive migration, phase/founding/offseason jobs, interruption, duplicates, boundaries, cancellation and restore |
| F / lead + GM subagent | Offseason polling/progress and deterministic reviewed-class path | Stable job API, real progress and errors | Implemented; TypeScript and 28 managed component tests passed; normal Vite production build and browser QA remain blocked/unperformed |
| G / lead | Preserve portraits/cards/news; prioritize authoritative data | No scraping or invented outcomes | Existing portraits/cards preserved; factual newsroom and rivalry evidence added and independently tested; fuller media/career scope remains |
| H / QA subagent then independent cross-review | Baselines, regression, migration, restoration, endurance and verification report | Independently inspect integration; never infer live/browser success | Baseline 74 passed; latest backend suite 190 passed; backup restored/migrated independently; 38 completed endurance seasons reconciled; scoring distribution and incomplete 50-season scope documented |

Each delegated workstream received role, owned paths, constraints, expected deliverables and testing/reporting responsibilities. Reports must list inspected and changed files, decisions, actual tests, limitations and integration requirements. The lead reviews integration and remains responsible for the whole application.

## Shared contracts

- Preserve existing public domain endpoints; new jobs return explicit public schemas with progress, error, resume/cancel eligibility.
- SQLite is authoritative. Job identity is unique per league/season/kind; irreversible stages use domain idempotency markers and stable request keys.
- The worker runs in the single local backend process. Restart interrupts work at persisted stage boundaries; explicit resume must not trigger surprise paid requests.
- AI generation children retain successes and never hold a write transaction during network requests. No AI credentials means reviewed eligible prospects can be used; no fabricated characters.
- Rule gates remain actionable failures. Missing legal goalie depth cannot create emergency players or exceed caps.

## Unresolved decisions and verification limits

- Emergency injury policy, hybrid default and material league rule changes require commissioner decisions; do not invent them.
- Fifty-season verification must execute full isolated cycles, not relabel the existing sparse history fixture as endurance. The current full-cycle synthetic run stopped at 38 seasons at the commissioner's request; see `VERIFICATION_REPORT.md`.
- Browser QA and live provider testing must be reported separately from static checks/mocked tests.

## Integration phases and reports

Three native subagents cover the eight logical roles; these are not eight simultaneously running agents. Work occurred in the shared checkout with explicit file ownership, not isolated Git worktrees. No commits or remote pushes were made. The original tracked tree was clean and existing ignored league data was preserved.

- Phase 0 complete: repository/rules/schema/routes inspection, baseline 74 backend tests, source audit and consistent real-database backup. QA independently restored the backup and migrated only its disposable copy.
- Phase 1 implemented/verified: lead owns schema0009 and durable worker contracts; simulation agent independently tested request duplication, concurrent submissions, restart, cancellation, final checkpoint ownership, migration and restored legacy-engine metadata.
- Phase 2 implemented/verified in focused/integration tests: GM agent owns meaningful valuations, bounded market, candidate-before-cut draft planning, legal established-player recovery and contextual careers. Routine deterministic management does not require individual approvals. Opt-in typed AI strategy changes actual decisions with recorded fallback; default remains deterministic.
- Phase 3 implemented with limits: per-franchise durable founding generation, progress/retry, individual regeneration, package corrections preserving raw provider drafts, bulk approval and existing manual setup. More sophisticated balance/editing UX remains follow-up work.
- Phase 4 implemented with verification limits: phase-aware dashboard, phase job progress, resumable founding/offseason, advanced commissioner controls, newsroom and executive detail routes. Component tests use an alternate installed-TypeScript transform; no browser QA or successful normal production build is claimed.
- Phase 5 partial: engine4/legacy3 compatibility and measured scoring sensitivity/calibration, contextual GM decisions and bounded registered-pool employment, factual reports and rivalry evidence. Media discovery, richer voluntary executive career exits and fully AI-driven negotiation are not claimed complete.
- Phase 6 in progress: full suites, migration/restoration, multi-seed calibration and full isolated cycles. The long run started before later integration fixes; source fingerprints and any latest-code resumes must be recorded with results. An injury-enabled fixture correctly stopped on an unavailable legal RW replacement, preserving state.

Detailed executed results and remaining blockers belong in VERIFICATION_REPORT.md; investigated defects and security findings belong in TECHNICAL_AUDIT.md. Neither a passing sparse-history test nor an injury-disabled fixture establishes unrestricted injury-enabled fifty-season play.

Later preservation reviews fixed two edge cases: executive season credit is granted exactly once during advancement to GMs whose dated tenures include an actual franchise game, and valid supported legacy calibration approvals continue selecting their recorded engine after frozen offseasons. Post-snapshot tests independently exercise both. Launcher deterministic startup no longer requires ChatGPT setup; migration-only helpers back up pending upgrades before applying them. Service launch/browser behavior is still unverified.
