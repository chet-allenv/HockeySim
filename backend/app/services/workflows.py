"""One local worker, persisted boundaries, explicit recovery and bounded AI.

Run one backend process per database. Browser refresh is harmless. Restarted
jobs become blocked and require explicit resume, never surprise provider calls.
Domain stages carry their own transactional idempotency markers, so a crash
between stage commit and job progress commit is safe to retry.
"""
from concurrent.futures import ThreadPoolExecutor
import logging
from threading import Lock
from uuid import NAMESPACE_URL, uuid4, uuid5

from sqlalchemy import and_, inspect, or_, select

from app.models import DraftSelection, League, LeagueOperation, LeagueSeason, WorkflowJob, utcnow
from app.schemas.ai import AIRequest
from app.schemas.jobs import GenerationJobRequest, JobConfiguration, JobOut, OffseasonJobRequest, PhaseJobRequest
from app.schemas.seasons import RunPhase
from app.services.activity import record_activity
from app.services.checkpoints import CheckpointService
from app.services.league import DomainError, LeagueService, write_transaction
from app.services.offseason import OffseasonService
from app.services.optional_ai import OptionalAIService
from app.services.seasons import SeasonService
from app.services.trades import TradeService

STAGES = ["checkpoint_before", "open_offseason", "development", "draft_generation", "draft", "trades", "lineups_and_free_agency", "advance", "checkpoint_after"]


def job_stages(job):
    if job.kind == "offseason":
        return STAGES
    return ["generate_founding_rosters"] if job.kind == "founding_rosters" else [f"simulate_{job.kind}"]


def public_job(job: WorkflowJob) -> JobOut:
    stages = job_stages(job)
    return JobOut(
        id=job.id, league_id=job.league_id, season=job.season, kind=job.kind,
        status=job.status, stage=stages[job.stage_index] if job.stage_index < len(stages) else "complete",
        stages=stages, completed_stages=job.stage_index, total_stages=len(stages),
        progress=round(100 * job.stage_index / len(stages), 1), result=job.result,
        error=job.error, cancel_requested=job.cancel_requested,
        can_resume=job.status in ("blocked", "cancelled") and not job.result.get("superseded", False),
        can_cancel=job.status in ("queued", "running") and (job.kind != "offseason" or job.stage_index < STAGES.index("advance")),
        created_at=job.created_at, updated_at=job.updated_at,
        configuration=JobConfiguration(seed=job.payload.get("seed"), generation_mode=job.payload.get("generation_mode"), ai_strategy=job.payload.get("ai_strategy", False)),
    )


def ensure_no_active_job(session, league_id: int, exclude_job_id: int | None = None):
    query = select(WorkflowJob.id).where(WorkflowJob.league_id == league_id, or_(WorkflowJob.status.in_(["queued", "running"]), and_(WorkflowJob.kind == "offseason", WorkflowJob.stage_index >= STAGES.index("advance"), WorkflowJob.status == "blocked")))
    if exclude_job_id is not None:
        query = query.where(WorkflowJob.id != exclude_job_id)
    active = session.scalar(query)
    if active:
        raise DomainError(f"Workflow job {active} is active. Wait or cancel it at a safe boundary before using manual controls.")


