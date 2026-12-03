"""Explicit opt-in AI strategy proposals with durable, honest fallback.

The provider receives public context and never writes domain state. Each team
gets at most one provider invocation per explicit run; completed teams survive
interruption, and failures retain their deterministic strategy with provenance.
"""
from threading import Lock
from typing import Callable
from uuid import UUID, uuid5

from pydantic import ValidationError

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.models import AIUsageRecord, Franchise, GeneralManager, GeneralManagerPrivateProfile, GeneralManagerTenure, League, LeagueOperation
from app.schemas.ai import AIContent, AIRequest
from app.services.activity import record_activity
from app.services.league import DomainError, LeagueService, write_transaction
from app.services.optional_ai import NarrativeProvider, OptionalAIService
from app.services.trades import gm_agent

_management_lock = Lock()


class AIManagementService:
    def __init__(self, factory: sessionmaker[Session], settings: Settings, provider: NarrativeProvider | None = None):
        self.factory = factory
        self.settings = settings
        self.ai = OptionalAIService(factory, settings, provider)

    @staticmethod
    def operation(session: Session, league: League) -> LeagueOperation:
        if league.current_phase != 'offseason':
            raise DomainError('AI management requires an open offseason')
        operation = session.scalar(select(LeagueOperation).where(LeagueOperation.league_id == league.id, LeagueOperation.season == league.current_season, LeagueOperation.action == 'offseason'))
        if not operation:
            raise DomainError('Open the offseason before optional AI management')
        return operation

    def run(self, league_id: int, request_key: UUID | str, should_cancel: Callable[[], bool] | None = None) -> dict:
        if not _management_lock.acquire(blocking=False):
            raise DomainError('An optional AI management run is already active; inspect its saved progress')
        try:
            return self._run(league_id, UUID(str(request_key)), should_cancel)
        finally:
            _management_lock.release()

    def _run(self, league_id: int, request_key: UUID, should_cancel) -> dict:
        with self.factory() as session:
            league = LeagueService(session).require(League, league_id)
            operation = self.operation(session, league)
            if operation.result.get('ai_strategy_request_key') == str(request_key) and operation.result.get('ai_strategy_complete'):
                return operation.result['ai_strategy_summary']
            season = league.current_season
            team_ids = list(session.scalars(select(Franchise.id).where(Franchise.league_id == league.id, Franchise.active.is_(True)).order_by(Franchise.id)))
        decisions = []
        for team_id in team_ids:
            if should_cancel and should_cancel():
                raise DomainError('Optional AI management cancelled at a franchise boundary; completed decisions are saved')
            with self.factory() as session:
                league = session.get(League, league_id)
                operation = self.operation(session, league)
                gm = session.scalar(select(GeneralManager).where(GeneralManager.current_franchise_id == team_id, GeneralManager.job_status == 'active'))
                tenure = session.scalar(select(GeneralManagerTenure).where(GeneralManagerTenure.franchise_id == team_id, GeneralManagerTenure.ended_at.is_(None)))
                if gm is None or tenure is None or tenure.gm_id != gm.id:
                    raise DomainError('Optional AI strategy requires consistent active GM appointments')
                gm_id, tenure_id = gm.id, tenure.id
                previous = operation.result.get('ai_strategy_progress', {}).get(str(team_id))
                if previous and previous.get('gm_id') == gm_id and (previous.get('source') == 'ai' or previous.get('request_key') == str(request_key)):
                    decisions.append(previous)
                    continue
                fallback_strategy = gm_agent(session, team_id).evaluate_team(team_id).strategy
                child_key = uuid5(request_key, f'gm-strategy:{league_id}:{season}:{team_id}:{gm_id}:0')
                usage = session.scalar(select(AIUsageRecord).where(AIUsageRecord.request_key == str(child_key)))
                cached = {'usage_id': usage.id, 'content': usage.result} if usage and usage.status == 'complete' else None
                prior_status = usage.status if usage else None
                usage_id = usage.id if usage else None
            source, reason, strategy = 'deterministic_fallback', 'The optional strategy request was unavailable; retained the deterministic decision.', fallback_strategy
            try:
                if prior_status and prior_status != 'complete':
                    raise DomainError('The previous bounded attempt failed or was interrupted')
                generated = cached or self.ai.generate(league_id, AIRequest(purpose='gm_strategy', franchise_id=team_id, request_key=child_key, notes='Select the offseason management strategy. The commissioner explicitly enabled AI strategy decisions for this run.'))
                content = AIContent.model_validate(generated['content'])
                proposal = content.strategy_decision
                if proposal is None or proposal.franchise_id != team_id:
                    raise DomainError('The provider proposal did not identify the requested franchise')
                source, strategy, reason, usage_id = 'ai', proposal.strategy, proposal.rationale, generated['usage_id']
            except (DomainError, ValidationError, KeyError, TypeError):
                # Provider exceptions and credentials never enter public progress.
                # OptionalAIService normally owns its usage row. Missing config
                # or budget rejection occurs before reservation, so log an
                # explicit zero-cost failed attempt here for complete provenance.
                with self.factory() as session, write_transaction(session):
                    usage = session.scalar(select(AIUsageRecord).where(AIUsageRecord.request_key == str(child_key)))
                    if usage is None:
                        usage = AIUsageRecord(league_id=league_id, season=season, purpose='gm_strategy', model=self.settings.ai_model or 'unconfigured', request_key=str(child_key), reserved_tokens=0, status='failed')
                        session.add(usage)
                        session.flush()
                    elif usage.status == 'pending':
                        usage.status = 'failed'
                    usage_id = usage.id
            with self.factory() as session, write_transaction(session):
                league = session.get(League, league_id)
                operation = self.operation(session, league)
                gm = session.get(GeneralManager, gm_id)
                tenure = session.get(GeneralManagerTenure, tenure_id)
                if league.current_season != season or gm.current_franchise_id != team_id or gm.job_status != 'active' or tenure.ended_at is not None or tenure.gm_id != gm.id:
                    raise DomainError('The executive appointment or season changed while awaiting the provider; refresh before retrying')
                profile = session.get(GeneralManagerPrivateProfile, gm.id)
                if profile is None:
                    profile = GeneralManagerPrivateProfile(gm_id=gm.id, preferences={})
                    session.add(profile)
                public = {'franchise_id': team_id, 'gm_id': gm.id, 'strategy': strategy, 'rationale': reason, 'source': source, 'usage_id': usage_id, 'request_key': str(request_key)}
                profile.preferences = profile.preferences | {'contextual_strategy': {'season': season, 'franchise_id': team_id, 'strategy': strategy, 'source': source, 'usage_id': usage_id}}
                progress = operation.result.get('ai_strategy_progress', {}) | {str(team_id): public}
                operation.result = operation.result | {'ai_strategy_progress': progress}
                record_activity(session, 'gm_ai_strategy_applied' if source == 'ai' else 'gm_ai_strategy_fallback', f'{gm.character_name} selected {strategy}. {reason}'[:600], league=league, franchise_id=team_id, gm_id=gm.id)
                decisions.append(public)
        with self.factory() as session, write_transaction(session):
            league = session.get(League, league_id)
            operation = self.operation(session, league)
            summary = {'ai_strategies_applied': sum(item['source'] == 'ai' for item in decisions), 'deterministic_fallbacks': sum(item['source'] != 'ai' for item in decisions), 'decisions': decisions}
            operation.result = operation.result | {'ai_strategy_complete': True, 'ai_strategy_request_key': str(request_key), 'ai_strategy_summary': summary}
        return summary
