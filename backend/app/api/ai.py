from typing import Literal

from fastapi import APIRouter, Request
from sqlalchemy import select

from app.api.routes import DB, Limit, Offset
from app.models import AIUsageRecord, League, LeagueStory
from app.schemas.ai import AIRequest, StoryApproval
from app.services.league import LeagueService
from app.services.optional_ai import OptionalAIService
from app.services.founding_review import FoundingCorrection, correct_founding_package

router = APIRouter(prefix="/api/v1")


def service(request: Request) -> OptionalAIService:
    return OptionalAIService(request.app.state.session_factory, request.app.state.settings, getattr(request.app.state, "ai_provider", None))


@router.get("/leagues/{league_id}/ai/status")
def ai_status(league_id: int, request: Request):
    return service(request).status(league_id)


@router.post("/leagues/{league_id}/ai/chatgpt/{action}")
def chatgpt_action(league_id: int, action: str, request: Request, db: DB):
    if action not in ("sign-in", "disconnect"):
        from app.services.league import DomainError
        raise DomainError("Unsupported ChatGPT connection action", 404)
    LeagueService(db).require(League, league_id)
    return service(request).chatgpt_action(action)


@router.post("/leagues/{league_id}/ai/requests")
def ai_request(league_id: int, data: AIRequest, request: Request):
    return service(request).generate(league_id, data)


@router.get("/leagues/{league_id}/ai/usage")
def ai_usage(league_id: int, db: DB, offset: Offset = 0, limit: Limit = 50):
    LeagueService(db).require(League, league_id)
    records = db.scalars(select(AIUsageRecord).where(AIUsageRecord.league_id == league_id).order_by(AIUsageRecord.id.desc()).offset(offset).limit(limit)).all()
    archived = dict(db.execute(select(LeagueStory.usage_id, LeagueStory.id).where(LeagueStory.league_id == league_id)).all())
    return [{"id": record.id, "season": record.season, "purpose": record.purpose, "model": record.model, "input_tokens": record.input_tokens, "output_tokens": record.output_tokens, "reserved_tokens": record.reserved_tokens, "status": record.status, "result": record.result, "story_id": archived.get(record.id), "created_at": record.created_at} for record in records]


@router.get("/leagues/{league_id}/ai/requests/{usage_id}")
def saved_ai_request(league_id: int, usage_id: int, db: DB):
    from app.services.league import DomainError

    record = LeagueService(db).require(AIUsageRecord, usage_id)
    if record.league_id != league_id:
        raise DomainError("AI request does not belong to this league", 404)
    return {"id": record.id, "status": record.status, "result": record.result}


@router.post("/leagues/{league_id}/ai/requests/{usage_id}/approve-story")
def approve_story(league_id: int, usage_id: int, data: StoryApproval, request: Request):
    story = service(request).approve_story(league_id, usage_id, data)
    return {"id": story.id, "season": story.season, "usage_id": story.usage_id, "title": story.title, "body": story.body, "created_at": story.created_at, "source": "Commissioner-reviewed AI-assisted draft"}


@router.post("/leagues/{league_id}/ai/requests/{usage_id}/approve-founding-rosters")
def approve_founding_rosters(league_id: int, usage_id: int, request: Request):
    return service(request).approve_founding_rosters(league_id, usage_id)


@router.post("/leagues/{league_id}/ai/requests/{usage_id}/correct-founding-package")
def correct_founding(league_id: int, usage_id: int, data: FoundingCorrection, db: DB):
    record = correct_founding_package(db, league_id, usage_id, data)
    return {"usage_id": record.id, "status": "draft", "content": record.result}


@router.get("/leagues/{league_id}/stories")
def league_stories(
    league_id: int, db: DB, offset: Offset = 0, limit: Limit = 50,
    recap_phase: Literal["regular", "playoffs", "offseason"] | None = None,
    recap_season: int | None = None,
):
    LeagueService(db).require(League, league_id)
    query = select(LeagueStory, AIUsageRecord.result).join(AIUsageRecord).where(LeagueStory.league_id == league_id)
    if recap_phase is not None:
        query = query.where(AIUsageRecord.result["recap"]["phase"].as_string() == recap_phase)
    if recap_season is not None:
        query = query.where(LeagueStory.season == recap_season, AIUsageRecord.result["recap"]["phase"].as_string().is_not(None))
    stories = db.execute(query.order_by(LeagueStory.id.desc()).offset(offset).limit(limit))
    response = []
    for story, result in stories:
        result = result or {}
        source = "Commissioner-reviewed AI-assisted draft"
        if result.get("authoritative_report"):
            source = "Recorded league events"
        elif result.get("auto_archived"):
            source = "AI recap from recorded league results"
        response.append({
            "id": story.id, "season": story.season, "usage_id": story.usage_id,
            "title": story.title, "body": story.body, "created_at": story.created_at, "source": source,
            "source_game_ids": result.get("source_game_ids", []), "references": result.get("references", {}),
            "recap": result.get("recap"),
        })
    return response


@router.post("/leagues/{league_id}/stories/{story_id}/recap")
def retry_phase_recap(league_id: int, story_id: int, request: Request):
    from app.services.broadcast import write_recap

    return write_recap(request.app.state.session_factory, request.app.state.settings, league_id, story_id,
                       getattr(request.app.state, "ai_provider", None))


@router.get("/leagues/{league_id}/rivalries")
def rivalries(league_id: int, db: DB):
    from app.services.newsroom import rivalry_evidence
    LeagueService(db).require(League, league_id)
    return rivalry_evidence(db, league_id)


@router.post("/leagues/{league_id}/stories/generate-season-recap")
def generate_season_recap(league_id: int, request: Request):
    story = service(request).generate_season_story(league_id)
    return {"id": story.id, "season": story.season, "usage_id": story.usage_id, "title": story.title, "body": story.body, "created_at": story.created_at, "source": "AI recap grounded in recorded league results"}