class WorkflowService:
    def __init__(self, factory, settings, provider=None):
        self.factory, self.settings, self.provider = factory, settings, provider

    def create(self, league_id: int, request: OffseasonJobRequest) -> WorkflowJob:
        with self.factory() as session, write_transaction(session):
            league = LeagueService(session).require(League, league_id)
            prior = session.scalar(select(WorkflowJob).where(WorkflowJob.request_key == str(request.request_key)))
            if prior:
                if (prior.league_id, prior.season, prior.kind, prior.payload["generation_mode"], prior.payload["seed"], prior.payload.get("ai_strategy", False)) != (league_id, request.expected_season, "offseason", request.generation_mode, request.seed, request.ai_strategy):
                    raise DomainError("Request key belongs to a different workflow or configuration")
                return prior
            prior = session.scalar(select(WorkflowJob).where(WorkflowJob.league_id == league_id, WorkflowJob.season == request.expected_season, WorkflowJob.kind == "offseason"))
            if prior:
                if (prior.payload["generation_mode"], prior.payload["seed"], prior.payload.get("ai_strategy", False)) != (request.generation_mode, request.seed, request.ai_strategy):
                    raise DomainError("This season already has a workflow with a different configuration. Resume its saved job; mode and seed are immutable.")
                return prior
            ensure_no_active_job(session, league_id)
            if league.current_season != request.expected_season:
                raise DomainError("League season changed. Refresh before starting a workflow.")
            season = SeasonService.season(session, league_id, league.current_season)
            if season.status not in ("playoffs_complete", "offseason_running"):
                raise DomainError("Complete the playoffs before running an offseason")
            job = WorkflowJob(league_id=league_id, season=request.expected_season, kind="offseason", request_key=str(request.request_key), payload=request.model_dump(mode="json"))
            session.add(job)
            record_activity(session, "workflow_queued", f"Season {job.season} offseason queued ({request.generation_mode} prospect mode).", league=league)
        return job

    def create_phase(self, league_id: int, kind: str, request: PhaseJobRequest) -> WorkflowJob:
        if kind not in ("regular", "playoffs"):
            raise DomainError("Unknown phase workflow", 422)
        with self.factory() as session, write_transaction(session):
            league = LeagueService(session).require(League, league_id)
            prior = session.scalar(select(WorkflowJob).where(WorkflowJob.request_key == str(request.request_key)))
            if prior:
                if (prior.league_id, prior.season, prior.kind, prior.payload["seed"]) != (league_id, request.expected_season, kind, request.seed):
                    raise DomainError("Request key belongs to a different workflow or configuration")
                return prior
            prior = session.scalar(select(WorkflowJob).where(WorkflowJob.league_id == league_id, WorkflowJob.season == request.expected_season, WorkflowJob.kind == kind))
            if prior:
                if prior.payload["seed"] != request.seed:
                    raise DomainError("Resume the existing phase with its original seed")
                return prior
            ensure_no_active_job(session, league_id)
            if league.current_season != request.expected_season:
                raise DomainError("League season changed. Refresh before starting a workflow.")
            if kind == "playoffs":
                season = SeasonService.season(session, league_id, league.current_season)
                if season.status not in ("regular_complete", "playoffs_running", "playoffs_complete"):
                    raise DomainError("Complete the regular season before starting playoffs")
            elif league.current_phase not in ("setup", "offseason", "regular_season"):
                raise DomainError("The league is not ready for a regular-season workflow")
            job = WorkflowJob(league_id=league_id, season=request.expected_season, kind=kind, request_key=str(request.request_key), payload=request.model_dump(mode="json"))
            session.add(job)
            record_activity(session, "workflow_queued", f"Season {job.season} {kind} simulation queued.", league=league)
        return job

    def create_generation(self, league_id: int, request: GenerationJobRequest) -> WorkflowJob:
        with self.factory() as session, write_transaction(session):
            league = LeagueService(session).require(League, league_id)
            prior = session.scalar(select(WorkflowJob).where(WorkflowJob.request_key == str(request.request_key)))
            if prior:
                if (prior.league_id, prior.season, prior.kind, prior.payload["notes"]) != (league_id, request.expected_season, "founding_rosters", request.notes):
                    raise DomainError("Request key belongs to a different workflow or configuration")
                return prior
            prior = session.scalar(select(WorkflowJob).where(WorkflowJob.league_id == league_id, WorkflowJob.season == request.expected_season, WorkflowJob.kind == "founding_rosters"))
            if prior:
                if prior.payload["notes"] != request.notes:
                    raise DomainError("This founding workflow already has saved instructions. Resume the existing job.")
                return prior
            ensure_no_active_job(session, league_id)
            if league.current_phase != "setup" or league.current_season != request.expected_season:
                raise DomainError("Founding generation requires the current setup season")
            job = WorkflowJob(league_id=league_id, season=request.expected_season, kind="founding_rosters", request_key=str(request.request_key), payload=request.model_dump(mode="json"))
            session.add(job)
            record_activity(session, "workflow_queued", "Founding franchise generation queued for explicit provider requests and commissioner review.", league=league)
        return job

    def recover_interrupted(self):
        # Migration may not have run yet on a newly installed application.
        with self.factory() as session:
            if not inspect(session.get_bind()).has_table("workflow_jobs"):
                return
        with self.factory() as session, write_transaction(session):
            for job in session.scalars(select(WorkflowJob).where(WorkflowJob.status.in_(["queued", "running"]))):
                job.status = "blocked"
                job.error = "Backend stopped before this stage was recorded complete. Resume to retry the persisted stage safely."
                job.updated_at = utcnow()

    def resume(self, league_id: int, job_id: int) -> WorkflowJob:
        with self.factory() as session, write_transaction(session):
            job = self.require(session, league_id, job_id)
            if job.status in ("complete", "queued", "running"):
                return job
            if job.result.get("superseded"):
                return job
            league = session.get(League, league_id)
            if job.kind == "offseason" and league.current_season > job.season and job.stage_index < STAGES.index("advance"):
                job.status, job.cancel_requested, job.updated_at = "cancelled", True, utcnow()
                job.error = "The commissioner advanced beyond this job's season. Its saved work is retained; it cannot apply changes to a later offseason."
                job.result = job.result | {"superseded": True}
                record_activity(session, "workflow_superseded", f"Season {job.season} offseason job retained as cancelled after commissioner advancement; no later-season work was applied.", league=league)
                return job
            ensure_no_active_job(session, league_id, exclude_job_id=job.id)
            job.status, job.error, job.cancel_requested = "queued", None, False
            job.updated_at = utcnow()
            stage = job_stages(job)[job.stage_index] if job.stage_index < len(job_stages(job)) else "completion"
            record_activity(session, "workflow_resumed", f"Season {job.season} {job.kind} resumed at {stage}.", league=session.get(League, league_id))
        return job

    def restart_reviewed_draft_with_ai(self, league_id: int, job_id: int) -> WorkflowJob:
        """Switch a blocked reviewed-prospect offseason to AI generation at draft."""
        with self.factory() as session, write_transaction(session):
            job = self.require(session, league_id, job_id)
            if job.kind != "offseason" or job.status != "blocked" or job.payload.get("generation_mode") != "reviewed":
                raise DomainError("Only a blocked reviewed-prospect offseason can be restarted with AI generation")
            if job.stage_index > STAGES.index("draft"):
                raise DomainError("This offseason has passed the draft stage and cannot change prospect source")
            if session.scalar(select(DraftSelection.id).where(DraftSelection.league_id == league_id, DraftSelection.season == job.season + 1)):
                raise DomainError("Draft selections already exist. Resume the saved offseason instead")
            ensure_no_active_job(session, league_id, exclude_job_id=job.id)
            new_key = str(uuid4())
            job.request_key = new_key
            job.payload = job.payload | {"generation_mode": "ai", "request_key": new_key}
            job.result = {key: value for key, value in job.result.items() if key != "draft_usage_id"}
            job.stage_index = STAGES.index("draft_generation")
            job.status, job.error, job.cancel_requested = "queued", None, False
            job.updated_at = utcnow()
            record_activity(session, "workflow_reconfigured", f"Season {job.season} offseason restarted at draft generation using AI prospects.", league=session.get(League, league_id))
        return job

    def cancel(self, league_id: int, job_id: int) -> WorkflowJob:
        with self.factory() as session, write_transaction(session):
            job = self.require(session, league_id, job_id)
            if job.status not in ("queued", "running"):
                return job
            if job.kind == "offseason" and job.stage_index >= STAGES.index("advance"):
                raise DomainError("Advancement and its checkpoint must finish together. Retry a failed final stage instead.")
            job.cancel_requested = True
            if job.status == "queued":
                job.status = "cancelled"
            job.updated_at = utcnow()
        return job

    @staticmethod
    def require(session, league_id, job_id):
        job = LeagueService(session).require(WorkflowJob, job_id)
        if job.league_id != league_id:
            raise DomainError("Workflow not found in this league", 404)
        return job

    def run(self, job_id: int):
        with self.factory() as session, write_transaction(session):
            job = session.get(WorkflowJob, job_id)
            if not job or job.status != "queued":
                return
            job.status, job.updated_at = "running", utcnow()
        while True:
            with self.factory() as session, write_transaction(session):
                job = session.get(WorkflowJob, job_id)
                if job.status != "running":
                    return
                stages = job_stages(job)
                if job.cancel_requested and job.stage_index < len(stages) and (job.kind != "offseason" or job.stage_index < STAGES.index("advance")):
                    job.status, job.updated_at = "cancelled", utcnow()
                    return
                if job.stage_index == len(stages):
                    job.status, job.error, job.updated_at = "complete", None, utcnow()
                    job.result = job.result | {"complete": True}
                    if job.kind == "offseason":
                        job.result = job.result | {"advanced_to_season": job.season + 1}
                    from app.services.newsroom import archive_workflow_report
                    try:
                        with session.begin_nested():
                            archive_workflow_report(session, job)
                    except Exception as error:
                        logging.getLogger(__name__).error("Could not save phase report for job %s (%s)", job.id, type(error).__name__)
                    summary = "Founding proposals are ready for commissioner review." if job.kind == "founding_rosters" else f"Season {job.season} {job.kind} workflow completed with a verified checkpoint."
                    record_activity(session, "workflow_complete", summary, league=session.get(League, job.league_id))
                    return
                index = job.stage_index
            try:
                result = self.execute_stage(job, stages[index])
                with self.factory() as session, write_transaction(session):
                    current = session.get(WorkflowJob, job_id)
                    current.stage_index = index + 1
                    current.result = current.result | (result or {})
                    current.error, current.updated_at = None, utcnow()
            except Exception as error:
                with self.factory() as session, write_transaction(session):
                    current = session.get(WorkflowJob, job_id)
                    cancelled = current.cancel_requested and (current.kind != "offseason" or current.stage_index < STAGES.index("advance"))
                    current.status, current.updated_at = ("cancelled" if cancelled else "blocked"), utcnow()
                    # Never persist raw provider errors, credentials or tracebacks.
                    current.error = error.message[:600] if isinstance(error, DomainError) else f"Stage {stages[index]} failed ({type(error).__name__}). Review server configuration and retry."
                    record_activity(session, "workflow_blocked", f"Season {current.season} {current.kind} stopped at {stages[index]}; progress is preserved for retry.", league=session.get(League, current.league_id))
                return

    def execute_stage(self, job, stage):
        if job.kind == "offseason" and job.stage_index < STAGES.index("advance"):
            with self.factory() as session:
                league = session.get(League, job.league_id)
                if league.current_season != job.season:
                    raise DomainError("This saved offseason belongs to an earlier season. Commissioner advancement cannot cause it to modify a later offseason.")
        def should_cancel():
            with self.factory() as session:
                return bool(session.get(WorkflowJob, job.id).cancel_requested)
        if job.kind == "founding_rosters":
            generated = OptionalAIService(self.factory, self.settings, self.provider).generate(job.league_id, AIRequest(purpose="founding_rosters", notes=job.payload["notes"], request_key=uuid5(NAMESPACE_URL, f"hockeysim-job-{job.id}-{job.request_key}-founding")), should_cancel=should_cancel)
            return {"usage_id": generated["usage_id"]}
        def phase(action):
            return RunPhase(expected_season=job.season, seed=job.payload["seed"], request_key=uuid5(NAMESPACE_URL, f"hockeysim-job-{job.id}-{job.request_key}-{action}"))

        checkpoints = CheckpointService(self.factory, self.settings.data_dir)
        if job.kind in ("regular", "playoffs"):
            operation = SeasonService(self.factory, self.settings.data_dir).run(job.league_id, job.kind, phase(job.kind), should_cancel=should_cancel)
            if operation.status != "complete":
                raise DomainError(str(operation.result.get("message", "Simulation stopped; review legal lineups before resuming")))
            return operation.result
        if stage == "checkpoint_before":
            with self.factory() as session:
                recorded = SeasonService.season(session, job.league_id, job.season)
                seed = recorded.random_seed
            checkpoints.create(job.league_id, job.season, "end_playoffs", seed)
        elif stage == "open_offseason":
            with self.factory() as session:
                OffseasonService(session).begin(job.league_id, phase("open"))
        elif stage == "development":
            with self.factory() as session:
                reviews = OffseasonService(session).prepare_development(job.league_id)
                count = len(reviews)
            with self.factory() as session:
                from app.services.gm_careers import GMCareerService
                careers = GMCareerService(session).run(job.league_id)
            result = {"development_decisions": count, "gm_management": careers}
            if job.payload.get("ai_strategy", False):
                from app.services.ai_management import AIManagementService
                advice = AIManagementService(self.factory, self.settings, self.provider).run(job.league_id, phase("ai_strategy").request_key, should_cancel=should_cancel)
                result["ai_management"] = advice
            return result
        elif stage == "draft_generation":
            if job.payload["generation_mode"] == "ai":
                result = OptionalAIService(self.factory, self.settings, self.provider).generate(job.league_id, AIRequest(purpose="draft_classes", request_key=phase("draft_generation").request_key), should_cancel=should_cancel)
                return {"draft_usage_id": result["usage_id"]}
        elif stage == "draft":
            with self.factory() as session:
                service = OffseasonService(session)
                if job.payload["generation_mode"] == "ai":
                    return service.automate_draft(job.league_id, job.result["draft_usage_id"])
                return service.automate_reviewed_draft(job.league_id)
        elif stage == "trades":
            with self.factory() as session:
                market = TradeService(session).run_autonomous_market(job.league_id, limit=4)
                return {"gm_trade_proposals": market["proposals"], "gm_trades_completed": market["completed"]}
        elif stage == "lineups_and_free_agency":
            with self.factory() as session:
                return OffseasonService(session).automate_lineups_and_free_agency(job.league_id)
        elif stage == "advance":
            with self.factory() as session:
                operation = OffseasonService(session).advance(job.league_id, phase("advance"))
                return {"advanced_to_season": operation.result["next_season"]}
        elif stage == "checkpoint_after":
            with self.factory() as session:
                seed = SeasonService.season(session, job.league_id, job.season).random_seed
            checkpoints.create(job.league_id, job.season, "end_offseason", seed)
        return {}


