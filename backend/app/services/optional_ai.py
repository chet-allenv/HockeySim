"""Explicit, bounded backend-only structured requests; never domain authority."""
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from typing import Protocol

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.models import AIUsageRecord, Franchise, GeneralManager, League, LeagueSeason, LeagueStory, Player, RosterMembership, SeasonGame, TradeNegotiationRecord
from app.schemas.ai import AIContent, AIRequest, StoryApproval
from app.services.activity import record_activity
from app.services.league import DomainError, LeagueService, write_transaction
from app.services.seasons import SeasonService
from app.simulation.game import PlayedGame
from app.simulation.standings import standings

INSTRUCTIONS = """You draft fictional hockey-league content for commissioner review.
The supplied database facts are authoritative. Never invent scores, standings,
transactions, or career statistics. Do not calculate new simulation results.
Do not claim hidden GM values. Cite only supplied source game IDs. If asked for
new characters, return at most three proposed rookie profiles from the selected
universe, with no real professional hockey players. Character eligibility,
identity and ratings require commissioner approval. For other purposes return
an empty proposed_characters list. Output plain text, never executable markup."""


@dataclass(frozen=True)
class ProviderResult:
    content: AIContent
    input_tokens: int
    output_tokens: int


class NarrativeProvider(Protocol):
    def generate(self, instructions: str, context: str, settings: Settings) -> ProviderResult: ...


class OpenAINarrativeProvider:
    def generate(self, instructions: str, context: str, settings: Settings) -> ProviderResult:
        from openai import OpenAI
        with OpenAI(api_key=settings.openai_api_key.get_secret_value(), timeout=settings.ai_timeout_seconds, max_retries=settings.ai_max_retries) as client:
            response = client.responses.parse(model=settings.ai_model, instructions=instructions, input=context, text_format=AIContent, max_output_tokens=settings.ai_max_output_tokens, store=False)
        if response.output_parsed is None:
            raise ValueError("The model refused or returned incomplete structured output")
        usage = response.usage
        return ProviderResult(response.output_parsed, usage.input_tokens if usage else 0, usage.output_tokens if usage else 0)


