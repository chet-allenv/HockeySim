from fastapi import APIRouter, Request
from sqlalchemy import func, select

from app.models import LeagueRulesVersion, LeagueSeason, SeasonGame, WorkflowJob
from app.schemas.jobs import GenerationJobRequest, JobOut, OffseasonJobRequest, PhaseJobRequest
from app.services.workflows import WorkflowService, public_job

router = APIRouter(prefix="/api/v1/leagues/{league_id}/jobs")


def service(request):
    return WorkflowService(request.app.state.session_factory, request.app.state.settings, getattr(request.app.state, "ai_provider", None))


def schedule(request, job):
    if job.status == "queued":
        request.app.state.workflow_runner.service.provider = getattr(request.app.state, "ai_provider", None)
        request.app.state.workflow_runner.submit(job.id)
    return public_job(job)


def progress_out(session, job):
    output = public_job(job)
    if job.kind in ("regular", "playoffs"):
        season_id = session.scalar(select(LeagueSeason.id).where(LeagueSeason.league_id == job.league_id, LeagueSeason.season == job.season))
        if season_id:
            completed = session.scalar(select(func.count()).select_from(SeasonGame).where(SeasonGame.season_id == season_id, SeasonGame.competition == job.kind, SeasonGame.played_at.is_not(None)))
            output.result = output.result | {"games_completed": completed}
            if job.kind == "regular":
                season = session.get(LeagueSeason, season_id)
                rules = session.get(LeagueRulesVersion, season.rules_id) if season else None
                total_games = 16 * (rules.proposal.get("regular_games", 40) if rules else 40) // 2
                output.result = output.result | {"total_games": total_games}
                if job.status != "complete":
                    output.progress = round(100 * completed / total_games, 1)
    return output


@router.get("", response_model=list[JobOut])
def jobs(league_id: int, request: Request):
    with request.app.state.session_factory() as session:
        return [progress_out(session, job) for job in session.scalars(select(WorkflowJob).where(WorkflowJob.league_id == league_id).order_by(WorkflowJob.id.desc()).limit(100))]


@router.post("/offseason", response_model=JobOut, status_code=202)
def start(league_id: int, data: OffseasonJobRequest, request: Request):
    return schedule(request, service(request).create(league_id, data))


@router.post("/regular", response_model=JobOut, status_code=202)
def regular(league_id: int, data: PhaseJobRequest, request: Request):
    return schedule(request, service(request).create_phase(league_id, "regular", data))


@router.post("/founding-rosters", response_model=JobOut, status_code=202)
def founding(league_id: int, data: GenerationJobRequest, request: Request):
    return schedule(request, service(request).create_generation(league_id, data))


@router.post("/playoffs", response_model=JobOut, status_code=202)
def playoffs(league_id: int, data: PhaseJobRequest, request: Request):
    return schedule(request, service(request).create_phase(league_id, "playoffs", data))


@router.get("/{job_id}", response_model=JobOut)
def get_job(league_id: int, job_id: int, request: Request):
    with request.app.state.session_factory() as session:
        return progress_out(session, service(request).require(session, league_id, job_id))


@router.post("/{job_id}/resume", response_model=JobOut, status_code=202)
def resume(league_id: int, job_id: int, request: Request):
    return schedule(request, service(request).resume(league_id, job_id))


@router.post("/{job_id}/restart-with-ai", response_model=JobOut, status_code=202)
def restart_with_ai(league_id: int, job_id: int, request: Request):
    return schedule(request, service(request).restart_reviewed_draft_with_ai(league_id, job_id))


@router.post("/{job_id}/cancel", response_model=JobOut)
def cancel(league_id: int, job_id: int, request: Request):
    return public_job(service(request).cancel(league_id, job_id))
