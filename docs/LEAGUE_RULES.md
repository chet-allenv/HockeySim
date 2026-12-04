# Crossover Hockey League 2.0 — League Rules

> **Status:** Commissioner-approved design baseline. This document defines league behavior, not a claim that any feature has been implemented. Where a choice is marked **TBD**, obtain commissioner approval before simulation.

## 1. Authority and scope

- The commissioner has final authority over league setup, exceptions, rules changes, and disputed transactions.
- The league is a persistent, fictional crossover hockey simulation. The Python engine is authoritative for games, standings, statistics, validation, and transactions; narrative AI must not fabricate or overwrite results.
- SQLite is the **single source of truth**. Excel workbooks are derived exports, not independently editable canonical data.
- Preserve all seasons, player careers, GM careers, trades, drafts, awards, and game results for 50+ seasons.
- Do **not** invent franchises, founding players, or founding GMs without commissioner approval.

## 2. League structure

| Rule | Value |
|---|---|
| Franchises | 16 |
| Conferences | 2, with 8 teams each |
| Proposed regular season | 40 games per franchise |
| Total games under proposed format | 320 |
| Standings points | Win 2; overtime/shootout loss 1; regulation loss 0 |
| Playoff qualifiers | Top 4 per conference |
| Playoff rounds | Conference semifinals, conference finals, championship final |
| Series format | Best of 7, first to 4 wins |
| League phase progression | Setup → Regular season → Playoffs → Offseason → Next season |

- New seasons use the proposed 40-game format; historical rule versions retain their recorded 80-game format where applicable.
- The in-game calendar begins on September 1, 2000 for Season 1. Each following season begins September 1 of the next in-game year.
- Regular-season games are assigned in-game dates from September through March. Advancing the calendar simulates games through a selected date while preserving completed game records; roster and activity history use the same league clock.
- Schedule generation must give each franchise the game count in its approved rules, with no duplicate game IDs and no team playing itself.
- Conference alignment, schedule balancing, tiebreakers, overtime format, and home-ice rules require commissioner approval before the first full season (**TBD**).
- A regular season and its playoffs are **separate operations**. Running a season must not silently advance the playoffs or offseason.
- Playoff series must end when one team reaches four wins; do not force seven games or overtime finishes.

## 3. Roster and lineup rules

- Maximum **9 active players** per franchise.
- Starting lineup: **C, LW, RW, LD, RD, G** (six starters, including a goalie).
- Up to **3 bench players**. At least one goalie is required; a valid starting goalie is mandatory to play.
- Every active player belongs to at most one franchise at a time.
- Roster membership is historical: trades and departures close prior membership records rather than overwriting them.
- Position eligibility, injuries, and roster limits must be validated transactionally before a game or transaction is finalized.
- A team's GM is an executive, **not** one of its nine players.

## 4. Character eligibility and identity

- Each franchise has a commissioner-approved thematic character pool or universe.
- New characters enter the league **only through the annual draft** (apart from commissioner-approved founding rosters). Each franchise drafts **one new player per offseason**.
- **Free agency is restricted to established league players** previously released, dropped, or left unsigned. Do not introduce fresh characters as free agents.
- Players acquired through trades or established free agency may be from outside their new franchise's theme.
- A character must have a stable, unique player identity. No duplicate simultaneously active versions without an explicit commissioner exception.
- Real professional hockey players are prohibited from future drafts and signings. **Wayne Gretzky is grandfathered in** as the humorous exception, retaining his existing established International Joes history and statistics if that history is imported.
- The **International Joes** may draft real-world celebrities and public figures from any country, excluding professional hockey players under the rule above.
- The **Jerusalem Shepherds** may draft biblical figures from both the Old and New Testaments.
- Franchise names and initial rosters are not finalized in this document. Historical franchise concepts are not automatically confirmed as the 2.0 lineup.

## 5. Player ratings

Skater attributes, on a 1–99 scale:

| Code | Attribute |
|---|---|
| SKT | Skating |
| SHT | Shooting |
| PAS | Passing |
| DEF | Defense |
| PHY | Physicality |
| IQ | Hockey intelligence |
| STA | Stamina |
| DISC | Discipline |

Goalie attributes, on a 1–99 scale:

| Code | Attribute |
|---|---|
| REF | Reflexes |
| POS | Positioning |
| GLO | Glove |
| BLK | Blocking |
| REC | Rebound control |
| MOV | Movement |
| IQ | Hockey intelligence |
| STA | Stamina |

