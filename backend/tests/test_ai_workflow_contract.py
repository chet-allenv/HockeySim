"""Independent opt-in and public GM route contracts."""
import json
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.models import CommissionerActivity
from app.models import WorkflowJob
from app.schemas.jobs import OffseasonJobRequest, PhaseJobRequest
from app.schemas.seasons import RunPhase
from app.services.ai_management import AIManagementService
from app.services.gm_careers import GMCareerService
from app.services.league import DomainError
from app.services.offseason import OffseasonService
from test_gm_careers import employment_league
from test_workflows import workflow


@pytest.mark.parametrize("request_type", [OffseasonJobRequest, PhaseJobRequest])
def test_durable_requests_preserve_existing_large_seed_contract(client, request_type):
    for seed in (2**31 + 1, 2**63 - 1):
        original = RunPhase(expected_season=1, request_key=uuid4(), seed=seed)
        assert request_type.model_validate(original.model_dump()).seed == original.seed
    response = client.post("/api/v1/leagues/99999/jobs/regular", json={"expected_season": 1, "request_key": str(uuid4()), "seed": 2**63})
    assert response.status_code == 422
    assert any(detail["field"].endswith("seed") for detail in response.json()["error"]["details"])


def test_job_configuration_is_explicit_and_excludes_other_persisted_payload(workflow, client):
    service, league_id, request = workflow
    job = service.create(league_id, request.model_copy(update={"seed": 2**40, "ai_strategy": True}))
    with service.factory() as session:
        stored = session.get(WorkflowJob, job.id)
        stored.payload = stored.payload | {"private_profile": {"minimum_trade_ratio": 3.14}, "notes": "SENSITIVE_JOB_NOTES"}
        session.commit()
    response = client.get(f"/api/v1/leagues/{league_id}/jobs/{job.id}")
    assert response.status_code == 200
    assert response.json()["configuration"] == {"seed": 2**40, "generation_mode": "reviewed", "ai_strategy": True}
    assert "SENSITIVE_JOB_NOTES" not in response.text
    assert "private_profile" not in response.text
    assert "minimum_trade_ratio" not in response.text


@pytest.mark.parametrize("enabled", [False, True])
def test_workflow_calls_ai_management_only_with_persisted_opt_in(workflow, monkeypatch, enabled):
    service, league_id, request = workflow
    assert request.ai_strategy is False
    job = service.create(league_id, request.model_copy(update={"ai_strategy": enabled}))
    monkeypatch.setattr(OffseasonService, "prepare_development", lambda self, league: [])
    monkeypatch.setattr(GMCareerService, "run", lambda self, league: {"replacements": 0})
    calls = []
    def management(self, league, key, should_cancel=None):
        assert should_cancel is not None and should_cancel() is False
        calls.append((league, key))
        return {"ai_strategies_applied": 1}
    monkeypatch.setattr(AIManagementService, "run", management)
    result = service.execute_stage(job, "development")
    assert len(calls) == int(enabled)
    assert ("ai_management" in result) is enabled
    if enabled:
        # Stage retry supplies the same durable AI operation key.
        service.execute_stage(job, "development")
        assert calls[0] == calls[1]


def test_opt_in_cannot_change_on_same_key_or_same_season_retry(workflow):
    service, league_id, request = workflow
    service.create(league_id, request)
    with pytest.raises(DomainError, match="different workflow or configuration"):
        service.create(league_id, request.model_copy(update={"ai_strategy": True}))
    with pytest.raises(DomainError, match="different configuration"):
        service.create(league_id, request.model_copy(update={"ai_strategy": True, "request_key": uuid4()}))


def test_gm_profile_activity_filters_exact_identity_and_hides_private_preferences(client, league):
    teams = employment_league(client, league, teams=2, candidates=0)
    with client.app.state.session_factory() as session:
        GMCareerService(session).run(league["id"])
    managers = client.get("/api/v1/general-managers").json()
    assert len(managers) == 2
    for gm in managers:
        detail = client.get(f"/api/v1/general-managers/{gm['id']}")
        activity = client.get(f"/api/v1/general-managers/{gm['id']}/activity?limit=100")
        assert detail.status_code == activity.status_code == 200
        assert detail.json() == gm
        assert "PRIVATE_CAREER_MARKER" not in detail.text + activity.text
        assert "preferences" not in detail.json()
        assert "private_profile" not in detail.json()
        with client.app.state.session_factory() as session:
            count = session.scalar(select(func.count()).select_from(CommissionerActivity).where(CommissionerActivity.gm_id == gm["id"]))
        assert len(activity.json()) == count
        assert all(row["gm_id"] == gm["id"] for row in activity.json())
    assert client.get("/api/v1/general-managers/99999/activity").status_code == 404