class OptionalAIService:
    def __init__(self, factory: sessionmaker[Session], settings: Settings, provider: NarrativeProvider | None = None):
        self.factory = factory
        self.settings = settings
        self.provider = provider or OpenAINarrativeProvider()

    @property
    def configured(self) -> bool:
        return bool(self.settings.openai_api_key and self.settings.openai_api_key.get_secret_value() and self.settings.ai_model)

    def status(self, league_id: int) -> dict:
        today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        with self.factory() as session:
            LeagueService(session).require(League, league_id)
            calls, reserved = session.execute(select(func.count(AIUsageRecord.id), func.coalesce(func.sum(AIUsageRecord.reserved_tokens), 0)).where(AIUsageRecord.league_id == league_id, AIUsageRecord.created_at >= today)).one()
        return {"configured": self.configured, "model": self.settings.ai_model or None, "daily_calls": calls, "daily_call_limit": self.settings.ai_daily_call_limit, "reserved_tokens_today": reserved, "daily_token_budget": self.settings.ai_daily_token_budget, "note": "Requests occur only after an explicit action. Daily token reservations are conservative and include retry allowance."}

    def context(self, session: Session, league: League, request: AIRequest) -> tuple[str, set[int], str | None]:
        context = {"purpose": request.purpose, "league": league.name, "season": league.current_season, "phase": league.current_phase, "commissioner_notes": request.notes}
        context["franchises"] = [{"id": team.id, "name": team.name} for team in session.scalars(select(Franchise).where(Franchise.league_id == league.id).order_by(Franchise.id))]
        universe = None
        if request.franchise_id:
            team = LeagueService(session).require(Franchise, request.franchise_id)
            if team.league_id != league.id:
                raise DomainError("Franchise does not belong to this league", 404)
            universe = team.character_universe
            gm = session.scalar(select(GeneralManager).where(GeneralManager.current_franchise_id == team.id, GeneralManager.job_status == "active"))
            context["franchise"] = {"id": team.id, "name": team.name, "character_universe": universe, "gm": {"name": gm.character_name, "public_philosophy": gm.archetype, "public_attributes": {key: getattr(gm.attributes, key) for key in ("trading", "drafting", "player_development", "negotiation", "analytics", "leadership", "risk_management")}} if gm else None}
            roster = session.scalars(select(Player).join(RosterMembership).where(RosterMembership.franchise_id == team.id, RosterMembership.end_date.is_(None))).all()
            context["active_roster"] = [{"id": player.id, "name": player.name, "position": player.primary_position, "overall": player.overall_rating, "potential": player.potential_rating, "league_experience": player.league_experience} for player in roster]
            if request.purpose == "gm_dialogue":
                negotiations = session.scalars(select(TradeNegotiationRecord).where(TradeNegotiationRecord.league_id == league.id, or_(TradeNegotiationRecord.offering_franchise_id == team.id, TradeNegotiationRecord.receiving_franchise_id == team.id)).order_by(TradeNegotiationRecord.id.desc()).limit(3)).all()
                context["public_negotiations"] = [{"id": trade.id, "offering_franchise_id": trade.offering_franchise_id, "receiving_franchise_id": trade.receiving_franchise_id, "offered_player_ids": trade.offered_player_ids, "requested_player_ids": trade.requested_player_ids, "status": trade.status, "public_reasoning": trade.public_reasoning} for trade in negotiations]
        if request.purpose in ("draft_prospects", "character_scouting", "strategy_explanation", "gm_dialogue") and not request.franchise_id:
            raise DomainError("Select a franchise for this request", 422)
        season = session.scalar(select(LeagueSeason).where(LeagueSeason.league_id == league.id).order_by(LeagueSeason.season.desc()))
        game_ids = set()
        if season:
            games = session.scalars(select(SeasonGame).where(SeasonGame.season_id == season.id, SeasonGame.played_at.is_not(None)).order_by(SeasonGame.id.desc()).limit(5)).all()
            context["recorded_games"] = []
            for game in games:
                played = PlayedGame.from_payload(game.payload)
                home, away = played.score()
                context["recorded_games"].append({"game_id": game.id, "home_franchise_id": played.home_id, "away_franchise_id": played.away_id, "home_score": home, "away_score": away, "decision": played.decision})
                game_ids.add(game.id)
            context["regular_standings"] = standings(SeasonService.season_team_ids(session, season.id), SeasonService.completed_games(session, season.id))
            context["season_champion_franchise_id"] = season.champion_franchise_id
        if request.purpose in ("season_recap", "hockey_news") and not game_ids:
            raise DomainError("Play actual recorded games before requesting results-based stories")
        text = json.dumps(context, ensure_ascii=False, separators=(",", ":"))
        if len((text + INSTRUCTIONS).encode("utf8")) > 12000:
            raise DomainError("The request context exceeds its input limit; shorten commissioner notes", 422)
        return text, game_ids, universe

    def generate(self, league_id: int, request: AIRequest) -> dict:
        if not self.configured:
            raise DomainError("Optional AI is unconfigured. Set OPENAI_API_KEY and CHL_AI_MODEL on the backend to enable explicit requests.", 503)
        with self.factory() as session, write_transaction(session):
            league = LeagueService(session).require(League, league_id)
            prior = session.scalar(select(AIUsageRecord).where(AIUsageRecord.request_key == str(request.request_key)))
            if prior:
                if prior.league_id != league.id or prior.purpose != request.purpose:
                    raise DomainError("This request key belongs to a different AI request")
                if prior.status == "complete":
                    return {"usage_id": prior.id, "status": "draft", "content": prior.result}
                raise DomainError("This AI request is already pending or failed; review usage before starting a new request")
            context, allowed_games, universe = self.context(session, league, request)
            today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
            calls, reserved = session.execute(select(func.count(AIUsageRecord.id), func.coalesce(func.sum(AIUsageRecord.reserved_tokens), 0)).where(AIUsageRecord.league_id == league_id, AIUsageRecord.created_at >= today)).one()
            # A UTF-8 byte upper bound plus output budget covers token counts
            # conservatively; reserve every bounded retry before external work.
            schema_bytes = len(json.dumps(AIContent.model_json_schema(), ensure_ascii=False).encode("utf8"))
            allocation = (len((context + INSTRUCTIONS).encode("utf8")) + schema_bytes + 2048 + self.settings.ai_max_output_tokens) * (self.settings.ai_max_retries + 1)
            if calls >= self.settings.ai_daily_call_limit or reserved + allocation > self.settings.ai_daily_token_budget:
                raise DomainError("This league has reached its daily AI usage limit", 429)
            record = AIUsageRecord(league_id=league_id, season=league.current_season, purpose=request.purpose, model=self.settings.ai_model, status="pending", request_key=str(request.request_key), reserved_tokens=allocation)
            session.add(record)
            session.flush()
            usage_id = record.id
        try:
            result = self.provider.generate(INSTRUCTIONS, context, self.settings)
            content = AIContent.model_validate(result.content)
            if set(content.source_game_ids) - allowed_games:
                raise ValueError("Unknown game evidence in narrative")
            if content.proposed_characters and request.purpose not in ("draft_prospects", "character_scouting"):
                raise ValueError("Character proposals were not requested")
            if any(character.character_universe.casefold() != universe.casefold() for character in content.proposed_characters):
                raise ValueError("Suggested characters do not match the approved franchise universe")
            with self.factory() as session, write_transaction(session):
                record = session.get(AIUsageRecord, usage_id)
                record.status = "complete"
                record.input_tokens = result.input_tokens
                record.output_tokens = result.output_tokens
                record.result = content.model_dump(mode="json")
                league = session.get(League, league_id)
                record_activity(session, "ai_draft_created", f"An optional {request.purpose.replace('_', ' ')} draft is ready for commissioner review.", league=league)
            return {"usage_id": usage_id, "status": "draft", "content": content.model_dump(mode="json")}
        except Exception as error:
            with self.factory() as session, write_transaction(session):
                session.get(AIUsageRecord, usage_id).status = "failed"
                league = session.get(League, league_id)
                record_activity(session, "ai_request_failed", "An explicit optional AI request failed; no league records were changed.", league=league)
            raise DomainError(f"Optional AI request failed ({type(error).__name__}). The reserved usage remains logged; no league data was generated.", 503) from None

    def approve_story(self, league_id: int, usage_id: int, request: StoryApproval) -> LeagueStory:
        with self.factory() as session, write_transaction(session):
            league = LeagueService(session).require(League, league_id)
            usage = LeagueService(session).require(AIUsageRecord, usage_id)
            if usage.league_id != league.id or usage.status != "complete":
                raise DomainError("Choose a completed AI draft from this league")
            existing = session.scalar(select(LeagueStory).where(LeagueStory.usage_id == usage.id))
            if existing:
                return existing
            story = LeagueStory(league_id=league.id, season=usage.season, usage_id=usage.id, title=request.title, body=request.body)
            session.add(story)
            record_activity(session, "story_approved", "The commissioner reviewed and accepted an AI-assisted story into the local league news archive.", league=league)
        return story
