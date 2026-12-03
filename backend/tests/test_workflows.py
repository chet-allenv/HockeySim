"""Independent workflow QA: isolated databases, no provider or live league."""
from uuid import uuid4

from alembic import command
import pytest
from sqlalchemy import func, inspect, select

from app.models import League, LeagueOperation, LeagueRulesVersion, LeagueSeason, WorkflowJob
from app.schemas.jobs import OffseasonJobRequest
from app.services.league import DomainError
from app.services.workflows import STAGES, WorkflowService, public_job
from app.simulation.game import ENGINE_VERSION
from app.simulation.policy import RulesProposal
from conftest import migration_config


@pytest.fixture
def workflow(client, league):
    factory = client.app.state.session_factory
    with factory() as session:
        policy = RulesProposal()
        rules = LeagueRulesVersion(league_id=league["id"], version=1, proposal=policy.payload(), fingerprint=policy.fingerprint(), status="approved")
        session.add(rules)
        session.flush()
        session.add(LeagueSeason(league_id=league["id"], season=1, rules_id=rules.id, random_seed=71, engine_version=ENGINE_VERSION, status="playoffs_complete"))
        session.get(League, league["id"]).current_phase = "playoffs"
        session.commit()
    service = WorkflowService(factory, client.app.state.settings)
    request = OffseasonJobRequest(expected_season=1, request_key=uuid4())
    return service, league["id"], request


def receipt(service, job_id):
    with service.factory() as session:
        return session.get(WorkflowJob, job_id)


def test_job_deduplication_and_request_key_configuration(workflow):
    service, league_id, request = workflow
    first = service.create(league_id, request)
    assert service.create(league_id, request).id == first.id
    assert service.create(league_id, request.model_copy(update={"request_key": uuid4()})).id == first.id
    with pytest.raises(DomainError, match="different workflow or configuration"):
        service.create(league_id, request.model_copy(update={"generation_mode": "ai"}))


def test_failed_stage_retains_progress_and_resume_skips_completed(workflow, monkeypatch):
    service, league_id, request = workflow
    job = service.create(league_id, request)
    calls = []
    def stage(current, name):
        calls.append(name)
        if name == "draft_generation" and calls.count(name) == 1:
            raise RuntimeError("private provider secret should never persist")
        return {name: True}
    monkeypatch.setattr(service, "execute_stage", stage)
    service.run(job.id)
    blocked = receipt(service, job.id)
    assert blocked.status == "blocked"
    assert blocked.stage_index == STAGES.index("draft_generation")
    assert "private provider secret" not in blocked.error
    assert public_job(blocked).can_resume
    service.resume(league_id, job.id)
    service.run(job.id)
    complete = receipt(service, job.id)
    assert complete.status == "complete" and complete.stage_index == len(STAGES)
    assert calls.count("development") == 1
    assert calls.count("draft_generation") == 2
    assert complete.result["complete"] is True
    assert service.resume(league_id, job.id).status == "complete"


def test_restart_recovers_only_incomplete_receipts(workflow, monkeypatch):
    service, league_id, request = workflow
    job = service.create(league_id, request)
    with service.factory() as session:
        row = session.get(WorkflowJob, job.id)
        row.status, row.stage_index = "running", 3
        session.commit()
    service.recover_interrupted()
    row = receipt(service, job.id)
    assert row.status == "blocked" and row.stage_index == 3
    assert "Backend stopped" in row.error
    # Recovery itself never executes stages or invokes a provider.
    assert row.result == {}
    calls = []
    monkeypatch.setattr(service, "execute_stage", lambda current, name: calls.append(name))
    service.resume(league_id, job.id)
    service.run(job.id)
    assert calls == STAGES[3:]


def test_cancel_running_stops_at_next_safe_boundary(workflow, monkeypatch):
    service, league_id, request = workflow
    job = service.create(league_id, request)
    calls = []
    def stage(current, name):
        calls.append(name)
        service.cancel(league_id, job.id)
    monkeypatch.setattr(service, "execute_stage", stage)
    service.run(job.id)
    row = receipt(service, job.id)
    assert row.status == "cancelled"
    assert row.stage_index == 1 and calls == STAGES[:1]
    assert public_job(row).can_resume


def test_queued_cancellation_prevents_execution(workflow, monkeypatch):
    service, league_id, request = workflow
    job = service.create(league_id, request)
    service.cancel(league_id, job.id)
    monkeypatch.setattr(service, "execute_stage", lambda *_: pytest.fail("Cancelled queued job ran"))
    service.run(job.id)
    assert receipt(service, job.id).status == "cancelled"


def test_final_advancement_cannot_cancel_halfway(workflow):
    service, league_id, request = workflow
    job = service.create(league_id, request)
    with service.factory() as session:
        row = session.get(WorkflowJob, job.id)
        row.status, row.stage_index = "running", STAGES.index("advance")
        session.commit()
    assert not public_job(receipt(service, job.id)).can_cancel
    with pytest.raises(DomainError, match="finish together"):
        service.cancel(league_id, job.id)


