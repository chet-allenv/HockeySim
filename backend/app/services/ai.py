"""Optional AI contract and unconfigured implementation; see optional_ai.py."""
from typing import Protocol
from pydantic import BaseModel, Field

from app.core.config import Settings


class NarrativeRequest(BaseModel):
    purpose: str = Field(max_length=80)
    prompt: str = Field(max_length=12000)
    max_output_tokens: int = Field(default=400, ge=1, le=2000)


class AIService(Protocol):
    @property
    def configured(self) -> bool: ...
    async def generate(self, request: NarrativeRequest) -> BaseModel: ...


class UnconfiguredAIService:
    configured = False

    async def generate(self, request: NarrativeRequest) -> BaseModel:
        raise RuntimeError("Optional AI generation is unconfigured")


def ai_status(settings: Settings) -> str:
    return "configured" if settings.openai_api_key and settings.openai_api_key.get_secret_value() and settings.ai_model else "unconfigured"
