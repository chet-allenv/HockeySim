from uuid import uuid4

from sqlalchemy import select, text

from app.models import GeneralManagerPrivateProfile, RosterMembership
from conftest import gm_payload, player_payload


def trading_teams(client, league):
    teams = []
    for number in range(2):
        response = client.post("/api/v1/franchises", json={"league_id": league["id"], "name": f"Trade Test {number}", "abbreviation": f"X{number}", "conference": "East", "character_universe": "Test Universe"})
        assert response.status_code == 201, response.text
        team = response.json()
        gm = client.post("/api/v1/general-managers", json=gm_payload(character_name=f"Trade GM {number}", current_franchise_id=team["id"])).json()
        with client.app.state.session_factory() as session:
            session.get(GeneralManagerPrivateProfile, gm["id"]).preferences = {"minimum_trade_ratio": .9, "universe_loyalty": 0, "internal_notes": "PRIVATE_TRADE_MARKER"}
            session.commit()
        for index, slot in enumerate(("C", "LW", "RW", "LD", "RD", "G", "B1", "B2", "B3")):
            response = client.post("/api/v1/players", json=player_payload(f"Trade Player {number}-{index}", slot if index < 6 else "C", franchise_id=team["id"], assigned_position=slot))
            assert response.status_code == 201, response.text
        teams.append(team)
    with client.app.state.engine.begin() as connection:
        connection.execute(text("UPDATE leagues SET current_phase='offseason' WHERE id=:id"), {"id": league["id"]})
    return teams


def proposal(client, league, teams):
    rosters = [client.get(f"/api/v1/franchises/{team['id']}/roster").json() for team in teams]
    bench = [next(member for member in roster if member["assigned_position"] == "B1") for roster in rosters]
    payload = {"offering_franchise_id": teams[0]["id"], "receiving_franchise_id": teams[1]["id"], "offered_player_ids": [bench[0]["player_id"]], "requested_player_ids": [bench[1]["player_id"]], "request_key": str(uuid4())}
    response = client.post(f"/api/v1/leagues/{league['id']}/trades", json=payload)
    assert response.status_code == 201, response.text
    return response.json(), bench


def test_agreed_trade_is_atomic_historical_private_and_idempotent(client, league):
    teams = trading_teams(client, league)
    trade, bench = proposal(client, league, teams)
    prefix = f"/api/v1/leagues/{league['id']}/trades/{trade['id']}"
    assert client.post(f"{prefix}/execute").status_code == 409
    accepted = client.post(f"{prefix}/negotiate")
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "accepted"
    assert "PRIVATE_TRADE_MARKER" not in accepted.text and "internal_value" not in accepted.text
    completed = client.post(f"{prefix}/execute")
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "completed"
    for old, new_team in zip(bench, reversed(teams)):
        player = client.get(f"/api/v1/players/{old['player_id']}").json()
        assert player["current_franchise_id"] == new_team["id"]
        history = client.get(f"/api/v1/players/{old['player_id']}/roster-history").json()
        assert history[0]["id"] == old["id"] and history[0]["end_date"] is not None
        assert history[-1]["end_date"] is None
    with client.app.state.session_factory() as session:
        before = list(session.scalars(select(RosterMembership.id)))
    assert client.post(f"{prefix}/execute").json()["id"] == trade["id"]
    with client.app.state.session_factory() as session:
        assert list(session.scalars(select(RosterMembership.id))) == before


def test_trade_rejects_stale_membership_after_negotiation(client, league):
    teams = trading_teams(client, league)
    trade, bench = proposal(client, league, teams)
    prefix = f"/api/v1/leagues/{league['id']}/trades/{trade['id']}"
    assert client.post(f"{prefix}/negotiate").json()["status"] == "accepted"
    roster = client.get(f"/api/v1/franchises/{teams[0]['id']}/roster").json()
    entries = [{"player_id": member["player_id"], "membership_id": member["id"], "assigned_position": "B2" if member["assigned_position"] == "B1" else "B1" if member["assigned_position"] == "B2" else member["assigned_position"]} for member in roster]
    assert client.put(f"/api/v1/franchises/{teams[0]['id']}/lineup", json={"assignments": entries}).status_code == 200
    assert client.post(f"{prefix}/execute").status_code == 409
    assert client.get(f"/api/v1/players/{bench[0]['player_id']}").json()["current_franchise_id"] == teams[0]["id"]


def test_trade_request_key_cannot_be_reused_for_different_players(client, league):
    teams = trading_teams(client, league)
    trade, bench = proposal(client, league, teams)
    payload = {"offering_franchise_id": teams[0]["id"], "receiving_franchise_id": teams[1]["id"], "offered_player_ids": [bench[0]["player_id"]], "requested_player_ids": [bench[1]["player_id"]], "request_key": trade["request_key"]}
    assert client.post(f"/api/v1/leagues/{league['id']}/trades", json=payload).json()["id"] == trade["id"]
    payload["offered_player_ids"] = [client.get(f"/api/v1/franchises/{teams[0]['id']}/roster").json()[0]["player_id"]]
    assert client.post(f"/api/v1/leagues/{league['id']}/trades", json=payload).status_code == 409
