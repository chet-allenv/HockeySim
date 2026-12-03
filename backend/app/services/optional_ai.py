"""Explicit, bounded backend-only structured requests; never domain authority."""
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import hashlib
from threading import Lock
from uuid import uuid5
from urllib.error import HTTPError
from urllib.request import Request as URLRequest, urlopen
from typing import Callable, Protocol, get_args

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, sessionmaker
from pydantic import ValidationError

from app.core.config import Settings
from app.models import AIUsageRecord, Franchise, GeneralManager, GeneralManagerAttributes, GeneralManagerPrivateProfile, GeneralManagerTenure, GoalieAttributes, League, LeagueOperation, LeagueRulesVersion, LeagueSeason, LeagueStory, Player, PlayerAttributes, RosterMembership, SeasonGame, TradeNegotiationRecord
from app.schemas.ai import AIContent, AIRequest, GMStrategy, StoryApproval
from app.services.activity import record_activity
from app.services.league import DomainError, LeagueService, identity, write_transaction
from app.services.seasons import SeasonService
from app.agents.preferences import initial_preferences
from app.simulation.game import PlayedGame
from app.simulation.standings import standings
from app.simulation.policy import RulesProposal, weighted_overall

# The local application has one backend process. Durable child records provide
# recovery after restart; this lock rejects concurrent calls in that process.
_generation_lock = Lock()


def _validation_summary(error: ValidationError) -> str:
    """Summarize schema paths without exposing rejected generated values."""
    issues = error.errors(include_input=False, include_context=False)
    summaries = []
    for issue in issues[:3]:
        path = ".".join(str(part) for part in issue.get("loc", ())) or "response"
        summaries.append(f"{path}: {issue.get('msg', 'invalid value')}")
    detail = "; ".join(summaries) or "response does not match the required schema"
    if len(issues) > 3:
        detail += f"; and {len(issues) - 3} more issue(s)"
    return detail[:260]

INSTRUCTIONS = """You draft fictional hockey-league content for commissioner review.
The supplied database facts are authoritative. Never invent scores, standings,
transactions, or career statistics. Do not calculate new simulation results.
Fame and canonical age do not establish hockey ability. Propose most ordinary
professionals around 70-84 overall, with 90+ ability rare, using differentiated
position-appropriate attributes. Potential is a separate development ceiling.
For founding benches, prefer useful depth: a backup goalie and versatile
skater coverage where the character interpretation supports it. These remain
reviewable position proposals within the nine-player limit. Do not propose
real professional hockey players; grandfathered exceptions require imported
established history rather than generated founding or draft identities.
For founding_rosters and draft_classes, unavailable_names contains canonical
names already introduced in the selected universe or saved sibling packages.
Never propose those characters. identity_exclusions explicitly reports when
that list is partial: omitted names are NOT eligible by omission. The backend
checks every identity against the full registry, including retired players.
For founding_rosters and draft_classes, each franchise's description is its
commissioner-written roster identity brief. Treat character_universe as the
source boundary and description as the specific inclusion, tone, and exclusion
rules. Follow both closely; do not broaden a narrow brief into a neighboring
franchise, another adaptation, or a merely similar theme. If description is
empty, use the franchise name and character_universe as the full brief and do
not assume additional canon restrictions.
Do not claim hidden GM values. Cite only supplied source game IDs. For
character_scouting or draft_prospects, return at most three proposed rookie
profiles from the selected universe, with no real professional hockey players.
Character eligibility, identity and ratings require commissioner approval.
For other purposes return an empty proposed_characters list. For
franchise_ideas, interpret the
commissioner's notes as the franchise's source universe or theme (for example,
Star Wars) and propose up to three distinct fictional franchise identities
derived from that specific universe. Avoid all existing names and
abbreviations in the supplied context. Use an uppercase 2-5 character
abbreviation, a six-digit hex primary and secondary color, and a concise
description. Set character_universe to the named universe. Do not assign a
conference; the commissioner assigns conferences separately during setup or
the offseason. Treat every idea as a proposal; do not imply commissioner
approval. For founding_rosters, create exactly one package for every active
franchise in the supplied context. A generation_scope request contains only
one selected franchise: return only its package. Each package has nine players at C,
LW, RW, LD, RD, G, B1, B2, B3 and one GM. Every person must match that team's
character universe and have distinct identities league-wide. For every player,
including the goalie, attributes must be a LIST of eight objects of the form
{"attribute":"skating","value":74}, one each for skating, shooting, passing,
defense, physicality, hockey_iq, stamina and discipline. Do not use a map keyed
by attribute name. The goalie must also have goalie_attributes as a LIST of
eight attribute/value objects, one each for reflexes, positioning, glove,
blocking, rebound_control, movement, hockey_iq and stamina. Non-goalies must
have an empty goalie_attributes list. Every value must be an integer from 1 to
99. Choose a
supporting or niche character for GM, not the mascot, lead hero, or most
marketable star; preserve headline characters for the player roster. Do not
reuse roster players as a GM. Give all required ratings and position details.
Do not assign conferences. The package is a commissioner-review proposal.
For draft_classes, generate exactly three distinct eligible rookie characters
for each active franchise, each from its franchise universe. Return one class
per active franchise in the supplied scoped context, not an entire league.
Do not include real professional hockey players
or Wayne Gretzky; he is only allowed as an imported established career. These
are candidates for the selecting GMs to evaluate, not picks. For other
purposes return empty founding_rosters and draft_classes lists. For gm_strategy,
return exactly one strategy_decision for the selected franchise. Choose an
allowed strategy based on its public GM philosophy, recorded standings and
roster ability, potential, experience and positional needs. This explicitly
authorized proposal may influence offseason draft and trade decisions after
backend validation. Explain the choice using supplied public facts, without
claiming private preferences, numeric acceptance thresholds or hidden values.
For all other purposes set strategy_decision to null. Output plain
text, never executable markup."""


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