def test_migration_roundtrip_preserves_existing_league(client, league):
    # Only this fixture's disposable SQLite database is migrated backwards.
    engine = client.app.state.engine
    config = migration_config(str(engine.url))
    assert "workflow_jobs" in inspect(engine).get_table_names()
    command.downgrade(config, "0008_franchise_conferences_and_deletion")
    assert "workflow_jobs" not in inspect(engine).get_table_names()
    command.upgrade(config, "head")
    assert "workflow_jobs" in inspect(engine).get_table_names()
    with client.app.state.session_factory() as session:
        assert session.get(League, league["id"]).name == league["name"]


def test_http_manual_mutations_wait_for_job_safe_boundary(client, workflow):
    service, league_id, request = workflow
    job = service.create(league_id, request)
    # Avoid scheduling a background task: this durable queued receipt alone
    # must reserve writes while allowing normal polling/read endpoints.
    assert client.get(f"/api/v1/leagues/{league_id}").status_code == 200
    blocked = client.post("/api/v1/leagues", json={"name": "Concurrent change"})
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "workflow_active"
    assert client.get(f"/api/v1/leagues/{league_id}/jobs/{job.id}").status_code == 200
    cancelled = client.post(f"/api/v1/leagues/{league_id}/jobs/{job.id}/cancel")
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
    assert client.post("/api/v1/leagues", json={"name": "After safe cancellation"}).status_code == 201


def test_interrupted_final_checkpoint_keeps_http_mutations_blocked(client, workflow):
    service, league_id, request = workflow
    job = service.create(league_id, request)
    with service.factory() as session:
        current = session.get(WorkflowJob, job.id)
        current.status, current.stage_index = "blocked", STAGES.index("checkpoint_after")
        session.commit()
    assert client.post("/api/v1/leagues", json={"name": "Too early"}).status_code == 409
    assert client.get(f"/api/v1/leagues/{league_id}/jobs/{job.id}").json()["can_resume"] is True


@pytest.mark.parametrize("kind", ("regular", "playoffs"))
def test_phase_job_receipts_deduplicate_and_complete_one_stage(workflow, monkeypatch, kind):
    from app.schemas.jobs import PhaseJobRequest
    service, league_id, _ = workflow
    with service.factory() as session:
        league = session.get(League, league_id)
        league.current_phase = "setup" if kind == "regular" else "regular_season"
        session.scalar(select(LeagueSeason).where(LeagueSeason.league_id == league_id)).status = "regular_complete"
        session.commit()
    request = PhaseJobRequest(expected_season=1, request_key=uuid4(), seed=71)
    job = service.create_phase(league_id, kind, request)
    assert service.create_phase(league_id, kind, request).id == job.id
    with pytest.raises(DomainError):
        service.create_phase(league_id, kind, request.model_copy(update={"seed": 72}))
    calls = []
    monkeypatch.setattr(service, "execute_stage", lambda current, stage: calls.append(stage) or {"games_completed": 640})
    service.run(job.id)
    final = public_job(receipt(service, job.id))
    assert final.status == "complete" and final.progress == 100
    assert final.total_stages == 1 and calls == [f"simulate_{kind}"]


def test_next_regular_workflow_accepts_completed_offseason_phase(workflow):
    from app.schemas.jobs import PhaseJobRequest
    service, league_id, _ = workflow
    with service.factory() as session:
        league = session.get(League, league_id)
        league.current_season, league.current_phase = 2, "offseason"
        session.scalar(select(LeagueSeason).where(LeagueSeason.league_id == league_id)).status = "offseason_complete"
        session.commit()
    job = service.create_phase(league_id, "regular", PhaseJobRequest(expected_season=2, request_key=uuid4(), seed=71))
    assert job.kind == "regular" and job.season == 2


def test_engine_cancellation_preserves_committed_games_and_resume(client):
    from app.models import SeasonGame
    from app.schemas.seasons import RunPhase
    from app.services.seasons import SeasonService
    from test_full_cycle import build_league
    league, _ = build_league(client)
    service = SeasonService(client.app.state.session_factory)
    operation = service.start(league["id"], "regular", RunPhase(expected_season=1, request_key=uuid4(), seed=31))
    checks = 0
    def stop_after_two():
        nonlocal checks
        checks += 1
        return checks > 2
    stopped = service.execute(league["id"], "regular", operation, should_cancel=stop_after_two)
    assert stopped.status == "blocked"
    assert "completed-game boundary" in stopped.result["message"]
    with client.app.state.session_factory() as session:
        before = {row.id: row.payload for row in session.scalars(select(SeasonGame).where(SeasonGame.played_at.is_not(None)))}
    assert len(before) == 2
    checks = 1
    service.execute(league["id"], "regular", operation, should_cancel=stop_after_two)
    with client.app.state.session_factory() as session:
        after = {row.id: row.payload for row in session.scalars(select(SeasonGame).where(SeasonGame.played_at.is_not(None)))}
    assert len(after) == 3
    assert all(after[game_id] == payload for game_id, payload in before.items())


