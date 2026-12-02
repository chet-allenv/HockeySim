from io import BytesIO

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from openpyxl import load_workbook
import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError

from app.db.session import Base, make_engine
from app.models import GeneralManagerPrivateProfile, RosterMembership
from app.simulation.interfaces import SeededRandom
from app.services.ai import UnconfiguredAIService
from conftest import gm_payload, migration_config, player_payload


def test_empty_database(client):
    assert client.get("/api/v1/health").json()["database"] == "connected"
    for path in ("leagues", "franchises", "players", "general-managers"):
        assert client.get(f"/api/v1/{path}").json() == []
    assert client.get("/api/v1/players/123").status_code == 404
    assert client.get("/api/v1/players?limit=101").status_code == 422


def test_migration_fresh_upgrade_downgrade_and_model_match(tmp_path):
    url = f"sqlite:///{(tmp_path / 'migration.sqlite3').as_posix()}"
    config = migration_config(url)
    command.upgrade(config, "head")
    engine = make_engine(url)
    with engine.connect() as connection:
        assert connection.scalar(text("PRAGMA foreign_keys")) == 1
        assert "simulation_checkpoints" in inspect(connection).get_table_names()
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
    engine.dispose()
    command.downgrade(config, "base")
    engine = make_engine(url)
    assert "players" not in inspect(engine).get_table_names()
    engine.dispose()
    command.upgrade(config, "head")


def test_franchise_create_update_and_summary(client, franchise, league):
    result = client.get(f"/api/v1/franchises/{franchise['id']}").json()
    assert result["roster_count"] == 0
    assert result["general_manager_name"] is None
    assert client.patch(f"/api/v1/franchises/{franchise['id']}", json={"primary_color": "#abcdef"}).status_code == 200
    assert client.patch(f"/api/v1/franchises/{franchise['id']}", json={"primary_color": "red"}).status_code == 422
    assert client.patch(f"/api/v1/franchises/{franchise['id']}", json={"name": None}).status_code == 422
    assert client.post("/api/v1/franchises", json={key: franchise[key] for key in ("league_id", "name", "abbreviation", "conference", "character_universe")}).status_code == 409
    summary = client.get(f"/api/v1/leagues/{league['id']}/summary").json()
    assert summary == {"franchise_count": 1, "active_player_count": 0, "assigned_gm_count": 0}


def test_franchise_can_be_created_unassigned_then_assigned(client, league):
    created = client.post("/api/v1/franchises", json={"league_id": league["id"], "name": "Pending Team", "abbreviation": "PND", "character_universe": "Original"})
    assert created.status_code == 201, created.text
    assert created.json()["conference"] is None
    assigned = client.patch(f"/api/v1/franchises/{created.json()['id']}", json={"conference": "North"})
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["conference"] == "North"


