import json
from uuid import uuid4, uuid5

import pytest
from pydantic import SecretStr, ValidationError
from sqlalchemy import func, select, text

from app.models import AIUsageRecord, CommissionerActivity, GeneralManagerPrivateProfile, LeagueOperation
from app.schemas.ai import AIContent, AIRequest, StrategyDecision
from app.services.ai_management import AIManagementService
from app.services.league import DomainError
from app.services.optional_ai import ProviderResult
from app.services.trades import gm_agent
from conftest import player_payload
from test_gm_careers import employment_league


class StrategyProvider:
    def __init__(self, factory, strategy='prospect accumulation', fail=False, wrong_team=False):
        self.factory, self.strategy, self.fail, self.wrong_team = factory, strategy, fail, wrong_team
        self.calls, self.contexts = 0, []

    def generate(self, instructions, context, settings):
        # Acquiring the SQLite write lock inside the provider proves no external
        # request is awaited while the calling service holds a write transaction.
        with self.factory() as session:
            session.execute(text('BEGIN IMMEDIATE'))
            session.rollback()
        self.calls += 1
        self.contexts.append(context)
        if self.fail:
            raise TimeoutError('secret-provider-detail')
        scope = json.loads(context)
        return ProviderResult({'title': 'Management proposal', 'body': 'Build the next core from the supplied public roster.', 'facts': [], 'source_game_ids': [], 'proposed_characters': [], 'strategy_decision': {'franchise_id': scope['franchise']['id'] + int(self.wrong_team), 'strategy': self.strategy, 'rationale': 'The roster has developmental runway; prioritize prospects.'}}, 20, 40)


def configured(client):
    return client.app.state.settings.model_copy(update={'openai_api_key': SecretStr('mock-key'), 'ai_model': 'mock-model', 'chatgpt_runtime_key': None})


def test_explicit_ai_strategy_changes_actual_gm_choices_and_is_private_and_idempotent(client, league):
    teams = employment_league(client, league, candidates=0)
    veteran = client.post('/api/v1/players', json=player_payload('Strategic Veteran', overall_rating=86, potential_rating=86, league_experience=7)).json()
    prospect = client.post('/api/v1/players', json=player_payload('Strategic Prospect', overall_rating=73, potential_rating=98)).json()
    with client.app.state.session_factory() as session:
        before = gm_agent(session, teams[0]['id']).choose_draft((veteran['id'], prospect['id']))
        assert before.prospect_id == veteran['id']
    provider = StrategyProvider(client.app.state.session_factory)
    service = AIManagementService(client.app.state.session_factory, configured(client), provider)
    key = uuid4()
    result = service.run(league['id'], key)
    assert result['ai_strategies_applied'] == 1 and result['deterministic_fallbacks'] == 0
    assert provider.calls == 1
    assert 'PRIVATE_CAREER_MARKER' not in provider.contexts[0]
    assert 'minimum_trade_ratio' not in provider.contexts[0]
    with client.app.state.session_factory() as session:
        agent = gm_agent(session, teams[0]['id'])
        assert agent.choose_draft((veteran['id'], prospect['id'])).prospect_id == prospect['id']
        context = session.get(GeneralManagerPrivateProfile, agent.gm_id).preferences['contextual_strategy']
        assert context['source'] == 'ai' and context['usage_id'] == result['decisions'][0]['usage_id']
        public = json.dumps(result) + ' '.join(session.scalars(select(CommissionerActivity.summary)))
        assert 'PRIVATE_CAREER_MARKER' not in public and 'minimum_trade_ratio' not in public
    assert service.run(league['id'], key) == result
    assert provider.calls == 1


@pytest.mark.parametrize('options', [{'fail': True}, {'strategy': 'invented strategy'}, {'wrong_team': True}])
def test_provider_failure_malformed_strategy_and_wrong_franchise_use_honest_fallback(client, league, options):
    teams = employment_league(client, league, candidates=0)
    provider = StrategyProvider(client.app.state.session_factory, **options)
    service = AIManagementService(client.app.state.session_factory, configured(client), provider)
    key = uuid4()
    result = service.run(league['id'], key)
    assert provider.calls == 1
    assert result['ai_strategies_applied'] == 0 and result['deterministic_fallbacks'] == 1
    assert result['decisions'][0]['source'] == 'deterministic_fallback'
    assert 'secret-provider-detail' not in json.dumps(result)
    with client.app.state.session_factory() as session:
        assert gm_agent(session, teams[0]['id']).evaluate_team(teams[0]['id']).strategy == 'balanced'
        usage = session.scalar(select(AIUsageRecord).where(AIUsageRecord.purpose == 'gm_strategy'))
        assert usage.status == 'failed'
    assert service.run(league['id'], key) == result
    assert provider.calls == 1


def test_missing_credentials_records_deterministic_fallback_without_calling_provider(client, league):
    employment_league(client, league, candidates=0)
    provider = StrategyProvider(client.app.state.session_factory)
    service = AIManagementService(client.app.state.session_factory, client.app.state.settings, provider)
    result = service.run(league['id'], uuid4())
    assert result['deterministic_fallbacks'] == 1 and provider.calls == 0
    with client.app.state.session_factory() as session:
        usage = session.scalar(select(AIUsageRecord).where(AIUsageRecord.purpose == 'gm_strategy'))
        assert usage.status == 'failed' and usage.reserved_tokens == 0


def test_cancelled_run_resumes_successful_teams_without_another_request(client, league):
    employment_league(client, league, teams=2, candidates=0)
    provider = StrategyProvider(client.app.state.session_factory)
    service = AIManagementService(client.app.state.session_factory, configured(client), provider)
    key = uuid4()
    with pytest.raises(DomainError, match='cancelled'):
        service.run(league['id'], key, should_cancel=lambda: provider.calls >= 1)
    assert provider.calls == 1
    result = service.run(league['id'], key)
    assert provider.calls == 2 and result['ai_strategies_applied'] == 2
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(AIUsageRecord).where(AIUsageRecord.purpose == 'gm_strategy')) == 2
        assert session.scalar(select(func.count()).select_from(CommissionerActivity).where(CommissionerActivity.event_type == 'gm_ai_strategy_applied')) == 2


def test_typed_strategy_rejects_unknown_decisions():
    with pytest.raises(ValidationError):
        StrategyDecision(franchise_id=1, strategy='fake', rationale='Not an approved engine strategy.')


def test_restart_after_provider_receipt_before_application_reuses_the_paid_result(client, league):
    teams = employment_league(client, league, candidates=0)
    provider = StrategyProvider(client.app.state.session_factory)
    service = AIManagementService(client.app.state.session_factory, configured(client), provider)
    key = uuid4()
    with client.app.state.session_factory() as session:
        gm = gm_agent(session, teams[0]['id'])
        child = uuid5(key, f"gm-strategy:{league['id']}:3:{teams[0]['id']}:{gm.gm_id}:0")
    receipt = service.ai.generate(league['id'], AIRequest(purpose='gm_strategy', franchise_id=teams[0]['id'], request_key=child))
    assert provider.calls == 1
    result = service.run(league['id'], key)
    assert provider.calls == 1
    assert result['decisions'][0]['usage_id'] == receipt['usage_id']
    assert result['ai_strategies_applied'] == 1
