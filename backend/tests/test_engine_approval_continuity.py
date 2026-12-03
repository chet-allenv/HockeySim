"""An engine release must not revoke an existing commissioner's approval."""
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.models import LeagueRulesVersion, LeagueSeason, SeasonGame
from app.schemas.seasons import RunPhase
from app.schemas.transactions import ProspectApproval, ProspectCreate
from app.services.league import DomainError, LeagueService
from app.services.offseason import OffseasonService
from app.services.seasons import RulesService, SeasonService
from app.simulation.game import ENGINE_VERSION
from app.simulation.policy import RulesProposal
from conftest import player_payload
from test_full_cycle import build_league


def restore_legacy_approval(client, league_id):
    # Emulate an existing v3-approved receipt in this disposable fixture only.
    # Its proposal/fingerprint/approval remain unchanged by the upgrade code.
    with client.app.state.session_factory() as session:
        record = session.scalar(select(LeagueRulesVersion).where(LeagueRulesVersion.league_id == league_id))
        record.calibration_report = record.calibration_report | {"engine_version": "event-engine-3"}
        session.commit()
        return record.id


def test_supported_legacy_approval_survives_frozen_offseason_and_next_season(client):
    league, teams = build_league(client)
    rules_id = restore_legacy_approval(client, league["id"])
    factory = client.app.state.session_factory
    seasons = SeasonService(factory)
    with factory() as session:
        assert LeagueService(session).validation(league["id"]).ready
    request = RunPhase(expected_season=1, request_key=uuid4(), seed=88)
    assert seasons.run(league["id"], "regular", request).status == "complete"
    assert seasons.run(league["id"], "playoffs", request.model_copy(update={"request_key": uuid4()})).status == "complete"
    with factory() as session:
        assert seasons.season(session, league["id"], 1).engine_version == "event-engine-3"
        offseason = OffseasonService(session)
        offseason.begin(league["id"], request.model_copy(update={"request_key": uuid4()}))
        offseason.prepare_development(league["id"])
        with pytest.raises(DomainError, match="frozen"):
            RulesService(session).submit(league["id"], RulesProposal().payload())
        for team in teams:
            prospect = offseason.create_prospect(league["id"], ProspectCreate(eligible_franchise_id=team["id"], profile=player_payload(f"Legacy continuity rookie {team['id']}")))
            offseason.approve_prospect(league["id"], prospect.id, ProspectApproval(eligibility_confirmed=True, ratings_confirmed=True, notes="Synthetic legacy upgrade continuity fixture."))
        offseason.automate_reviewed_draft(league["id"])
        offseason.automate_lineups_and_free_agency(league["id"])
        assert offseason.advance(league["id"], request.model_copy(update={"request_key": uuid4()})).result["next_season"] == 2
        assert LeagueService(session).validation(league["id"]).ready
        original = session.get(LeagueRulesVersion, rules_id)
        assert original.status == "approved"
        assert original.calibration_report["engine_version"] == "event-engine-3"
    next_request = RunPhase(expected_season=2, request_key=uuid4(), seed=89)
    seasons.start(league["id"], "regular", next_request)
    with factory() as session:
        next_season = seasons.season(session, league["id"], 2)
        assert next_season.engine_version == "event-engine-3"
        assert next_season.rules_id == rules_id


def test_explicit_reviewed_replacement_opts_into_current_engine(client):
    league, _ = build_league(client)
    legacy_id = restore_legacy_approval(client, league["id"])
    prefix = f"/api/v1/leagues/{league['id']}/rules"
    proposed = client.post(prefix, json={"proposal": RulesProposal().payload()}).json()
    calibrated = client.post(f"{prefix}/{proposed['id']}/calibrate").json()
    assert calibrated["calibration_report"]["engine_version"] == ENGINE_VERSION
    with client.app.state.session_factory() as session:
        approved = session.scalar(select(LeagueRulesVersion).where(LeagueRulesVersion.status == "approved").order_by(LeagueRulesVersion.version.desc()))
        assert approved.id == legacy_id  # calibration alone cannot change authority
    response = client.post(f"{prefix}/{proposed['id']}/approve", json={"fingerprint": calibrated["fingerprint"], "franchises_reviewed": True, "characters_reviewed": True, "ratings_reviewed": True, "test_season_reviewed": True})
    assert response.status_code == 200, response.text
    seasons = SeasonService(client.app.state.session_factory)
    seasons.start(league["id"], "regular", RunPhase(expected_season=1, request_key=uuid4(), seed=22))
    with client.app.state.session_factory() as session:
        season = seasons.season(session, league["id"], 1)
        assert season.engine_version == ENGINE_VERSION and season.rules_id == proposed["id"]
        assert session.get(LeagueRulesVersion, legacy_id).calibration_report["engine_version"] == "event-engine-3"


def test_unsupported_or_failed_engine_calibration_is_not_authorized(client):
    league, _ = build_league(client)
    with client.app.state.session_factory() as session:
        record = session.scalar(select(LeagueRulesVersion))
        record.calibration_report = record.calibration_report | {"engine_version": "unknown-engine"}
        session.commit()
        assert "rules_review" in {issue.code for issue in LeagueService(session).validation(league["id"]).issues}
        session.rollback()
        record = session.get(LeagueRulesVersion, record.id)
        record.calibration_report = record.calibration_report | {"engine_version": ENGINE_VERSION, "valid": False}
        session.commit()
        assert "rules_review" in {issue.code for issue in LeagueService(session).validation(league["id"]).issues}
