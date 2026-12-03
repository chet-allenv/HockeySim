"""Mocked providers only: successful franchise work must survive a failed peer."""
import json
from io import BytesIO
from urllib.error import HTTPError
from uuid import uuid4, uuid5

from pydantic import SecretStr
import pytest
from sqlalchemy import select

from app.models import AIUsageRecord, League, LeagueOperation, LeagueRulesVersion, Player
from app.core.config import Settings
from app.schemas.ai import AIContent, AIRequest, FranchiseDraftClass, SuggestedAttribute, SuggestedCharacter
from app.services.league import DomainError, identity
from app.services.optional_ai import INSTRUCTIONS, ChatGPTPlanProvider, OptionalAIService, ProviderResult
from app.simulation.policy import GOALIE_ATTRIBUTES, SKATER_ATTRIBUTES, RulesProposal


class RecoveringProvider:
    def __init__(self, failing_team):
        self.failing_team = failing_team
        self.calls = []
        self.contexts = []

    def generate(self, instructions, context, settings):
        context = json.loads(context)
        self.contexts.append(context)
        assert len(context["franchises"]) == 1
        team = context["franchises"][0]
        self.calls.append(team["id"])
        if team["id"] == self.failing_team and self.calls.count(team["id"]) == 1:
            raise TimeoutError("Synthetic provider outage")
        prospects = [SuggestedCharacter(
            name=f"Rookie {team['id']}-{number}", character_universe=team["character_universe"],
            primary_position="C", archetype="Playmaker", overall_rating=74, potential_rating=82,
            attributes=[SuggestedAttribute(attribute=attribute, value=74) for attribute in SKATER_ATTRIBUTES],
            goalie_attributes=[], rationale="Synthetic eligible candidate",
        ) for number in range(3)]
        return ProviderResult(AIContent(title="Synthetic draft class", body="For review.", facts=[], source_game_ids=[],
                                       proposed_characters=[], draft_classes=[FranchiseDraftClass(franchise_id=team["id"], prospects=prospects)]), 10, 20)


def prepare_draft(client, league):
    teams = []
    for number in range(16):
        response = client.post("/api/v1/franchises", json={"league_id": league["id"], "name": f"Recovery Club {number}",
            "abbreviation": f"R{number:02d}", "character_universe": f"Recovery Universe {number}", "conference": None})
        assert response.status_code == 201
        teams.append(response.json())
    with client.app.state.session_factory() as session:
        session.get(League, league["id"]).current_phase = "offseason"
        session.add(LeagueOperation(league_id=league["id"], season=1, action="offseason", request_key=str(uuid4()), result={"stage": "development_review"}))
        session.commit()
    client.app.state.settings.openai_api_key = SecretStr("synthetic-not-a-key")
    client.app.state.settings.ai_model = "synthetic-model"
    return teams


def test_failed_franchise_resumes_without_regenerating_successful_packages(client, league):
    teams = prepare_draft(client, league)
    provider = RecoveringProvider(teams[4]["id"])
    client.app.state.ai_provider = provider
    key = uuid4()
    payload = {"purpose": "draft_classes", "request_key": str(key)}
    prefix = f"/api/v1/leagues/{league['id']}"
    failed = client.post(f"{prefix}/ai/requests", json=payload)
    assert failed.status_code == 503
    assert "15/16" in failed.json()["error"]["message"]
    assert len(provider.calls) == 16
    assert provider.contexts[0]["unavailable_names"] == []
    assert provider.contexts[1]["unavailable_names"] == []  # Unrelated universes do not consume prompt space.
    history = client.get(f"{prefix}/ai/usage").json()
    parent_view = next(item for item in history if item["model"] == "coordinator")
    assert parent_view["status"] == "failed"
    assert parent_view["result"]["completed"] == 15
    with client.app.state.session_factory() as session:
        parent = session.scalar(select(AIUsageRecord).where(AIUsageRecord.request_key == str(key)))
        assert parent.status == "failed"
        assert parent.result["completed"] == 15
        assert parent.reserved_tokens == 0
    recovered = client.post(f"{prefix}/ai/requests", json=payload)
    assert recovered.status_code == 200, recovered.text
    assert len(recovered.json()["content"]["draft_classes"]) == 16
    assert len(provider.calls) == 17
    assert provider.calls.count(teams[4]["id"]) == 2
    assert client.post(f"{prefix}/ai/requests", json=payload).json() == recovered.json()
    assert len(provider.calls) == 17
    assert client.get(f"{prefix}/ai/status").json()["daily_calls"] == 17
    assert client.get("/api/v1/players").json() == []


def test_interrupted_pending_child_gets_new_attempt_and_completed_sibling_survives(client, league):
    teams = prepare_draft(client, league)
    provider = RecoveringProvider(-1)
    client.app.state.ai_provider = provider
    key = uuid4()
    child_key = uuid5(key, f"draft_classes:{teams[0]['id']}:0")
    with client.app.state.session_factory() as session:
        session.add(AIUsageRecord(league_id=league["id"], season=1, purpose="draft_classes", model="synthetic-model",
                                 status="pending", request_key=str(child_key), reserved_tokens=100))
        session.commit()
    response = client.post(f"/api/v1/leagues/{league['id']}/ai/requests", json={"purpose": "draft_classes", "request_key": str(key)})
    assert response.status_code == 200, response.text
    with client.app.state.session_factory() as session:
        interrupted = session.scalar(select(AIUsageRecord).where(AIUsageRecord.request_key == str(child_key)))
        assert interrupted.status == "failed"
        retry_key = uuid5(key, f"draft_classes:{teams[0]['id']}:1")
        assert session.scalar(select(AIUsageRecord).where(AIUsageRecord.request_key == str(retry_key))).status == "complete"
    assert len(provider.calls) == 16