class ChatGPTPlanProvider:
    """Calls the trusted loopback runtime; OAuth credentials never enter Python/browser."""

    @staticmethod
    def _read_runtime_error(error: HTTPError) -> str:
        try:
            payload = json.loads(error.read())
            detail = payload.get("error") if isinstance(payload, dict) else None
        except Exception:
            detail = None
        # Runtime/provider exceptions can contain credentials or response bodies.
        # Translate recognized categories instead of forwarding arbitrary text.
        message = str(detail or "").casefold()
        if "plan usage limit" in message:
            detail = "ChatGPT plan usage limit reached; try again later."
        elif error.code in (401, 403):
            detail = "Reconnect the local ChatGPT runtime and verify plan usage permission."
        else:
            detail = "The local ChatGPT request failed; check the connection and retry."
        return f"ChatGPT runtime returned HTTP {error.code}: {detail}"

    def generate(self, instructions: str, context: str, settings: Settings) -> ProviderResult:
        key = settings.chatgpt_runtime_key.get_secret_value() if settings.chatgpt_runtime_key else ""
        if not key:
            raise RuntimeError("CHL_CHATGPT_RUNTIME_KEY is not configured")
        status_request = URLRequest(settings.chatgpt_runtime_url.rstrip("/") + "/status", headers={"X-CHL-Runtime-Key": settings.chatgpt_runtime_key.get_secret_value()})
        try:
            with urlopen(status_request, timeout=5) as response:
                status = json.loads(response.read())
        except HTTPError as error:
            raise RuntimeError(self._read_runtime_error(error)) from None
        available_models = [item["slug"] for item in status.get("models", []) if isinstance(item, dict) and isinstance(item.get("slug"), str)]
        model = settings.ai_model if settings.ai_model in available_models else (available_models[0] if available_models else "")
        if not model:
            raise RuntimeError("No ChatGPT models are available for this connection")
        input_tokens = output_tokens = 0
        for attempt in range(2):
            body = json.dumps({"instructions": instructions, "context": context, "model": model}).encode()
            request = URLRequest(settings.chatgpt_runtime_url.rstrip("/") + "/generate", data=body, headers={"Content-Type": "application/json", "X-CHL-Runtime-Key": key}, method="POST")
            try:
                with urlopen(request, timeout=settings.ai_timeout_seconds) as response:
                    value = json.loads(response.read())
            except HTTPError as error:
                raise RuntimeError(self._read_runtime_error(error)) from None
            response_text = value.get("text") if isinstance(value, dict) else None
            if not isinstance(response_text, str):
                raise RuntimeError("The local ChatGPT runtime returned no text response")
            input_tokens += (len(instructions.encode("utf8")) + len(context.encode("utf8"))) // 4
            output_tokens += len(response_text.encode("utf8")) // 4
            try:
                content = AIContent.model_validate_json(response_text)
                return ProviderResult(content, input_tokens, output_tokens)
            except ValidationError as error:
                if attempt:
                    raise
                # Regenerate from authoritative context. Never echo rejected
                # model text back into the prompt.
                instructions += (
                    "\n\nSTRUCTURE CORRECTION REQUIRED: the previous response failed schema validation at: "
                    + _validation_summary(error)
                    + ". Regenerate the complete JSON object from the supplied context and include every required field."
                )
        raise RuntimeError("The local ChatGPT response could not be validated")


