"""Stale commissioner workflows cannot operate on a later season."""
from uuid import NAMESPACE_URL, uuid4, uuid5

import pytest
from sqlalchemy import func, select

from app.models import CommissionerActivity, League, LeagueOperation, LeagueSeason, SimulationCheckpoint, WorkflowJob
from app.services.offseason import OffseasonService
from app.services.workflows import STAGES, public_job
from test_workflows import receipt, workflow


def later_offseason(service, league_id, job_id, stage, status="blocked"):
    with service.factory() as session:
        league = session.get(League, league_id)
        league.current_season, league.current_phase = 2, "offseason"
        job = session.get(WorkflowJob, job_id)
        job.stage_index, job.status = STAGES.index(stage), status
        job.result = {"preserved_work": "old-season receipt"}
        session.add(LeagueOperation(league_id=league_id, season=2, action="offseason", request_key=str(uuid4()), result={"stage": "development_review"}))
        session.commit()


def test_stale_resume_is_terminal_idempotent_and_never_calls_later_draft(workflow, monkeypatch):
    service, league_id, request = workflow
    job = service.create(league_id, request)
    later_offseason(service, league_id, job.id, "draft")
    calls = []
    monkeypatch.setattr(OffseasonService, "automate_reviewed_draft", lambda *args: calls.append(args))
    first = service.resume(league_id, job.id)
    assert first.status == "cancelled" and first.result["superseded"] is True
    assert first.result["preserved_work"] == "old-season receipt"
    assert public_job(first).can_resume is False
    assert service.resume(league_id, job.id).result == first.result
    service.run(job.id)
    assert calls == []
    with service.factory() as session:
        assert session.get(League, league_id).current_season == 2
        assert session.scalar(select(func.count()).select_from(CommissionerActivity).where(CommissionerActivity.event_type == "workflow_superseded")) == 1
        current = session.scalar(select(LeagueOperation).where(LeagueOperation.season == 2))
        assert current.result == {"stage": "development_review"}


@pytest.mark.parametrize("stage,method", [("draft", "automate_reviewed_draft"), ("trades", "run_autonomous_market"), ("lineups_and_free_agency", "automate_lineups_and_free_agency")])
def test_stage_guard_stops_stale_queued_work_even_without_resume(workflow, monkeypatch, stage, method):
    from app.services.trades import TradeService
    service, league_id, request = workflow
    job = service.create(league_id, request)
    later_offseason(service, league_id, job.id, stage, status="queued")
    calls = []
    owner = TradeService if stage == "trades" else OffseasonService
    monkeypatch.setattr(owner, method, lambda *args, **kwargs: calls.append(args))
    service.run(job.id)
    blocked = receipt(service, job.id)
    assert blocked.status == "blocked" and "earlier season" in blocked.error
    assert blocked.stage_index == STAGES.index(stage) and calls == []
    assert service.resume(league_id, job.id).result["superseded"] is True


def test_advance_commit_gap_replays_receipt_and_creates_checkpoint_without_advancing_twice(workflow):
    service, league_id, request = workflow
    job = service.create(league_id, request)
    advance_key = uuid5(NAMESPACE_URL, f"hockeysim-job-{job.id}-{job.request_key}-advance")
    with service.factory() as session:
        league = session.get(League, league_id)
        league.current_season, league.current_phase = 2, "offseason"
        session.scalar(select(LeagueSeason).where(LeagueSeason.league_id == league_id, LeagueSeason.season == 1)).status = "offseason_complete"
        stored = session.get(WorkflowJob, job.id)
        stored.stage_index, stored.status = STAGES.index("advance"), "blocked"
        session.add(LeagueOperation(league_id=league_id, season=1, action="advance", status="complete", request_key=str(advance_key), result={"next_season": 2}))
        session.commit()
    resumed = service.resume(league_id, job.id)
    assert resumed.status == "queued" and not resumed.result.get("superseded")
    service.run(job.id)
    completed = receipt(service, job.id)
    assert completed.status == "complete" and completed.result["advanced_to_season"] == 2
    assert service.resume(league_id, job.id).status == "complete"
    with service.factory() as session:
        assert session.get(League, league_id).current_season == 2
        assert session.scalar(select(func.count()).select_from(LeagueOperation).where(LeagueOperation.action == "advance")) == 1
        checkpoint = session.scalar(select(SimulationCheckpoint).where(SimulationCheckpoint.phase == "end_offseason"))
        assert checkpoint.validation_status == "verified" and checkpoint.season == 1
