from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class OffseasonJobRequest(BaseModel):
    expected_season: int = Field(ge=1)
    request_key: UUID
    seed: int = Field(default=42, ge=0, lt=2**63)
    generation_mode: Literal["reviewed", "ai"] = "reviewed"
    ai_strategy: bool = False


class PhaseJobRequest(BaseModel):
    expected_season: int = Field(ge=1)
    request_key: UUID
    seed: int = Field(default=42, ge=0, lt=2**63)


class GenerationJobRequest(BaseModel):
    expected_season: int = Field(ge=1)
    request_key: UUID
    notes: str = Field(default="", max_length=1000)


class JobConfiguration(BaseModel):
    seed: int | None = None
    generation_mode: Literal["reviewed", "ai"] | None = None
    ai_strategy: bool = False


class JobOut(BaseModel):
    id: int
    league_id: int
    season: int
    kind: str
    status: str
    stage: str
    stages: list[str]
    completed_stages: int
    total_stages: int
    progress: float
    result: dict
    error: str | None
    cancel_requested: bool
    can_resume: bool
    can_cancel: bool
    created_at: datetime
    updated_at: datetime
    configuration: JobConfiguration = Field(default_factory=JobConfiguration)