def test_generation_cancels_between_franchises_and_explicit_resume_reuses_success(client, league):
    teams = prepare_draft(client, league)
    provider = RecoveringProvider(-1)
    service = OptionalAIService(client.app.state.session_factory, client.app.state.settings, provider)
    request = AIRequest(purpose="draft_classes", request_key=uuid4())
    with pytest.raises(DomainError, match="cancelled at a franchise boundary"):
        service.generate(league["id"], request, should_cancel=lambda: len(provider.calls) >= 1)
    assert provider.calls == [teams[0]["id"]]
    with service.factory() as session:
        parent = session.scalar(select(AIUsageRecord).where(AIUsageRecord.request_key == str(request.request_key)))
        assert parent.status == "failed"
        assert parent.result["completed"] == 1
        assert parent.result["cancelled_at_boundary"] is True
        parent_id = parent.id
    # No work resumes until another explicit invocation of the same request.
    result = service.generate(league["id"], request)
    assert result["usage_id"] == parent_id
    assert len(result["content"]["draft_classes"]) == 16
    assert provider.calls == [team["id"] for team in teams]


def test_large_universe_identity_registry_is_bounded_without_weakening_backend_exclusions(client, league):
    teams = prepare_draft(client, league)
    universe = f"Recovery Universe 0"
    with client.app.state.session_factory() as session:
        for number in range(260):
            name = f"Long Canonical Character {number:03d} " + ("x" * 76)
            session.add(Player(
                identity_key=identity(name, universe),
                name=name, character_universe=universe, primary_position="C",
                overall_rating=76, potential_rating=84,
            ))
        session.commit()
        service = OptionalAIService(client.app.state.session_factory, client.app.state.settings, RecoveringProvider(-1))
        request = AIRequest(purpose="draft_classes", request_key=uuid4(), franchise_id=teams[0]["id"])
        context, _, _ = service.context(session, session.get(League, league["id"]), request)
        data = json.loads(context)
        assert len((context + INSTRUCTIONS).encode("utf8")) <= 12000
        assert 0 < data["identity_exclusions"]["omitted"]
        assert data["identity_exclusions"]["included"] == len(data["unavailable_names"])
        assert data["identity_exclusions"]["total"] == 260


@pytest.mark.parametrize("url", ["https://example.com", "http://127.0.0.1.evil.example:8765", "http://user:secret@localhost:8765", "http://127.0.0.1:8765/path", "http://localhost:8765?token=secret", "http://localhost:8765/#fragment", "file:///localhost", "http://localhost:0"])
def test_runtime_bridge_key_cannot_be_sent_to_remote_or_ambiguous_url(url):
    with pytest.raises(ValueError):
        Settings(chatgpt_runtime_url=url, _env_file=None)


@pytest.mark.parametrize("url", ["http://127.0.0.1:8765", "http://localhost:8765/", "http://[::1]:8765"])
def test_explicit_loopback_runtime_origins_are_valid(url):
    assert Settings(chatgpt_runtime_url=url, _env_file=None).chatgpt_runtime_url == url.rstrip("/")


def test_runtime_error_payload_never_exposes_arbitrary_provider_text():
    error = HTTPError("http://localhost:8765/generate", 503, "Synthetic secret bearer-token", {}, BytesIO(b'{"error":"secret-provider-body sk-very-secret"}'))
    detail = ChatGPTPlanProvider._read_runtime_error(error)
    assert "secret" not in detail
    assert "HTTP 503" in detail


@pytest.mark.parametrize("position,expected,approved", [("C", 75, False), ("G", 61, False), ("C", 90, True)])
def test_generated_overall_uses_python_position_weights(client, league, franchise, position, expected, approved):
    if approved:
        policy = RulesProposal()
        policy.weights["C"] = {key: int(key == "shooting") for key in SKATER_ATTRIBUTES}
        with client.app.state.session_factory() as session:
            session.add(LeagueRulesVersion(league_id=league["id"], version=1, proposal=policy.payload(), fingerprint=policy.fingerprint(), status="approved"))
            session.commit()
    proposed = SuggestedCharacter(name="Synthetic rated character", character_universe=franchise["character_universe"],
        primary_position=position, archetype="Balanced", overall_rating=99, potential_rating=99,
        attributes=[SuggestedAttribute(attribute=attribute, value=90 if approved and attribute == "shooting" else 75) for attribute in SKATER_ATTRIBUTES],
        goalie_attributes=[SuggestedAttribute(attribute=attribute, value=61) for attribute in GOALIE_ATTRIBUTES] if position == "G" else [],
        rationale="Provider OVR is deliberately inconsistent with its attributes.")
    class RatingsProvider:
        def generate(self, instructions, context, settings):
            return ProviderResult(AIContent(title="Ratings proposal", body="For review.", facts=[], source_game_ids=[], proposed_characters=[proposed]), 11, 22)
    client.app.state.ai_provider = RatingsProvider()
    client.app.state.settings.openai_api_key = SecretStr("synthetic-not-a-key")
    client.app.state.settings.ai_model = "synthetic-model"
    response = client.post(f"/api/v1/leagues/{league['id']}/ai/requests", json={"purpose": "character_scouting", "franchise_id": franchise["id"], "request_key": str(uuid4())})
    assert response.status_code == 200, response.text
    assert response.json()["content"]["proposed_characters"][0]["overall_rating"] == expected
    # Keep provider object and token/model provenance intact.
    assert proposed.overall_rating == 99
    usage = client.get(f"/api/v1/leagues/{league['id']}/ai/usage").json()[0]
    assert (usage["model"], usage["input_tokens"], usage["output_tokens"]) == ("synthetic-model", 11, 22)
