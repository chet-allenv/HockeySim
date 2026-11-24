from sqlalchemy import text

from conftest import player_payload


def add_player(client, franchise, name, slot):
    response = client.post("/api/v1/players", json=player_payload(
        name, slot if slot in ("C", "LW", "RW", "LD", "RD", "G") else "C",
        franchise_id=franchise["id"], assigned_position=slot,
    ))
    assert response.status_code == 201, response.text
    return response.json()


def roster(client, franchise):
    return client.get(f"/api/v1/franchises/{franchise['id']}/roster").json()


def save_lineup(client, franchise, memberships, positions):
    return client.put(f"/api/v1/franchises/{franchise['id']}/lineup", json={"assignments": [
        {"player_id": m["player_id"], "membership_id": m["id"], "assigned_position": positions.get(m["player_id"], m["assigned_position"])}
        for m in memberships
    ]})


def test_atomic_lineup_swap_preserves_history_and_rejects_stale_edits(client, franchise):
    starter = add_player(client, franchise, "Starter", "C")
    bench = add_player(client, franchise, "Bench", "B1")
    original = roster(client, franchise)
    response = save_lineup(client, franchise, original, {starter["id"]: "B1", bench["id"]: "C"})
    assert response.status_code == 200, response.text
    assert {m["player_id"]: m["assigned_position"] for m in response.json()} == {starter["id"]: "B1", bench["id"]: "C"}
    history = client.get(f"/api/v1/franchises/{franchise['id']}/roster-history").json()
    assert len(history) == 4
    assert all(m["end_date"] is not None for m in history[:2])
    assert all(m["end_date"] is None for m in history[2:])
    assert save_lineup(client, franchise, original, {}).status_code == 409
    assert len(client.get(f"/api/v1/franchises/{franchise['id']}/roster-history").json()) == 4


def test_lineup_noop_does_not_create_history(client, franchise):
    add_player(client, franchise, "No-op", "C")
    original = roster(client, franchise)
    assert save_lineup(client, franchise, original, {}).status_code == 200
    assert roster(client, franchise) == original
    assert len(client.get(f"/api/v1/franchises/{franchise['id']}/roster-history").json()) == 1


def test_lineup_must_include_every_member_and_eligible_unique_slots(client, franchise):
    first = add_player(client, franchise, "Center", "C")
    second = add_player(client, franchise, "Reserve", "B1")
    original = roster(client, franchise)
    assert save_lineup(client, franchise, original[:1], {}).status_code == 409
    assert save_lineup(client, franchise, original, {second["id"]: "C"}).status_code == 422
    assert save_lineup(client, franchise, original, {first["id"]: "G"}).status_code == 422
    assert roster(client, franchise) == original


def test_assign_existing_release_and_reassign_preserves_canonical_identity(client, franchise):
    player = client.post("/api/v1/players", json=player_payload("Existing")).json()
    path = f"/api/v1/players/{player['id']}/roster"
    initial = {"expected_membership_id": None, "franchise_id": franchise["id"], "assigned_position": "C"}
    response = client.put(path, json=initial)
    assert response.status_code == 200, response.text
    membership = response.json()["membership"]
    assert response.json()["changed"] is True
    assert client.put(path, json=initial).status_code == 409
    same = initial | {"expected_membership_id": membership["id"]}
    assert client.put(path, json=same).json()["changed"] is False
    release = {"expected_membership_id": membership["id"], "franchise_id": None, "assigned_position": None}
    assert client.put(path, json=release).json() == {"membership": None, "changed": True}
    assert client.get(f"/api/v1/players/{player['id']}").json()["current_franchise_id"] is None
    assert client.put(path, json=initial).status_code == 200
    history = client.get(f"/api/v1/players/{player['id']}/roster-history").json()
    assert len(history) == 2
    assert history[0]["end_date"] is not None and history[1]["end_date"] is None
    assert len(client.get("/api/v1/players").json()) == 1


def test_failed_reassignment_keeps_original_ownership_and_history(client, franchise, league):
    player = add_player(client, franchise, "Moving", "C")
    other = client.post("/api/v1/franchises", json={"league_id": league["id"], "name": "Other", "abbreviation": "OTH", "conference": franchise["conference"], "character_universe": franchise["character_universe"]}).json()
    add_player(client, other, "Occupied", "C")
    original = roster(client, franchise)[0]
    response = client.put(f"/api/v1/players/{player['id']}/roster", json={"expected_membership_id": original["id"], "franchise_id": other["id"], "assigned_position": "C"})
    assert response.status_code == 409
    assert roster(client, franchise) == [original]
    assert len(client.get(f"/api/v1/players/{player['id']}/roster-history").json()) == 1
    success = client.put(f"/api/v1/players/{player['id']}/roster", json={"expected_membership_id": original["id"], "franchise_id": other["id"], "assigned_position": "B1"})
    assert success.status_code == 200
    assert roster(client, franchise) == []
    assert success.json()["membership"]["franchise_id"] == other["id"]


def test_retired_and_wrong_universe_players_cannot_be_assigned(client, franchise):
    for name, overrides in (("Retired", {"career_status": "retired"}), ("Outsider", {"character_universe": "Different"})):
        player = client.post("/api/v1/players", json=player_payload(name, **overrides)).json()
        response = client.put(f"/api/v1/players/{player['id']}/roster", json={"expected_membership_id": None, "franchise_id": franchise["id"], "assigned_position": "C"})
        assert response.status_code in (409, 422)
        assert client.get(f"/api/v1/players/{player['id']}/roster-history").json() == []


def test_in_season_lineup_edits_do_not_enable_founding_releases(client, franchise, league):
    player = add_player(client, franchise, "Phase Guard", "C")
    original = roster(client, franchise)
    with client.app.state.engine.begin() as connection:
        connection.execute(text("UPDATE leagues SET current_phase='regular_season' WHERE id=:id"), {"id": league["id"]})
    assert save_lineup(client, franchise, original, {player["id"]: "B1"}).status_code == 200
    assert client.put(f"/api/v1/players/{player['id']}/roster", json={"expected_membership_id": original[0]["id"], "franchise_id": None}).status_code == 409
    assert roster(client, franchise)[0]["assigned_position"] == "B1"


def test_history_pagination_and_required_expected_membership(client, franchise):
    player = add_player(client, franchise, "History", "C")
    path = f"/api/v1/players/{player['id']}"
    assert client.put(f"{path}/roster", json={"franchise_id": franchise["id"], "assigned_position": "B1"}).status_code == 422
    assert len(client.get(f"{path}/roster-history?limit=1").json()) == 1
    assert client.get(f"{path}/roster-history?offset=1").json() == []
    assert client.get("/api/v1/players/99999/roster-history").status_code == 404
