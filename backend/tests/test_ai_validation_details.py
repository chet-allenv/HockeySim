"""Validation diagnostics must show schema paths without echoing AI content."""
import pytest
from pydantic import ValidationError
import json
from pydantic import SecretStr

from app.schemas.ai import AIContent
from app.core.config import Settings
from app.services.optional_ai import OptionalAIService
from app.services.optional_ai import ChatGPTPlanProvider


def test_validation_detail_includes_field_path_but_never_generated_input():
    with pytest.raises(ValidationError) as caught:
        AIContent.model_validate({
            "title": "Proposal",
            "body": "For review.",
            "facts": [],
            "source_game_ids": [],
            "proposed_characters": [{
                "name": "PRIVATE_GENERATED_NAME",
                "character_universe": "Wizarding World",
                "primary_position": "C",
                "archetype": "Playmaker",
                "overall_rating": 75,
                "potential_rating": 82,
                "attributes": [],
                "goalie_attributes": [],
                "rationale": "Synthetic test.",
            }],
        })

    detail = OptionalAIService._validation_detail(caught.value)
    assert "ValidationError:" in detail
    assert "proposed_characters.0" in detail
    assert "PRIVATE_GENERATED_NAME" not in detail
    assert len(detail) <= 300


def test_chatgpt_provider_retries_once_with_schema_paths_not_rejected_content(monkeypatch):
    from app.services import optional_ai

    requests = []
    class Response:
        def __init__(self, payload):
            self.payload = json.dumps(payload).encode("utf8")
        def __enter__(self):
            return self
        def __exit__(self, *_):
            return False
        def read(self):
            return self.payload

    def fake_urlopen(request, timeout):
        if request.full_url.endswith("/status"):
            return Response({"models": [{"slug": "gpt-6.2-sol"}]})
        body = json.loads(request.data)
        requests.append(body)
        if len(requests) == 1:
            return Response({"text": '{"title":"PRIVATE_REJECTED_RESPONSE"}'})
        return Response({"text": json.dumps({
            "title": "For review", "body": "Draft package.", "facts": [],
            "source_game_ids": [], "proposed_characters": [],
        })})

    monkeypatch.setattr(optional_ai, "urlopen", fake_urlopen)
    settings = Settings(
        chatgpt_runtime_url="http://127.0.0.1:8765",
        chatgpt_runtime_key=SecretStr("test-runtime-key-" + "x" * 32),
        ai_model="gpt-6.2-sol",
        _env_file=None,
    )
    result = ChatGPTPlanProvider().generate("Return AIContent JSON.", '{"purpose":"founding_rosters"}', settings)

    assert len(requests) == 2
    assert "STRUCTURE CORRECTION REQUIRED" in requests[1]["instructions"]
    assert "body" in requests[1]["instructions"]
    assert "PRIVATE_REJECTED_RESPONSE" not in requests[1]["instructions"]
    assert result.content.title == "For review"
    assert result.input_tokens > 0 and result.output_tokens > 0