- Overall rating (OVR) is **position-weighted**, not a simple universal average. Potential (POT), archetype, consistency, injury proneness, and morale are distinct attributes.
- Most players should be around **70–84 OVR**; ratings of 90+ are rare and meaningful.
- Defensive specialists and goalies must be able to earn high OVR without scoring many points.
- Rating formulas and archetype modifiers must be versioned, testable, and commissioner-reviewable.
- AI may propose ratings, but the commissioner approves founding ratings and the backend validates all ranges.

## 6. Experience, development, and retirement

- **Canonical age does not matter.** A character's age in their original franchise or fictional world has no impact on progression or retirement.
- Development is based on **seasons of league experience**, potential, performance, opportunity, and controlled randomness.

| League experience | Typical phase |
|---|---|
| 0 seasons | Rookie |
| 1–3 | Developing |
| 4–7 | Prime |
| 8–11 | Veteran |
| 12–15 | Late career |
| 16+ | Legendary longevity |

- These are descriptive ranges, **not rigid mandatory retirement thresholds**.
- Ordinary yearly improvement is typically +0 to +3 OVR; exceptional gains of +3 to +5 should be uncommon. Declines of −1 to −2 are typical in declining seasons, with plausible outliers.
- Retirement is permanent for playing careers. Retired players can later become GMs, but cannot return as active players.
- Persist a season-by-season ratings history; never overwrite past ratings.

## 7. Hockey simulation and statistics

- Target a believable hockey scoring environment around **3.0 goals per team per game**, with season-to-season and team-to-team variance.
- A 100-point season is exceptional; 115 points is historic. Fifty goals is significant; sixty goals is rare.
- These are calibration guides, not hard caps or guaranteed distributions.
- Player archetypes, attributes, lineups, team strategy, morale, and injuries must meaningfully influence results.
- Simulate underlying games/events, then **derive** team and player statistics. Never independently invent aggregate totals that fail to reconcile.
- For every game, validate final scores, credited goals/assists, shots, goalie saves/goals allowed (accounting explicitly for empty-net situations), and standings points.
- For every season, validate the game count in its approved rules, the corresponding games per team, wins/losses consistency, team goals for/against, player totals, and playoff advancement.
- Seed the random number generator, store seed and engine version, and support reproducible replays from an equivalent checkpoint.
- Injuries should occur at plausible rates, be logged, affect eligibility and performance, and have explicit recovery handling.

## 8. Playoffs

- Four qualifiers from each conference compete in three best-of-seven rounds to determine one champion.
- The model must naturally permit sweeps, five-game, six-game, and seven-game series; repeat champions and dynasties are possible.
- Long-run approximate series-length reference: **4 games 12%, 5 games 25%, 6 games 33%, 7 games 30%**. These are diagnostics, **not quotas** to enforce.
- Overtime is possible but not obligatory. Championship clinchers can be decisive wins, not always Game 7 overtime.
- Persist individual playoff games, series results, bracket, champion, and player playoff statistics separately from regular-season data.

## 9. General managers

- Each operational franchise has **exactly one active GM**.
- GMs must be eligible characters from the franchise's universe or eligible retired players associated with the franchise, subject to commissioner approval.
- An active player cannot simultaneously serve as GM. Retired players who become GMs remain retired as players.
- GMs have public 1–99 ratings for **trading, drafting, player development, negotiation, analytics, leadership, and risk management**.
- GMs also have broad public strategies/personas (for example aggressive, patient, win-now, rebuilding, loyal, opportunistic).
- **Partially hidden personalities and exact private trade valuations are required.** Private thresholds, biases, and preferences must not be leaked through normal UI/API endpoints.
- Track GM appointments, firings, tenure, executive achievements, trades, and draft history.
- Implement GMs as distinct instances of a common agent architecture, not sixteen unrelated scripts or mandatory continuous LLM sessions.

## 10. Autonomous GM decisions and trades

- GMs can evaluate rosters, choose strategies, make offers, negotiate/counteroffer, draft, sign established free agents, and adjust lineups.
- Player valuation should consider OVR, POT, position, league experience, fit, scarcity, team needs, strategy, and GM personality. Equal OVR does **not** imply equal trade value.
- GM private valuations are internal decision inputs, not universal player prices.
- Trades must be agreed upon by relevant GMs and then validated atomically by the backend for ownership, roster cap, eligibility, and any other approved restrictions.
- Log proposals, counteroffers, rejections, acceptances, and completed transactions. Never record a proposed trade as completed before validation and commit.
- The commissioner retains override/approval authority as defined by future UI controls.
- Deterministic Python logic should handle rules and calculations. Optional LLM calls may help with strategic interpretation, negotiation dialogue, scouting, and narrative, but **must not directly mutate the database**.