def test_empty_franchise_can_be_deleted_and_activity_is_preserved(client, franchise):
    deleted = client.delete(f"/api/v1/franchises/{franchise['id']}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json() == {"deleted": True, "id": franchise["id"]}
    assert client.get(f"/api/v1/franchises/{franchise['id']}").status_code == 404
    events = client.get("/api/v1/activity").json()
    created_event = next(event for event in events if event["event_type"] == "franchise_created")
    assert created_event["franchise_id"] is None
    assert any(event["event_type"] == "franchise_deleted" for event in events)


def test_franchise_with_roster_history_cannot_be_deleted(client, franchise):
    assigned = client.post("/api/v1/players", json=player_payload(franchise_id=franchise["id"], assigned_position="C"))
    assert assigned.status_code == 201, assigned.text
    deleted = client.delete(f"/api/v1/franchises/{franchise['id']}")
    assert deleted.status_code == 409
    assert client.get(f"/api/v1/franchises/{franchise['id']}").status_code == 200


def test_balanced_conference_defaults_preserve_existing_assignments(client, league, franchise):
    for number in range(1, 16):
        response = client.post("/api/v1/franchises", json={"league_id": league["id"], "name": f"Balanced {number}", "abbreviation": f"B{number:02d}", "conference": None, "character_universe": f"Universe {number}"})
        assert response.status_code == 201, response.text
    response = client.post(f"/api/v1/leagues/{league['id']}/conferences/assign-defaults")
    assert response.status_code == 200, response.text
    teams = client.get(f"/api/v1/franchises?league_id={league['id']}").json()
    counts = {}
    for team in teams:
        counts[team["conference"]] = counts.get(team["conference"], 0) + 1
    assert sorted(counts.values()) == [8, 8]
    assert next(team for team in teams if team["id"] == franchise["id"])["conference"] == "Test East"


def test_player_ratings_persist_and_identity_is_normalized(client, franchise):
    response = client.post("/api/v1/players", json=player_payload(franchise_id=franchise["id"], assigned_position="C"))
    assert response.status_code == 201, response.text
    player = response.json()
    assert player["attributes"][0]["shooting"] == 75
    assert player["attributes"][0]["overall_rating"] == 76
    assert player["current_franchise_name"] == franchise["name"]
    assert client.get(f"/api/v1/players/{player['id']}").json()["overall_rating"] == 76
    assert client.post("/api/v1/players", json=player_payload("  TEST   player ")).status_code == 409
    assert len(client.get("/api/v1/players?search=Test&position=C&status=active").json()) == 1
    assert client.get("/api/v1/players?search=%25").json() == []


@pytest.mark.parametrize("change", [{"overall_rating": 100}, {"overall_rating": 0}, {"overall_rating": 74.5}, {"potential_rating": -2}, {"primary_position": "XX"}, {"league_experience": -1}, {"name": "  "}, {"portrait_path": "javascript:alert(1)"}])
def test_invalid_player_inputs(client, change):
    response = client.post("/api/v1/players", json=player_payload(**change))
    assert response.status_code == 422, response.text
    assert "error" in response.json()


def test_invalid_attribute_and_goalie_ratings(client):
    value = player_payload()
    value["attributes"]["skating"] = 100
    assert client.post("/api/v1/players", json=value).status_code == 422
    goalie = player_payload(position="G")
    del goalie["goalie_attributes"]
    assert client.post("/api/v1/players", json=goalie).status_code == 422
    assert client.post("/api/v1/players", json=player_payload(position="G")).status_code == 201


def test_roster_capacity_slot_eligibility_and_atomic_rollback(client, franchise):
    slots = ["C", "LW", "RW", "LD", "RD", "G", "B1", "B2", "B3"]
    for index, slot in enumerate(slots):
        response = client.post("/api/v1/players", json=player_payload(f"Roster {index}", slot if slot in slots[:6] else "C", franchise_id=franchise["id"], assigned_position=slot))
        assert response.status_code == 201, response.text
    response = client.post("/api/v1/players", json=player_payload("Tenth", franchise_id=franchise["id"], assigned_position="B1"))
    assert response.status_code == 409
    assert len(client.get("/api/v1/players").json()) == 9  # no orphan from failed transaction
    assert client.get(f"/api/v1/franchises/{franchise['id']}").json()["roster_count"] == 9


def test_roster_slot_conflict_and_wrong_universe(client, franchise):
    first = player_payload("One", franchise_id=franchise["id"], assigned_position="C")
    assert client.post("/api/v1/players", json=first).status_code == 201
    assert client.post("/api/v1/players", json=player_payload("Two", franchise_id=franchise["id"], assigned_position="C")).status_code == 409
    assert client.post("/api/v1/players", json=player_payload("Three", franchise_id=franchise["id"], assigned_position="G")).status_code == 422
    assert client.post("/api/v1/players", json=player_payload("Four", character_universe="Other", franchise_id=franchise["id"], assigned_position="B1")).status_code == 422
    assert len(client.get("/api/v1/players").json()) == 1


def test_gm_public_schema_private_protection_and_assignment(client, franchise):
    value = gm_payload(current_franchise_id=franchise["id"])
    response = client.post("/api/v1/general-managers", json=value)
    assert response.status_code == 201, response.text
    gm = response.json()
    with client.app.state.session_factory() as session:
        profile = session.get(GeneralManagerPrivateProfile, gm["id"])
        profile.preferences = {"secret_threshold": 991234, "bias": "PRIVATE_MARKER"}
        session.commit()
    for path in ("/api/v1/general-managers", f"/api/v1/general-managers/{gm['id']}", f"/api/v1/franchises/{franchise['id']}"):
        result = client.get(path)
        assert "PRIVATE_MARKER" not in result.text
        assert "secret_threshold" not in result.text
        assert "preferences" not in result.text
    assert gm["attributes"]["trading"] == 75
    assert client.post("/api/v1/general-managers", json=value | {"character_name": "Other GM"}).status_code == 409
    assert client.post("/api/v1/general-managers", json=value | {"private_profile": {"bias": 1}}).status_code == 422


def test_active_player_cannot_be_gm_and_retirement_is_permanent(client, franchise):
    player = client.post("/api/v1/players", json=player_payload(franchise_id=franchise["id"], assigned_position="C")).json()
    gm = gm_payload(character_name=player["name"], former_player_id=player["id"], current_franchise_id=franchise["id"])
    assert client.post("/api/v1/general-managers", json=gm).status_code == 409
    assert client.patch(f"/api/v1/players/{player['id']}", json={"career_status": "retired"}).status_code == 200
    assert client.get(f"/api/v1/franchises/{franchise['id']}/roster").json() == []
    with client.app.state.session_factory() as session:
        memberships = session.scalars(select(RosterMembership)).all()
        assert len(memberships) == 1 and memberships[0].end_date is not None
    assert client.patch(f"/api/v1/players/{player['id']}", json={"career_status": "active"}).status_code == 409
    assert client.post("/api/v1/general-managers", json=gm).status_code == 201


def test_foreign_keys_and_direct_db_rating_constraints(client):
    with client.app.state.engine.connect() as connection:
        assert connection.scalar(text("PRAGMA foreign_keys")) == 1
        with pytest.raises(IntegrityError):
            connection.execute(text("INSERT INTO gm_private_profiles(gm_id, preferences) VALUES (9999, '{}')"))
        connection.rollback()
    player = client.post("/api/v1/players", json=player_payload()).json()
    with client.app.state.engine.connect() as connection:
        with pytest.raises(IntegrityError):
            connection.execute(text("UPDATE players SET overall_rating=100 WHERE id=:id"), {"id": player["id"]})
        connection.rollback()


def test_export_empty_and_populated_league(client, league, franchise):
    def workbook():
        response = client.get(f"/api/v1/leagues/{league['id']}/export")
        assert response.status_code == 200
        return load_workbook(BytesIO(response.content))
    empty = workbook()
    assert empty.sheetnames[:4] == ["League Metadata", "Franchise Directory", "Player Directory", "General Manager Directory"]
    assert empty["Season Standings"].max_row == 1
    assert empty["Career Leaders"].max_row == 1
    assert empty["Player Directory"].max_row == 1
    assert empty["Franchise Directory"].freeze_panes == "A2"
    client.post("/api/v1/players", json=player_payload("=1+1", franchise_id=franchise["id"], assigned_position="C"))
    gm = client.post("/api/v1/general-managers", json=gm_payload(current_franchise_id=franchise["id"])).json()
    with client.app.state.session_factory() as session:
        session.get(GeneralManagerPrivateProfile, gm["id"]).preferences = {"private": "PRIVATE_MARKER"}
        session.commit()
    populated = workbook()
    assert populated["Player Directory"]["B2"].value == "'=1+1"
    assert populated["General Manager Directory"].max_row == 2
    assert "PRIVATE_MARKER" not in str([list(sheet.values) for sheet in populated])


def test_validation_reports_incomplete_setup(client, league, franchise):
    report = client.get(f"/api/v1/leagues/{league['id']}/validation").json()
    assert report["ready"] is False
    assert {issue["code"] for issue in report["issues"]} >= {"franchise_count", "missing_gm", "starting_lineup", "rules_review"}


def test_rng_repeatability_and_unconfigured_ai():
    first, second = SeededRandom(42), SeededRandom(42)
    assert first.generator.random() == second.generator.random()
    snapshot = first.snapshot()
    expected = first.generator.random()
    first.restore(snapshot)
    assert first.generator.random() == expected
    assert UnconfiguredAIService().configured is False
