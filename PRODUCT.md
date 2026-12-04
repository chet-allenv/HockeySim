# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

The owner is the sole user and acts as commissioner by default. They set up the league, approve its rules and exceptions, run seasons, review results, and maintain its history from their local browser.

## Product Purpose

Crossover Hockey League 2.0 gives the commissioner a persistent workspace for running a fictional crossover hockey league. A successful season leaves a record the commissioner can inspect and recover, from game events and standings to career milestones and roster changes.

## Positioning

Commissioner-approved character pools bring figures from different worlds into a shared hockey league. An event-based simulation produces game results and statistics, while league rules govern how characters enter the draft, move between franchises, develop, and retire across seasons.

## Operating Context

- The commissioner reviews founding franchises, GMs, rosters, ratings, and rules before approving setup. Regular season, playoffs, offseason, and next-season advancement are explicit operations with opportunities for review.
- League operations run locally against one SQLite database. The commissioner can inspect standings, injuries, game replays, transaction activity, career records, awards, and archived news, and can export league data to Excel or recover from a verified checkpoint.
- Durable jobs persist progress across interruptions. The commissioner explicitly resumes blocked work, with completed games, stages, and successful franchise results retained.

## Capabilities and Constraints

- The commissioner has final authority over rules, setup, exceptions, and disputed transactions. Founding franchises, players, and GMs require commissioner approval. Unresolved rules stay open for review.
- New characters enter through the annual draft or approved founding rosters. Established free agency is limited to existing league players.
- SQLite is the authoritative record and Excel exports are derived from it. The engine derives game results and statistics from events. Approved rules and engine versions remain traceable in historical records.
- Deterministic management and reviewed prospects support play without AI credentials. Optional AI can propose content or strategy under explicit authorization and league validation. Narrative content follows recorded results. GM private profiles stay private.
- The 50-plus-season history requirement is a preservation target. Verification claims belong in the project verification report.

## Brand Commitments

Crossover Hockey League 2.0 is the league and product name. HockeySim is the repository and launcher name.

## Evidence on Hand

- [League Rules](docs/LEAGUE_RULES.md) defines the commissioner-approved baseline and records open decisions.
- [README](README.md) documents the installed workflow, optional AI modes, and history and recovery features.
- [Verification Report](docs/VERIFICATION_REPORT.md) records the scope and limits of testing.

## Product Principles

1. Keep the commissioner in control of approvals, phase transitions, and provider work.
2. Make outcomes traceable to game events, rule versions, and recorded decisions.
3. Preserve player and franchise identities, careers, roster intervals, GM tenures, and historical ratings across seasons.
4. Make interruption and recovery routine by preserving committed progress and supporting verified checkpoints.