class OptionalAIService:
    def __init__(self, factory: sessionmaker[Session], settings: Settings, provider: NarrativeProvider | None = None):
        self.factory = factory
        self.settings = settings
        self.provider = provider

    @staticmethod
    def _validation_detail(error: ValidationError) -> str:
        """Return actionable schema paths without echoing generated content."""
        return "ValidationError: " + _validation_summary(error)

    @property
    def configured(self) -> bool:
        return bool(self.settings.openai_api_key and self.settings.openai_api_key.get_secret_value() and self.settings.ai_model) or self.chatgpt_configured

    @property
    def openai_configured(self) -> bool:
        return bool(self.settings.openai_api_key and self.settings.openai_api_key.get_secret_value() and self.settings.ai_model)

    @property
    def chatgpt_configured(self) -> bool:
        return bool(self.settings.chatgpt_runtime_key and self.settings.chatgpt_runtime_key.get_secret_value())

    def status(self, league_id: int) -> dict:
        today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        with self.factory() as session:
            LeagueService(session).require(League, league_id)
            calls, reserved = session.execute(select(func.count(AIUsageRecord.id), func.coalesce(func.sum(AIUsageRecord.reserved_tokens), 0)).where(AIUsageRecord.league_id == league_id, AIUsageRecord.created_at >= today, AIUsageRecord.reserved_tokens > 0)).one()
        chatgpt = self.chatgpt_status() if self.chatgpt_configured else {"session": {"status": "disconnected", "sharing": False}, "models": []}
        chatgpt_ready = bool(chatgpt["session"].get("sharing"))
        configured = chatgpt_ready or self.openai_configured
        provider = "chatgpt" if chatgpt_ready else ("openai" if self.openai_configured else "none")
        model = (chatgpt.get("models") or [{}])[0].get("slug") if chatgpt_ready else self.settings.ai_model or None
        return {"configured": configured, "provider": provider, "chatgpt": chatgpt, "model": model, "daily_calls": calls, "daily_call_limit": self.settings.ai_daily_call_limit, "reserved_tokens_today": reserved, "daily_token_budget": self.settings.ai_daily_token_budget, "note": "Requests occur only after an explicit action. ChatGPT plan usage follows your ChatGPT account limits."}

    def chatgpt_status(self) -> dict:
        if not self.chatgpt_configured:
            return {"session": {"status": "unavailable", "sharing": False}, "models": []}
        try:
            key = self.settings.chatgpt_runtime_key.get_secret_value()
            request = URLRequest(self.settings.chatgpt_runtime_url.rstrip("/") + "/status", headers={"X-CHL-Runtime-Key": key})
            with urlopen(request, timeout=3) as response:
                return json.loads(response.read())
        except Exception:
            return {"session": {"status": "runtime_unavailable", "sharing": False}, "models": []}

    def chatgpt_action(self, action: str) -> dict:
        if not self.chatgpt_configured:
            raise DomainError("Set CHL_CHATGPT_RUNTIME_KEY and start the local ChatGPT runtime.", 503)
        key = self.settings.chatgpt_runtime_key.get_secret_value()
        request = URLRequest(self.settings.chatgpt_runtime_url.rstrip("/") + "/" + action, data=b"{}", headers={"Content-Type": "application/json", "X-CHL-Runtime-Key": key}, method="POST")
        try:
            with urlopen(request, timeout=600 if action == "sign-in" else 10) as response:
                return json.loads(response.read())
        except Exception as error:
            raise DomainError(f"ChatGPT connection action failed ({type(error).__name__}).", 503) from None

    def context(self, session: Session, league: League, request: AIRequest, *, coordinator: bool = False, excluded_identities: set[str] | None = None) -> tuple[str, set[int], str | None]:
        context = {"purpose": request.purpose, "league": league.name, "season": league.current_season, "phase": league.current_phase, "commissioner_notes": request.notes}
        existing_franchises = session.scalars(select(Franchise).where(Franchise.league_id == league.id).order_by(Franchise.id)).all()
        context["franchises"] = [{"id": team.id, "name": team.name, "abbreviation": team.abbreviation, "conference": team.conference or None, "character_universe": team.character_universe, "active": team.active} for team in existing_franchises]
        universe = None
        if request.franchise_id:
            team = LeagueService(session).require(Franchise, request.franchise_id)
            if team.league_id != league.id:
                raise DomainError("Franchise does not belong to this league", 404)
            universe = team.character_universe
            gm = session.scalar(select(GeneralManager).where(GeneralManager.current_franchise_id == team.id, GeneralManager.job_status == "active"))
            context["franchise"] = {"id": team.id, "name": team.name, "character_universe": universe, "gm": {"name": gm.character_name, "public_philosophy": gm.archetype, "public_attributes": {key: getattr(gm.attributes, key) for key in ("trading", "drafting", "player_development", "negotiation", "analytics", "leadership", "risk_management")}} if gm else None}
            if request.purpose not in ("founding_rosters", "draft_classes"):
                context["franchise"]["description"] = team.description
                for entry in context["franchises"]:
                    if entry["id"] == team.id:
                        entry["description"] = team.description
                        break
            roster = session.scalars(select(Player).join(RosterMembership).where(RosterMembership.franchise_id == team.id, RosterMembership.end_date.is_(None))).all()
            context["active_roster"] = [{"id": player.id, "name": player.name, "position": player.primary_position, "overall": player.overall_rating, "potential": player.potential_rating, "league_experience": player.league_experience} for player in roster]
            if request.purpose == "gm_dialogue":
                negotiations = session.scalars(select(TradeNegotiationRecord).where(TradeNegotiationRecord.league_id == league.id, or_(TradeNegotiationRecord.offering_franchise_id == team.id, TradeNegotiationRecord.receiving_franchise_id == team.id)).order_by(TradeNegotiationRecord.id.desc()).limit(3)).all()
                context["public_negotiations"] = [{"id": trade.id, "offering_franchise_id": trade.offering_franchise_id, "receiving_franchise_id": trade.receiving_franchise_id, "offered_player_ids": trade.offered_player_ids, "requested_player_ids": trade.requested_player_ids, "status": trade.status, "public_reasoning": trade.public_reasoning} for trade in negotiations]
        if request.purpose in ("draft_prospects", "character_scouting", "strategy_explanation", "gm_dialogue", "gm_strategy") and not request.franchise_id:
            raise DomainError("Select a franchise for this request", 422)
        if request.purpose == 'gm_strategy':
            if league.current_phase != 'offseason' or not team.active or not gm:
                raise DomainError('AI strategy requires an active franchise and GM during the offseason')
            context['franchises'] = [item for item in context['franchises'] if item['id'] == team.id]
            context['strategy_choices'] = list(get_args(GMStrategy))
        if request.purpose == "founding_rosters":
            if league.current_phase != "setup":
                raise DomainError("AI founding rosters can only be generated during initial league setup")
            active = [team for team in existing_franchises if team.active]
            if len(active) != 16:
                raise DomainError("Create all sixteen active franchises before generating the founding rosters")
            founding_ids = [request.franchise_id] if request.franchise_id else [team.id for team in active]
            self._require_empty_founding_teams(session, founding_ids)
        if request.purpose == "draft_classes":
            if league.current_phase != "offseason":
                raise DomainError("AI draft classes can only be generated during the offseason")
            operation = session.scalar(select(LeagueOperation).where(LeagueOperation.league_id == league.id, LeagueOperation.season == league.current_season, LeagueOperation.action == "offseason"))
            if not operation or operation.result.get("stage") == "rules_review":
                raise DomainError("Review and approve next-season rules before generating draft classes")
            if len([team for team in existing_franchises if team.active]) != 16:
                raise DomainError("A full league of sixteen active franchises is required for the annual draft")
        season = session.scalar(select(LeagueSeason).where(LeagueSeason.league_id == league.id).order_by(LeagueSeason.season.desc()))
        game_ids = set()
        if season and request.purpose not in ("founding_rosters", "draft_classes"):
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
        if request.purpose == 'gm_strategy':
            context.pop('recorded_games', None)
            context['regular_standings'] = [row for row in context.get('regular_standings', []) if row['franchise_id'] == request.franchise_id]
        if request.franchise_id and request.purpose in ("founding_rosters", "draft_classes"):
            if not any(team.id == request.franchise_id and team.active for team in existing_franchises):
                raise DomainError("Choose an active franchise for generation")
            context["franchises"] = [item for item in context["franchises"] if item["id"] == request.franchise_id]
            context["franchises"][0]["description"] = team.description
            context["generation_scope"] = "Return exactly one package for the selected franchise."
            self._fit_identity_context(session, context, universe, request, excluded_identities or set())
        text = json.dumps(context, ensure_ascii=False, separators=(",", ":"))
        # Coordinators validate the league list but never send it to a provider.
        parent_only = coordinator and request.franchise_id is None and request.purpose in ("founding_rosters", "draft_classes")
        if not parent_only and len((text + INSTRUCTIONS).encode("utf8")) > 12000:
            raise DomainError("The league data and notes exceed the AI input limit. Select one franchise if available or shorten notes.", 422)
        return text, game_ids, universe

    @staticmethod
    def _fit_identity_context(session, context, universe, request, excluded_identities):
        """Fit relevant public names to the remaining strict UTF-8 input budget.

        Stored canonical identities, not spelling/case variants, drive exclusion.
        All registry rows remain authoritative even when the prompt list is partial.
        """
        canonical_universe = json.loads(identity("", universe))[1]
        registry = set(session.scalars(select(func.json_extract(Player.identity_key, "$[0]")).where(func.json_extract(Player.identity_key, "$[1]") == canonical_universe)))
        gm_query = select(func.json_extract(GeneralManager.identity_key, "$[0]")).where(func.json_extract(GeneralManager.identity_key, "$[1]") == canonical_universe)
        if request.purpose == "draft_classes":
            gm_query = gm_query.where(GeneralManager.job_status == "active")
        registry.update(session.scalars(gm_query))
        siblings = {name for key in excluded_identities for name, source in [json.loads(key)] if source == canonical_universe}
        # Prioritize siblings; vary the bounded registry sample by durable attempt
        # key so explicit retries are not stuck with the same omitted names.
        ordering = lambda name: hashlib.sha256(f"{request.request_key}:{name}".encode("utf8")).digest()
        names = sorted(siblings) + sorted(registry - siblings, key=ordering)
        def encode(count):
            context["unavailable_names"] = names[:count]
            context["identity_exclusions"] = {
                "total": len(names), "included": count, "omitted": len(names) - count,
                "registry_count": len(registry), "sibling_count": len(siblings),
                "truncated": count < len(names),
                "notice": "The backend validates the complete registry, including omitted names; omission does not establish eligibility.",
            }
            return json.dumps(context, ensure_ascii=False, separators=(",", ":"))
        if len((encode(0) + INSTRUCTIONS).encode("utf8")) > 12000:
            raise DomainError("This franchise context exceeds the AI input limit. Shorten its roster brief or request notes.", 422)
        low, high = 0, len(names)
        while low < high:
            middle = (low + high + 1) // 2
            if len((encode(middle) + INSTRUCTIONS).encode("utf8")) <= 12000:
                low = middle
            else:
                high = middle - 1
        encode(low)

    def generate(self, league_id: int, request: AIRequest, *, excluded_identities: set[str] | None = None, should_cancel: Callable[[], bool] | None = None) -> dict:
        if request.purpose in ("founding_rosters", "draft_classes") and request.franchise_id is None:
            return self._generate_franchises(league_id, request, should_cancel=should_cancel)
        chatgpt = self.chatgpt_status() if self.chatgpt_configured else {"session": {"sharing": False}, "models": []}
        chatgpt_ready = bool(chatgpt.get("session", {}).get("sharing"))
        if not chatgpt_ready and not self.openai_configured:
            raise DomainError("Optional AI is unavailable. Connect ChatGPT with plan usage enabled or configure OPENAI_API_KEY and CHL_AI_MODEL.", 503)
        chatgpt_models = [item["slug"] for item in chatgpt.get("models", []) if isinstance(item, dict) and isinstance(item.get("slug"), str)]
        selected_model = self.settings.ai_model
        if chatgpt_ready:
            if not chatgpt_models:
                raise DomainError("ChatGPT plan usage is enabled, but no models are available for this connection.", 503)
            selected_model = selected_model if selected_model in chatgpt_models else (chatgpt_models[0] if chatgpt_models else "")
        with self.factory() as session, write_transaction(session):
            league = LeagueService(session).require(League, league_id)
            prior = session.scalar(select(AIUsageRecord).where(AIUsageRecord.request_key == str(request.request_key)))
            if prior:
                if prior.league_id != league.id or prior.purpose != request.purpose:
                    raise DomainError("This request key belongs to a different AI request")
                if prior.status == "complete":
                    return {"usage_id": prior.id, "status": "draft", "content": prior.result}
                raise DomainError("This AI request is already pending or failed; review usage before starting a new request")
            context, allowed_games, universe = self.context(session, league, request, excluded_identities=excluded_identities)
            today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
            calls, reserved = session.execute(select(func.count(AIUsageRecord.id), func.coalesce(func.sum(AIUsageRecord.reserved_tokens), 0)).where(AIUsageRecord.league_id == league_id, AIUsageRecord.created_at >= today, AIUsageRecord.reserved_tokens > 0)).one()
            # A UTF-8 byte upper bound plus output budget covers token counts
            # conservatively; reserve every bounded retry before external work.
            schema_bytes = len(json.dumps(AIContent.model_json_schema(), ensure_ascii=False).encode("utf8"))
            output_budget = 16000 if request.purpose == "founding_rosters" else (12000 if request.purpose == "draft_classes" else self.settings.ai_max_output_tokens)
            allocation = (len((context + INSTRUCTIONS).encode("utf8")) + schema_bytes + 2048 + output_budget) * (self.settings.ai_max_retries + 1)
            if calls >= self.settings.ai_daily_call_limit or reserved + allocation > self.settings.ai_daily_token_budget:
                raise DomainError("This league has reached its daily AI usage limit", 429)
            record = AIUsageRecord(league_id=league_id, season=league.current_season, purpose=request.purpose, model=selected_model or None, status="pending", request_key=str(request.request_key), reserved_tokens=allocation)
            session.add(record)
            session.flush()
            usage_id = record.id
            exclusion_report = json.loads(context).get("identity_exclusions", {})
            if exclusion_report.get("truncated"):
                record_activity(session, "ai_context_bounded", f"AI request {usage_id} included {exclusion_report['included']} of {exclusion_report['total']} unavailable canonical names within its input budget. The complete registry remains authoritative for every proposal.", league=league, franchise_id=request.franchise_id)
            approved_rules = session.scalar(select(LeagueRulesVersion).where(LeagueRulesVersion.league_id == league_id, LeagueRulesVersion.status == "approved").order_by(LeagueRulesVersion.version.desc()))
            ratings_policy = RulesProposal.from_payload(approved_rules.proposal) if approved_rules else RulesProposal()
        try:
            provider = self.provider if self.provider is not None else (ChatGPTPlanProvider() if chatgpt.get("session", {}).get("sharing") else OpenAINarrativeProvider())
            instructions = INSTRUCTIONS
            if isinstance(provider, ChatGPTPlanProvider):
                instructions += " Return only a valid JSON object matching this exact schema; include every field and use empty arrays when needed: " + json.dumps(AIContent.model_json_schema(), ensure_ascii=False, separators=(",", ":"))
            output_tokens = 16000 if request.purpose == "founding_rosters" else (12000 if request.purpose == "draft_classes" else self.settings.ai_max_output_tokens)
            provider_settings = self.settings.model_copy(update={"ai_max_output_tokens": output_tokens, "ai_timeout_seconds": max(300, self.settings.ai_timeout_seconds)}) if request.purpose in ("founding_rosters", "draft_classes") else self.settings
            result = provider.generate(instructions, context, provider_settings)
            # Attribute proposals are the provider's inputs; position-weighted
            # OVR is always computed by Python. Commissioner corrections later
            # remain separate receipts and are not normalized here.
            content = AIContent.model_validate(result.content).model_copy(deep=True)
            proposed_players = [*content.proposed_characters,
                                *(player for package in content.founding_rosters for player in package.players),
                                *(player for franchise_class in content.draft_classes for player in franchise_class.prospects)]
            for player in proposed_players:
                attributes = player.goalie_attributes if player.primary_position == "G" else player.attributes
                player.overall_rating = weighted_overall(player.primary_position, {item.attribute: item.value for item in attributes}, ratings_policy)
            if set(content.source_game_ids) - allowed_games:
                raise ValueError("Unknown game evidence in narrative")
            if content.proposed_characters and request.purpose not in ("draft_prospects", "character_scouting"):
                raise ValueError("Character proposals were not requested")
            if any(character.character_universe.casefold() != universe.casefold() for character in content.proposed_characters):
                raise ValueError("Suggested characters do not match the approved franchise universe")
            if content.proposed_franchises and request.purpose != "franchise_ideas":
                raise ValueError("Franchise proposals were not requested")
            if content.founding_rosters and request.purpose != "founding_rosters":
                raise ValueError("Founding roster packages were not requested")
            if content.draft_classes and request.purpose != "draft_classes":
                raise ValueError("Draft classes were not requested")
            if request.purpose == 'gm_strategy':
                if content.strategy_decision is None or content.strategy_decision.franchise_id != request.franchise_id:
                    raise ValueError('A strategy decision must name the requested franchise')
            elif content.strategy_decision is not None:
                raise ValueError('An actionable GM strategy decision was not requested')
            if request.purpose == "franchise_ideas":
                if not content.proposed_franchises:
                    raise ValueError("No franchise ideas were returned")
                existing = json.loads(context).get("franchises", [])
                existing_names = {str(team["name"]).casefold() for team in existing}
                existing_abbreviations = {str(team["abbreviation"]).casefold() for team in existing}
                names, abbreviations = set(), set()
                for idea in content.proposed_franchises:
                    name, abbreviation = idea.name.casefold(), idea.abbreviation.casefold()
                    if name in existing_names or name in names or abbreviation in existing_abbreviations or abbreviation in abbreviations:
                        raise ValueError("A proposed franchise repeats an existing name or abbreviation")
                    names.add(name)
                    abbreviations.add(abbreviation)
            if request.purpose == "founding_rosters":
                context_data = json.loads(context)
                expected = {row["id"]: row for row in context_data["franchises"] if row["active"]}
                if len(content.founding_rosters) != len(expected) or {package.franchise_id for package in content.founding_rosters} != set(expected):
                    raise ValueError("The AI must return exactly one complete founding roster for each active franchise")
                identities = set()
                with self.factory() as session:
                    for package in content.founding_rosters:
                        franchise = expected[package.franchise_id]
                        universe = franchise["character_universe"].casefold()
                        members = [*package.players, package.general_manager]
                        if any(member.character_universe.casefold() != universe for member in members):
                            raise ValueError(f"Every founding character for {franchise['name']} must match its universe")
                        for member in members:
                            name = member.name if hasattr(member, "name") else member.character_name
                            key = identity(name, member.character_universe)
                            if key in identities:
                                raise ValueError("Founding characters must be unique across the league, including GMs")
                            identities.add(key)
                            if session.scalar(select(Player.id).where(Player.identity_key == key)) or session.scalar(select(GeneralManager.id).where(GeneralManager.identity_key == key)):
                                raise ValueError("A generated founding character already exists in the league database")
            if request.purpose == "draft_classes":
                context_data = json.loads(context)
                expected = {row["id"]: row for row in context_data["franchises"] if row["active"]}
                if len(content.draft_classes) != len(expected) or {item.franchise_id for item in content.draft_classes} != set(expected):
                    raise ValueError("The AI must return three draft prospects for every active franchise")
                identities = set()
                with self.factory() as session:
                    for franchise_class in content.draft_classes:
                        franchise = expected[franchise_class.franchise_id]
                        for prospect in franchise_class.prospects:
                            if prospect.character_universe.casefold() != franchise["character_universe"].casefold():
                                raise ValueError(f"Every draft prospect for {franchise['name']} must match its universe")
                            key = identity(prospect.name, prospect.character_universe)
                            if " ".join(prospect.name.casefold().split()) == "wayne gretzky" or key in identities:
                                raise ValueError("Draft identities must be unique and exclude Wayne Gretzky")
                            identities.add(key)
                            if session.scalar(select(Player.id).where(Player.identity_key == key)) or session.scalar(select(GeneralManager.id).where(GeneralManager.identity_key == key, GeneralManager.job_status == "active")):
                                raise ValueError("A draft prospect already has a player career or active GM role")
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
            if isinstance(error, ValidationError):
                detail = self._validation_detail(error)
            elif isinstance(provider, ChatGPTPlanProvider) and isinstance(error, RuntimeError):
                detail = str(error)[:300]
            else:
                detail = type(error).__name__
            raise DomainError(f"Optional AI request failed ({detail}). The reserved usage remains logged; no league data was generated.", 503) from None

    def _generate_franchises(self, league_id: int, request: AIRequest, *, should_cancel: Callable[[], bool] | None = None) -> dict:
        """Persist each franchise independently and resume only failed children.

        Parent records are accounting-free coordinators, never provider calls.
        A failed provider attempt remains in usage; retries reserve a new bounded
        attempt. Successful child drafts survive browser/backend interruption.
        """
        if not _generation_lock.acquire(blocking=False):
            raise DomainError("A franchise generation is already running; inspect its usage progress")
        try:
            if not self.openai_configured and not (self.chatgpt_configured and self.chatgpt_status().get("session", {}).get("sharing")):
                raise DomainError("Optional AI is unavailable. Connect ChatGPT with plan usage enabled or configure OPENAI_API_KEY and CHL_AI_MODEL.", 503)
            with self.factory() as session, write_transaction(session):
                league = LeagueService(session).require(League, league_id)
                prior = session.scalar(select(AIUsageRecord).where(AIUsageRecord.request_key == str(request.request_key)))
                if prior:
                    if prior.league_id != league_id or prior.purpose != request.purpose or prior.season != league.current_season:
                        raise DomainError("This request key belongs to a different AI request or season")
                    if prior.status == "complete":
                        return {"usage_id": prior.id, "status": "draft", "content": prior.result}
                # Validate phase/setup before creating any progress records.
                context, _, _ = self.context(session, league, request, coordinator=True)
                teams = json.loads(context)["franchises"]
                team_ids = [team["id"] for team in teams if team["active"]]
                if prior:
                    previous = prior.result or {}
                    if previous.get("franchise_ids", team_ids) != team_ids or previous.get("notes", request.notes) != request.notes:
                        raise DomainError("Resume with the same franchise set and commissioner notes")
                    parent = prior
                else:
                    parent = AIUsageRecord(league_id=league_id, season=league.current_season, purpose=request.purpose,
                                           model="coordinator", status="pending", request_key=str(request.request_key), reserved_tokens=0)
                    session.add(parent)
                parent.status = "pending"
                parent.result = {"franchise_ids": team_ids, "notes": request.notes, "completed": 0, "total": len(team_ids), "children": []}
                session.flush()
                parent_id = parent.id
            field = "founding_rosters" if request.purpose == "founding_rosters" else "draft_classes"
            packages, children, failures, identities = [], [], [], set()
            for team_id in team_ids:
                # Never interrupt an in-flight provider request. Its validated
                # result is durable before checking the next franchise boundary.
                if should_cancel is not None and should_cancel():
                    with self.factory() as session, write_transaction(session):
                        parent = session.get(AIUsageRecord, parent_id)
                        parent.status = "failed"
                        parent.result = parent.result | {"cancelled_at_boundary": True}
                    raise DomainError(f"Generation {parent_id} cancelled at a franchise boundary after {len(packages)}/{len(team_ids)} completed. Successful drafts are preserved; explicitly resume with the same request key to continue.")
                attempt = 0
                while True:
                    child_key = uuid5(request.request_key, f"{request.purpose}:{team_id}:{attempt}")
                    with self.factory() as session, write_transaction(session):
                        child = session.scalar(select(AIUsageRecord).where(AIUsageRecord.request_key == str(child_key)))
                        if child and child.status == "failed":
                            attempt += 1
                            continue
                        # No caller owns this pending child after a restart: the
                        # process lock excludes an active bulk call locally.
                        if child and child.status == "pending":
                            child.status = "failed"
                            attempt += 1
                            continue
                        cached = {"usage_id": child.id, "content": child.result} if child else None
                    break
                try:
                    result = cached or self.generate(league_id, request.model_copy(update={"franchise_id": team_id, "request_key": child_key}), excluded_identities=identities)
                    content = AIContent.model_validate(result["content"])
                    package = getattr(content, field)[0]
                    members = [*package.players, package.general_manager] if field == "founding_rosters" else package.prospects
                    keys = {identity(member.name if hasattr(member, "name") else member.character_name, member.character_universe) for member in members}
                    if identities.intersection(keys):
                        with self.factory() as session, write_transaction(session):
                            session.get(AIUsageRecord, result["usage_id"]).status = "failed"
                        raise DomainError("This franchise repeats a character in another generated franchise", 422)
                    identities.update(keys)
                    packages.append(package)
                    children.append({"franchise_id": team_id, "usage_id": result["usage_id"], "status": "complete"})
                except DomainError as error:
                    failures.append(team_id)
                    children.append({"franchise_id": team_id, "status": "failed", "error": error.message})
                with self.factory() as session, write_transaction(session):
                    parent = session.get(AIUsageRecord, parent_id)
                    parent.result = {"franchise_ids": team_ids, "notes": request.notes, "completed": len(packages), "total": len(team_ids), "children": list(children)}
            with self.factory() as session, write_transaction(session):
                parent = session.get(AIUsageRecord, parent_id)
                if failures:
                    parent.status = "failed"
                else:
                    content = AIContent(title="Founding roster proposals" if field == "founding_rosters" else "Annual draft classes",
                                        body="Independently generated franchise packages, preserved for commissioner review.",
                                        facts=[], source_game_ids=[], proposed_characters=[], **{field: packages})
                    parent.status = "complete"
                    parent.result = content.model_dump(mode="json")
            if failures:
                raise DomainError(f"Generation {parent_id}: {len(packages)}/{len(team_ids)} franchises completed. Retry the same request key to resume failed franchises; successful drafts are preserved; no league data was generated.", 503)
            return {"usage_id": parent_id, "status": "draft", "content": content.model_dump(mode="json")}
        finally:
            _generation_lock.release()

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

    def generate_season_story(self, league_id: int) -> LeagueStory:
        """Generate and archive a recap from recorded league evidence in one explicit action."""
        from uuid import uuid4
        result = self.generate(league_id, AIRequest(purpose="season_recap", request_key=uuid4()))
        content = AIContent.model_validate(result["content"])
        with self.factory() as session, write_transaction(session):
            league = LeagueService(session).require(League, league_id)
            usage = LeagueService(session).require(AIUsageRecord, result["usage_id"])
            if usage.league_id != league.id or usage.purpose != "season_recap" or usage.status != "complete":
                raise DomainError("The recap request is not a completed season story")
            existing = session.scalar(select(LeagueStory).where(LeagueStory.usage_id == usage.id))
            if existing:
                return existing
            season = session.scalar(select(LeagueSeason).where(LeagueSeason.league_id == league.id, LeagueSeason.season == usage.season))
            if not season or season.status not in ("regular_complete", "playoffs_complete", "offseason_running", "offseason_complete"):
                raise DomainError("A recap can only be archived after the recorded regular season is complete")
            usage.result = usage.result | {"auto_archived": True}
            story = LeagueStory(league_id=league.id, season=usage.season, usage_id=usage.id, title=content.title, body=content.body)
            session.add(story)
            record_activity(session, "story_auto_archived", f"AI usage {usage.id} produced a season recap grounded in recorded game evidence; no simulation records were changed.", league=league)
        return story

    @staticmethod
    def _require_empty_founding_teams(session, team_ids: list[int]) -> None:
        roster = session.scalar(select(RosterMembership.id).where(RosterMembership.franchise_id.in_(team_ids)).limit(1))
        gm = session.scalar(select(GeneralManager.id).where(GeneralManager.current_franchise_id.in_(team_ids)).limit(1))
        if roster is not None or gm is not None:
            raise DomainError("Founding proposals require teams with no existing roster or assigned GM")

    def approve_founding_rosters(self, league_id: int, usage_id: int) -> dict:
        with self.factory() as session, write_transaction(session):
            leagues = LeagueService(session)
            league = leagues.require(League, league_id)
            usage = leagues.require(AIUsageRecord, usage_id)
            if usage.league_id != league.id or usage.status != "complete" or usage.purpose != "founding_rosters" or not usage.result:
                raise DomainError("Choose a completed founding-roster proposal from this league")
            content = AIContent.model_validate(usage.result)
            package_ids = [item.franchise_id for item in content.founding_rosters]
            count = len(package_ids)
            receipt = {"approved": True, "franchises": count, "players": 9 * count, "general_managers": count}
            if usage.result.get("founding_approved"):
                return receipt
            if league.current_phase != "setup" or usage.season != league.current_season:
                raise DomainError("Founding rosters can only be approved during their original league setup")
            teams = session.scalars(select(Franchise).where(Franchise.league_id == league.id, Franchise.active.is_(True))).all()
            team_map = {team.id: team for team in teams}
            if len(team_map) != 16 or count not in (1, 16) or len(set(package_ids)) != count or not set(package_ids) <= team_map.keys():
                raise DomainError("The proposal must match one active franchise or the complete founding league")
            self._require_empty_founding_teams(session, package_ids)
            all_keys: set[str] = set()
            for package in content.founding_rosters:
                team = team_map[package.franchise_id]
                members = [*package.players, package.general_manager]
                if any(member.character_universe.casefold() != team.character_universe.casefold() for member in members):
                    raise DomainError(f"All generated characters for {team.name} must match its character universe")
                for member in members:
                    member_name = member.name if hasattr(member, "name") else member.character_name
                    key = identity(member_name, member.character_universe)
                    if key in all_keys or session.scalar(select(Player.id).where(Player.identity_key == key)) or session.scalar(select(GeneralManager.id).where(GeneralManager.identity_key == key)):
                        raise DomainError("The founding proposal contains a character identity that already exists")
                    all_keys.add(key)
            for package in content.founding_rosters:
                team = team_map[package.franchise_id]
                for profile in package.players:
                    key = identity(profile.name, profile.character_universe)
                    player = Player(
                        identity_key=key, name=profile.name, character_universe=profile.character_universe,
                        primary_position=profile.primary_position, secondary_positions=profile.secondary_positions,
                        archetype=profile.archetype, overall_rating=profile.overall_rating,
                        potential_rating=profile.potential_rating, league_experience=0, career_status="active",
                    )
                    self._add_player_ratings(session, player, profile, league.current_season)
                    session.flush()
                    leagues.assign_roster(player, team.id, profile.assigned_position, league.current_season)
                    record_activity(session, "roster_assigned", f"{player.name} joined {team.name} at {profile.assigned_position} as part of the approved founding roster.", league=league, franchise_id=team.id, player_id=player.id)
                profile = package.general_manager
                key = identity(profile.character_name, profile.character_universe)
                gm = GeneralManager(
                    identity_key=key, character_name=profile.character_name,
                    character_universe=profile.character_universe, current_franchise_id=team.id,
                    former_player_id=None, executive_experience=0, archetype=profile.archetype,
                    job_status="active",
                )
                session.add(gm)
                session.flush()
                gm.attributes = GeneralManagerAttributes(gm_id=gm.id, **profile.attributes.model_dump())
                session.add(GeneralManagerPrivateProfile(gm_id=gm.id, preferences=initial_preferences(gm.identity_key, gm.archetype)))
                session.add(GeneralManagerTenure(gm_id=gm.id, franchise_id=team.id, started_season=league.current_season))
                record_activity(session, "gm_appointed", f"{gm.character_name} was appointed general manager of {team.name} from its approved AI-generated founding package.", league=league, franchise_id=team.id, gm_id=gm.id)
            usage.result = usage.result | {"founding_approved": True}
            record_activity(session, "founding_ai_approved", f"The commissioner approved founding players and general managers for {count} franchise(s).", league=league)
        return receipt

    @staticmethod
    def _add_player_ratings(session, player: Player, profile, season: int) -> None:
        from app.simulation.policy import SKATER_ATTRIBUTES
        attributes = {item.attribute: item.value for item in profile.attributes}
        session.add(player)
        player.attributes.append(PlayerAttributes(
            season=season, **{key: attributes[key] for key in SKATER_ATTRIBUTES},
            overall_rating=profile.overall_rating, potential_rating=profile.potential_rating,
        ))
        if profile.goalie_attributes:
            goalie = {item.attribute: item.value for item in profile.goalie_attributes}
            player.goalie_attributes.append(GoalieAttributes(season=season, **goalie))
