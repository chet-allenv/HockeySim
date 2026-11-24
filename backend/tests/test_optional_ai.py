from uuid import uuid4

from pydantic import SecretStr

from app.schemas.ai import AIContent
from app.services.optional_ai import ProviderResult
from conftest import gm_payload


class FakeProvider:
    def __init__(self):
        self.calls = 0
        self.contexts = []

    def generate(self, instructions, context, settings):
        self.calls += 1
        self.contexts.append(context)
        return ProviderResult(AIContent(title="Synthetic strategy draft", body="This synthetic test draft uses public franchise context.", facts=[], source_game_ids=[], proposed_characters=[]), 30, 50)


def test_unconfigured_ai_never_reserves_usage_or_calls_provider(client, league):
    provider = FakeProvider()
    client.app.state.ai_provider = provider
    response = client.post(f"/api/v1/leagues/{league['id']}/ai/requests", json={"purpose": "season_recap", "request_key": str(uuid4())})
    assert response.status_code == 503
    assert provider.calls == 0
    assert client.get(f"/api/v1/leagues/{league['id']}/ai/usage").json() == []


def test_structured_ai_is_idempotent_bounded_and_requires_story_review(client, league, franchise):
    provider = FakeProvider()
    client.app.state.ai_provider = provider
    client.app.state.settings.openai_api_key = SecretStr("test-key-not-real")
    client.app.state.settings.ai_model = "synthetic-test-model"
    client.app.state.settings.ai_daily_call_limit = 1
    payload = {"purpose": "strategy_explanation", "request_key": str(uuid4()), "franchise_id": franchise["id"]}
    prefix = f"/api/v1/leagues/{league['id']}"
    response = client.post(f"{prefix}/ai/requests", json=payload)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "draft"
    assert provider.calls == 1
    assert "test-key-not-real" not in response.text
    assert "test-key-not-real" not in provider.contexts[0]
    assert client.post(f"{prefix}/ai/requests", json=payload).status_code == 200
    assert provider.calls == 1
    assert client.post(f"{prefix}/ai/requests", json=payload | {"request_key": str(uuid4())}).status_code == 429
    assert client.get(f"{prefix}/stories").json() == []
    usage_id = response.json()["usage_id"]
    approval = client.post(f"{prefix}/ai/requests/{usage_id}/approve-story", json={"title": "Reviewed title", "body": "Commissioner-reviewed local text.", "facts_reviewed": True})
    assert approval.status_code == 200, approval.text
    assert len(client.get(f"{prefix}/stories").json()) == 1