## 11. Draft and free agency

- Each offseason, every franchise receives **one draft selection for one new character**, unless a commissioner-approved rule change says otherwise.
- Draft prospects must come from the drafting franchise's eligible pool unless commissioner-approved traded-pick rules alter eligibility. **Pick trading and its effect on theme eligibility are TBD**; do not assume behavior.
- New characters must not be smuggled into the league via free agency or trade generation.
- Established free agents retain complete player IDs, ratings history, and career statistics.
- Draft history must record season, selection order, selecting team, prospect identity, ratings at selection, and subsequent ownership changes.
- Draft order, lotteries, pick trades, contract rules, salary caps, and signing priorities are **TBD** and must be approved before implementation.

## 12. Persistence, exports, and checkpoints

- SQLite is authoritative. Use schema migrations, foreign keys, uniqueness checks, transactions, and historical tables.
- Excel is a **read-only-style generated export** from canonical database data, not a parallel source of truth.
- Planned workbook views include: league dashboard, franchise directory, player directory, player attributes, skater stats, goalie stats, team stats, game results, playoff history, roster history, transactions, draft history, awards, championship history, career leaderboards, records, injuries, GM directory, GM career history, GM transactions, trade negotiations, league rules, validation, and simulation metadata.
- Save recoverable checkpoints at **league founding, end of regular season, end of playoffs, and end of offseason**.
- Checkpoints should include the SQLite backup, simulation version/seed, league phase, validation report, and companion Excel export where supported.
- Never silently overwrite or discard historical records. Schema changes require migrations and migration tests.
- Backups should be restorable and verified, not merely file copies presumed to work.

## 13. User workflow and controls

- **Run the season:** Simulate only the regular season, then stop for review.
- **Run the playoffs:** Simulate the playoff bracket for that completed regular season, then stop.
- **Offseason time:** Run the approved offseason workflow, including progression, retirements, draft, established-player free agency, and GM actions, then stop.
- Operations must be idempotency-protected: accidental double-clicks or retries cannot advance the same phase twice.
- Show validation errors rather than proceeding with incomplete rosters or league setup.
- Support commissioner review of standings, statistics, injuries, GM decisions, negotiations, and exports between phases.

## 14. Images and character portraits

- Player and GM records may reference a portrait, source, licensing/attribution metadata, and a placeholder fallback.
- Allow commissioner-selected or manually uploaded approved artwork, with future support for licensed image discovery or generated portraits.
- Do not automatically scrape and redistribute copyrighted artwork without permission or a suitable legal basis.
- Missing portraits must never block simulation.

## 15. AI integration boundaries

- OpenAI API usage is optional and separate from the deterministic engine.
- Use AI for proposed character attributes, scouting, GM dialogue/reasoning, articles, and season recaps—not for calculating every game or storing authoritative totals.
- Use structured outputs, validation, retries with bounds, request logging, and usage/cost limits.
- The application must function without an API key; AI-assisted features should degrade gracefully.
- API credentials remain server-side and are never committed to Git or sent to the browser.

## 16. Approval gates and unresolved rules

**Do not start a full league simulation until the commissioner approves:**

1. The 16 franchise identities, character pools, and conference alignment.
2. Founding GMs and their public/private profiles.
3. Founding rosters, positions, archetypes, and initial player ratings.
4. Simulation tuning and any still-TBD rules (schedule balancing, tiebreakers, overtime, draft order, contracts, etc.).
5. A successful test season with reconciled statistics and valid playoff outcomes.

The application can be built incrementally before these approvals. **No missing rule should be silently invented and treated as official.**

## 17. Engineering invariants

- One canonical player ID per player; one active team per player.
- No active roster above nine players.
- A game cannot run with an invalid lineup.
- A retired player cannot be drafted, signed, or reactivated.
- A GM cannot simultaneously be an active player.
- No new character enters outside the approved founding process or annual draft.
- Regular-season games, points, goals, shots, and player stats reconcile exactly under the approved scoring rules.
- A playoff series ends at four wins and cannot produce extra games.
- Every irreversible phase transition is logged and checkpointed.
- Private GM values remain private except through authorized commissioner tooling.
- Excel output is reproducible from SQLite and does not independently modify league state.

---

**Change control:** When the commissioner approves a rule change, update this document, record its effective season and engine/schema implications, and preserve the historical ruleset used for earlier seasons.
