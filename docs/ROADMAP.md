# Remaining work and product decisions

The current implementation and measured verification are described in ARCHITECTURE.md and VERIFICATION_REPORT.md. This file records remaining scope rather than asserting the complete commissioner brief has been achieved.

- Complete frontend runtime tests, production build and browser smoke testing in an environment that permits Vite/esbuild subprocesses. TypeScript checks alone do not prove browser behavior.
- Finish full-cycle 1/5/10/50-season endurance and broad roster-distribution calibration; distinguish injury-isolated engineering fixtures from unrestricted injury-enabled play.
- Decide the emergency injury policy. A legal nine-player roster can have no eligible replacement for an injured position; the engine must preserve state and stop rather than invent players, bypass caps or pretend recovery occurred.
- Confirm any desired default hybrid management mode. Deterministic management and explicit AI generation work; provider-assisted strategic reasoning must remain bounded, typed, reviewed against domain legality and supported by provenance.
- Extend AI-assisted negotiation, voluntary executive career exits, registered retired-player career transitions, dedicated GM portrait uploads, scouting and richer rivalry interpretation. Typed opt-in AI strategy, public executive detail pages and bounded registered-pool replacements are implemented. Do not invent unapproved executive characters or make retired players active again.
- Extend guided setup balance tools and editing beyond the current founding-package review/regeneration controls; retain all manual commissioner tools.
- Keep actual league rules, franchise identities, character eligibility, conference alignment, ratings and engine calibration under commissioner approval. No pick trading, unsigned rights, contracts, salary caps, emergency roster expansion or extra draft rounds are introduced by this refactor.

Read AGENT_EXECUTION_PLAN.md before assigning further workstreams. Schema changes have one owner; independent agents must review integration and tests, and keep workstream reports honest about live AI, browser and endurance coverage.
