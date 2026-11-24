from alembic import command
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.db.session import make_engine
from app.models import CommissionerActivity, Franchise, GeneralManager, GeneralManagerPrivateProfile, GeneralManagerTenure, League
from app.services.league import identity
from conftest import gm_payload, migration_config, player_payload


def create_gm(client, name, **kwargs):
    response = client.post("/api/v1/general-managers", json=gm_payload(character_name=name, **kwargs))
    assert response.status_code == 201, response.text
    return response.json()


def history(client, franchise):
    return client.get(f"/api/v1/franchises/{franchise['id']}/gm-history").json()


def appoint(client, franchise, gm_id, expected=None):
    return client.put(f"/api/v1/franchises/{franchise['id']}/general-manager", json={"gm_id": gm_id, "expected_tenure_id": expected})


def activities(client, league):
    return client.get(f"/api/v1/leagues/{league['id']}/activity?limit=100").json()


def test_creation_replacement_dismissal_and_reappointment_preserve_tenures(client, league, franchise):
    first = create_gm(client, "First", current_franchise_id=franchise["id"])
    second = create_gm(client, "Second")
    initial = history(client, franchise)[0]
    assert initial["gm_id"] == first["id"]
    assert initial["record_source"] == "commissioner"
    replacement = appoint(client, franchise, second["id"], initial["id"])
    assert replacement.status_code == 200, replacement.text
    second_tenure = replacement.json()["tenure"]
    records = history(client, franchise)
    assert len(records) == 2
    assert records[1]["ended_at"] and records[1]["end_reason"] == "replaced"
    assert client.get(f"/api/v1/general-managers/{first['id']}").json()["job_status"] == "unassigned"
    assert client.get(f"/api/v1/franchises/{franchise['id']}").json()["general_manager_id"] == second["id"]
    assert appoint(client, franchise, None, second_tenure["id"]).status_code == 200
    assert history(client, franchise)[0]["end_reason"] == "dismissed"
    assert appoint(client, franchise, first["id"]).status_code == 200
    assert len(history(client, franchise)) == 3
    assert len(client.get(f"/api/v1/general-managers/{first['id']}/tenures").json()) == 2
    events = activities(client, league)
    assert sum(e["event_type"] == "gm_appointed" for e in events) == 3
    assert sum(e["event_type"] == "gm_dismissed" for e in events) == 2


def test_stale_and_noop_appointments_do_not_log_or_change_history(client, league, franchise):
    gm = create_gm(client, "Candidate")
    current = appoint(client, franchise, gm["id"]).json()["tenure"]
    before = activities(client, league)
    same = appoint(client, franchise, gm["id"], current["id"])
    assert same.status_code == 200 and same.json()["changed"] is False
    assert appoint(client, franchise, None).status_code == 409
    assert history(client, franchise) == [current]
    assert activities(client, league) == before
    assert client.put(f"/api/v1/franchises/{franchise['id']}/general-manager", json={"gm_id": None}).status_code == 422


def test_ineligible_replacement_leaves_current_gm_and_log_unchanged(client, league, franchise):
    gm = create_gm(client, "Current", current_franchise_id=franchise["id"])
    outsider = create_gm(client, "Outsider", character_universe="Different Universe")
    tenure = history(client, franchise)[0]
    before = activities(client, league)
    assert appoint(client, franchise, outsider["id"], tenure["id"]).status_code == 422
    assert history(client, franchise) == [tenure]
    assert activities(client, league) == before
    assert client.get(f"/api/v1/general-managers/{gm['id']}").json()["job_status"] == "active"


def test_failed_tenure_insert_rolls_back_dismissal_projection_and_activity(client, league, franchise):
    first = create_gm(client, "Original", current_franchise_id=franchise["id"])
    second = create_gm(client, "Blocked Candidate")
    original = history(client, franchise)
    before = activities(client, league)
    with client.app.state.engine.begin() as connection:
        # Simulate a database constraint failure after the old tenure and its
        # dismissal event have already flushed in the same transaction.
        connection.exec_driver_sql(
            "CREATE TRIGGER reject_candidate BEFORE INSERT ON gm_tenures "
            f"WHEN NEW.gm_id = {int(second['id'])} "
            "BEGIN SELECT RAISE(ABORT, 'test constraint'); END"
        )
    assert appoint(client, franchise, second["id"], original[0]["id"]).status_code == 409
    assert history(client, franchise) == original
    assert activities(client, league) == before
    assert client.get(f"/api/v1/general-managers/{first['id']}").json()["job_status"] == "active"
    assert client.get(f"/api/v1/general-managers/{second['id']}").json()["job_status"] == "unassigned"


def test_active_player_and_employed_gm_cannot_be_appointed(client, league, franchise):
    candidate = create_gm(client, "Dual Career")
    assert client.post("/api/v1/players", json=player_payload("Dual Career")).status_code == 201
    assert appoint(client, franchise, candidate["id"]).status_code == 409
    other = client.post("/api/v1/franchises", json={"league_id": league["id"], "name": "Other", "abbreviation": "OTH", "conference": franchise["conference"], "character_universe": franchise["character_universe"]}).json()
    employed = create_gm(client, "Employed", current_franchise_id=other["id"])
    assert appoint(client, franchise, employed["id"]).status_code == 409
    assert history(client, franchise) == []
    assert len(history(client, other)) == 1


