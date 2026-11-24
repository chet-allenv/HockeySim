# Roadmap

1. **Foundation validation:** Install dependencies in a network-enabled development environment, run backend migration/API tests and frontend checks, resolve failures, manually smoke-test integration, and commit the npm lockfile with the validated initial application.
2. **Roster and front-office management:** Setup assignment/release, atomic lineup editing, historical memberships, retirement review, GM appointment/replacement/dismissal and tenure history, and public commissioner activity are implemented in source, pending runtime/migration verification. Competitive transfers belong to the trade/free-agency milestone. In-season GM workflows remain deferred.
3. **Ratings and development:** Commissioner-approved versioned position-weighted OVR formulas, season snapshot services, experience-based development and retirement rules, and reviewable proposed changes.
4. **Hockey simulation:** Approved schedule/tiebreaker/overtime rules, event-level games, reconciled statistics, deterministic seeded replays, injury lifecycle, phase idempotency, and validated checkpoint backups/restores.
5. **Playoffs:** Separate operation, four qualifiers per conference, three best-of-seven rounds, first-to-four termination, bracket and history.
6. **Autonomous GMs:** Independent instances of one deterministic implementation; team evaluation, hidden valuations, strategies, and logged decisions with public/private boundaries.
7. **Trades and free agency:** Atomic ownership changes, proposals/counteroffers and eligibility checks; established-player free agency only. Contracts/salary rules require commissioner decisions.
8. **Annual draft:** One new eligible character per franchise per offseason, canonical identity protection, approved order and theme rules, persistent selections and history.
9. **Optional OpenAI assistance:** Explicit commissioner-triggered scouting, structured prospect suggestions, dialogue, recaps, and news; bounded usage, retries, timeouts, validation, and no authority over results.
10. **Historical analytics:** Season/career leaderboards, awards, records, player/GM career timelines, richer Excel workbooks, history UI, and verified 50+ season retention/performance.

Commissioner approval of franchise identities, characters, ratings, and unresolved rules is required before a full league simulation. This does not block development of the application foundation.
