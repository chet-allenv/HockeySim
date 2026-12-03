"""Experience follows actual dated franchise games, not offseason employment."""
from dataclasses import replace
from datetime import datetime, timezone

from app.models import GeneralManager, GeneralManagerTenure, LeagueRulesVersion, LeagueSeason, SeasonGame
from app.services.gm_careers import executive_season_participants
from app.simulation.game import ENGINE_VERSION, simulate_game
from app.simulation.policy import RulesProposal
from conftest import gm_payload
from engine_tests.test_engine import team


def test_departed_participants_receive_credit_but_between_game_and_late_hires_do_not(client, league, franchise):
    other = client.post("/api/v1/franchises", json={"league_id": league["id"], "name": "Experience Opponent", "abbreviation": "EXP", "conference": "East", "character_universe": "Test Universe"}).json()
    gm_ids = []
    for number in range(5):
        response = client.post("/api/v1/general-managers", json=gm_payload(character_name=f"Experience GM {number}"))
        assert response.status_code == 201, response.text
        gm_ids.append(response.json()["id"])
    moment = lambda day: datetime(2026, 1, day, tzinfo=timezone.utc)
    policy = replace(RulesProposal(), injury_probability=0)
    with client.app.state.session_factory() as session:
        rule = LeagueRulesVersion(league_id=league["id"], version=1, proposal=policy.payload(), fingerprint=policy.fingerprint(), status="approved")
        session.add(rule)
        session.flush()
        season = LeagueSeason(league_id=league["id"], season=1, rules_id=rule.id, random_seed=42, engine_version=ENGINE_VERSION, status="playoffs_complete")
        session.add(season)
        session.flush()
        # GM0 and GM2 served actual games, including closed appointments and
        # multiple franchises. GM1/GM4 served only between games; GM3/GM4 are
        # the current hires after the final game. Current status cannot decide.
        intervals = [(0, franchise["id"], 1, 11), (1, franchise["id"], 11, 15),
                     (2, franchise["id"], 15, 21), (3, franchise["id"], 21, None),
                     (2, other["id"], 1, 11), (4, other["id"], 11, 15),
                     (0, other["id"], 15, 21), (4, other["id"], 21, None)]
        for gm_index, team_id, first, last in intervals:
            session.add(GeneralManagerTenure(gm_id=gm_ids[gm_index], franchise_id=team_id, started_season=1,
                started_at=moment(first), ended_at=moment(last) if last else None,
                ended_season=1 if last else None, end_reason="replaced" if last else None))
        for gm_index, team_id in [(3, franchise["id"]), (4, other["id"])]:
            executive = session.get(GeneralManager, gm_ids[gm_index])
            executive.job_status, executive.current_franchise_id = "active", team_id
        session.flush()
        assert executive_season_participants(session, season) == set()
        for number, day in enumerate((10, 20), 1):
            played = simulate_game(team(franchise["id"]), team(other["id"]), number, policy)
            session.add(SeasonGame(season_id=season.id, competition="regular", game_number=number, schedule_round=number,
                home_franchise_id=franchise["id"], away_franchise_id=other["id"], random_seed=number,
                payload=played.payload(), played_at=moment(day)))
        session.add(SeasonGame(season_id=season.id, competition="regular", game_number=3, schedule_round=3,
            home_franchise_id=franchise["id"], away_franchise_id=other["id"], random_seed=3))
        session.flush()
        assert executive_season_participants(session, season) == {gm_ids[0], gm_ids[2]}
        assert all(session.get(GeneralManager, gm_id).executive_experience == 0 for gm_id in gm_ids)