def test_inactive_franchises_cannot_appoint_and_operational_franchises_cannot_leave_a_vacancy(client, league, franchise):
    candidate = create_gm(client, "Waiting")
    with client.app.state.engine.begin() as connection:
        connection.execute(text("UPDATE franchises SET active=0 WHERE id=:id"), {"id": franchise["id"]})
    assert appoint(client, franchise, candidate["id"]).status_code == 409
    with client.app.state.engine.begin() as connection:
        connection.execute(text("UPDATE franchises SET active=1 WHERE id=:id"), {"id": franchise["id"]})
        connection.execute(text("UPDATE leagues SET current_phase='regular_season' WHERE id=:id"), {"id": league["id"]})
    appointment = appoint(client, franchise, candidate["id"])
    assert appointment.status_code == 200
    assert appoint(client, franchise, None, appointment.json()["tenure"]["id"]).status_code == 409


def test_audit_covers_roster_lineup_retirement_and_avoids_noops(client, league, franchise):
    player = client.post("/api/v1/players", json=player_payload("Audited", franchise_id=franchise["id"], assigned_position="C")).json()
    roster = client.get(f"/api/v1/franchises/{franchise['id']}/roster").json()
    lineup = {"assignments": [{"player_id": player["id"], "membership_id": roster[0]["id"], "assigned_position": "B1"}]}
    assert client.put(f"/api/v1/franchises/{franchise['id']}/lineup", json=lineup).status_code == 200
    changed = client.get(f"/api/v1/franchises/{franchise['id']}/roster").json()[0]
    before = activities(client, league)
    assert client.put(f"/api/v1/players/{player['id']}/roster", json={"expected_membership_id": changed["id"], "franchise_id": franchise["id"], "assigned_position": "B1"}).json()["changed"] is False
    assert activities(client, league) == before
    assert client.patch(f"/api/v1/players/{player['id']}", json={"career_status": "retired"}).status_code == 200
    after = activities(client, league)
    assert client.get(f"/api/v1/franchises/{franchise['id']}/activity").json()[0]["event_type"] == "player_retired"
    assert {e["event_type"] for e in after} >= {"league_created", "franchise_created", "roster_assigned", "lineup_changed", "player_retired"}
    assert client.patch(f"/api/v1/players/{player['id']}", json={"career_status": "retired"}).status_code == 200
    assert activities(client, league) == after


def test_activity_is_scoped_paginated_private_and_append_only(client, league, franchise):
    gm = create_gm(client, "Private GM", current_franchise_id=franchise["id"])
    with client.app.state.session_factory() as session:
        session.get(GeneralManagerPrivateProfile, gm["id"]).preferences = {"bias": "PRIVATE_MARKER"}
        session.commit()
    second_league = client.post("/api/v1/leagues", json={"name": "Separate League"}).json()
    events = activities(client, league)
    assert all(e["league_id"] == league["id"] for e in events)
    assert all(e["league_id"] != second_league["id"] for e in events)
    assert [e["id"] for e in events] == sorted([e["id"] for e in events], reverse=True)
    assert len(client.get(f"/api/v1/leagues/{league['id']}/activity?limit=1").json()) == 1
    for path in ("/api/v1/activity", f"/api/v1/general-managers/{gm['id']}/tenures", f"/api/v1/franchises/{franchise['id']}/gm-history"):
        response = client.get(path)
        assert response.status_code == 200
        assert "PRIVATE_MARKER" not in response.text and "preferences" not in response.text
    with client.app.state.engine.connect() as connection:
        for statement in ("UPDATE commissioner_activity SET summary='changed'", "DELETE FROM commissioner_activity"):
            with pytest.raises(IntegrityError):
                connection.execute(text(statement))
            connection.rollback()


def test_upgrade_snapshots_existing_appointments_without_inventing_activity(tmp_path):
    url = f"sqlite:///{(tmp_path / 'existing.sqlite3').as_posix()}"
    config = migration_config(url)
    command.upgrade(config, "0001_foundation")
    engine = make_engine(url)
    with engine.begin() as connection:
        connection.execute(League.__table__.insert().values(id=1, name="Existing", current_season=3))
        connection.execute(Franchise.__table__.insert().values(id=1, league_id=1, name="Existing Team", abbreviation="EXT", conference="East", character_universe="Tests"))
        connection.execute(GeneralManager.__table__.insert().values(id=1, identity_key=identity("Existing GM", "Tests"), character_name="Existing GM", character_universe="Tests", current_franchise_id=1, job_status="active"))
    engine.dispose()
    command.upgrade(config, "head")
    engine = make_engine(url)
    with engine.connect() as connection:
        row = connection.execute(select(GeneralManagerTenure.__table__)).mappings().one()
        assert row["gm_id"] == 1 and row["started_season"] == 3
        assert row["record_source"] == "migration_snapshot"
        assert row["ended_at"] is None
        assert connection.execute(select(CommissionerActivity.id)).all() == []
    engine.dispose()