def test_phase_cancellation_after_final_stage_does_not_create_unresumable_cursor(workflow, monkeypatch):
    from app.schemas.jobs import PhaseJobRequest
    service, league_id, _ = workflow
    with service.factory() as session:
        session.get(League, league_id).current_phase = "setup"
        session.commit()
    job = service.create_phase(league_id, "regular", PhaseJobRequest(expected_season=1, request_key=uuid4()))
    def finished_before_cancel(current, stage):
        service.cancel(league_id, job.id)
        return {"games_completed": 640}
    monkeypatch.setattr(service, "execute_stage", finished_before_cancel)
    service.run(job.id)
    final = receipt(service, job.id)
    assert final.status == "complete"
    assert service.resume(league_id, job.id).status == "complete"


def test_restart_after_last_stage_commit_only_finalizes_receipt(workflow, monkeypatch):
    service, league_id, request = workflow
    job = service.create(league_id, request)
    with service.factory() as session:
        row = session.get(WorkflowJob, job.id)
        row.stage_index, row.status = len(STAGES), "running"
        session.commit()
    service.recover_interrupted()
    service.resume(league_id, job.id)
    monkeypatch.setattr(service, "execute_stage", lambda *_: pytest.fail("Finalized stage repeated"))
    service.run(job.id)
    assert receipt(service, job.id).status == "complete"


def test_pending_final_checkpoint_excludes_new_phase_but_allows_own_resume(workflow):
    from app.schemas.jobs import PhaseJobRequest
    service, league_id, request = workflow
    job = service.create(league_id, request)
    with service.factory() as session:
        row = session.get(WorkflowJob, job.id)
        row.stage_index, row.status = STAGES.index("checkpoint_after"), "blocked"
        league = session.get(League, league_id)
        league.current_season, league.current_phase = 2, "offseason"
        session.commit()
    with pytest.raises(DomainError, match="Workflow job"):
        service.create_phase(league_id, "regular", PhaseJobRequest(expected_season=2, request_key=uuid4()))
    assert service.resume(league_id, job.id).status == "queued"


def test_phase_workflow_cancellation_reports_actual_game_progress_and_resumes(client, monkeypatch):
    from app.schemas.jobs import PhaseJobRequest
    from app.services.seasons import SeasonService
    from test_full_cycle import build_league
    league, _ = build_league(client)
    service = WorkflowService(client.app.state.session_factory, client.app.state.settings)
    job = service.create_phase(league["id"], "regular", PhaseJobRequest(expected_season=1, request_key=uuid4(), seed=67))
    original = SeasonService.execute
    checks = 0
    def limited_execute(engine_service, league_id, action, operation_id, should_cancel=None):
        def cancellation():
            nonlocal checks
            checks += 1
            if checks == 3:
                # Callback runs between game write transactions, so a separate
                # commissioner cancellation transaction can safely commit.
                service.cancel(league_id, job.id)
            return should_cancel()
        return original(engine_service, league_id, action, operation_id, should_cancel=cancellation)
    monkeypatch.setattr(SeasonService, "execute", limited_execute)
    service.run(job.id)
    cancelled = receipt(service, job.id)
    assert cancelled.status == "cancelled" and cancelled.stage_index == 0
    polled = client.get(f"/api/v1/leagues/{league['id']}/jobs/{job.id}").json()
    assert polled["result"]["games_completed"] == 2
    assert polled["result"]["total_games"] == 640
    assert polled["progress"] > 0 and polled["can_resume"]
    checks = 1
    service.resume(league["id"], job.id)
    service.run(job.id)
    polled = client.get(f"/api/v1/leagues/{league['id']}/jobs/{job.id}").json()
    assert polled["status"] == "cancelled"
    assert polled["result"]["games_completed"] == 3


def test_concurrent_duplicate_creation_has_one_receipt_and_public_event(workflow):
    from concurrent.futures import ThreadPoolExecutor
    from app.models import CommissionerActivity
    service, league_id, request = workflow
    def create(_):
        return service.create(league_id, request.model_copy(update={"request_key": uuid4()})).id
    with ThreadPoolExecutor(max_workers=4) as executor:
        ids = list(executor.map(create, range(8)))
    assert len(set(ids)) == 1
    with service.factory() as session:
        assert session.scalar(select(func.count()).select_from(WorkflowJob)) == 1
        assert session.scalar(select(func.count()).select_from(CommissionerActivity).where(CommissionerActivity.event_type == "workflow_queued")) == 1