class LocalWorkflowRunner:
    """Only scheduling lives in memory. Every durable receipt lives in SQLite."""
    def __init__(self, service):
        self.service = service
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="hockeysim-workflow")
        self.broadcast_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="hockeysim-broadcast")
        self.pending, self.lock = set(), Lock()

    def submit(self, job_id):
        with self.lock:
            if job_id in self.pending:
                return
            self.pending.add(job_id)
        def work():
            try:
                self.service.run(job_id)
                self.submit_recap(job_id)
            except Exception as error:
                logging.getLogger(__name__).error("Workflow %s worker stopped (%s)", job_id, type(error).__name__)
                try:
                    with self.service.factory() as session, write_transaction(session):
                        job = session.get(WorkflowJob, job_id)
                        if job and job.status in ("queued", "running"):
                            job.status, job.updated_at = "blocked", utcnow()
                            job.error = "The local worker stopped unexpectedly. Saved stage progress is preserved; resume after checking backend configuration."
                except Exception as persistence_error:
                    logging.getLogger(__name__).error("Could not persist workflow interruption (%s); restart recovery will mark the receipt blocked", type(persistence_error).__name__)
            finally:
                with self.lock:
                    self.pending.discard(job_id)
        self.executor.submit(work)

    def submit_recap(self, job_id):
        with self.service.factory() as session:
            job = session.get(WorkflowJob, job_id)
            if not job or job.status != "complete" or job.kind not in ("regular", "playoffs", "offseason"):
                return
            league_id, season, phase = job.league_id, job.season, job.kind
        self.submit_phase_recap(league_id, season, phase)

    def submit_phase_recap(self, league_id, season, phase, provider=None):
        from app.models import AIUsageRecord, LeagueStory
        from app.services.broadcast import write_recap
        from app.services.newsroom import workflow_report_key

        with self.service.factory() as session:
            story_id = session.scalar(select(LeagueStory.id).join(AIUsageRecord).where(
                AIUsageRecord.request_key == workflow_report_key(league_id, season, phase),
                LeagueStory.league_id == league_id,
            ))
        if story_id is None:
            return
        selected_provider = provider if provider is not None else self.service.provider

        def work():
            try:
                write_recap(self.service.factory, self.service.settings, league_id, story_id, selected_provider)
            except Exception as error:
                logging.getLogger(__name__).error("Recap worker stopped for story %s (%s)", story_id, type(error).__name__)

        self.broadcast_executor.submit(work)

    def close(self):
        self.executor.shutdown(wait=True)
        self.broadcast_executor.shutdown(wait=True)
