from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas import Position, Schema
from app.simulation.policy import GOALIE_ATTRIBUTES, SKATER_ATTRIBUTES


class SuggestedAttribute(BaseModel):
    model_config = ConfigDict(extra="forbid")
    attribute: str
    value: int = Field(ge=1, le=99)


class SuggestedCharacter(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    character_universe: str = Field(min_length=1, max_length=120)
    primary_position: Position
    archetype: str = Field(min_length=1, max_length=80)
    overall_rating: int = Field(ge=1, le=99)
    potential_rating: int = Field(ge=1, le=99)
    attributes: list[SuggestedAttribute]
    goalie_attributes: list[SuggestedAttribute]
    rationale: str = Field(max_length=1000)

    @model_validator(mode="after")
    def required_attributes(self):
        if len(self.attributes) != 8 or {item.attribute for item in self.attributes} != set(SKATER_ATTRIBUTES):
            raise ValueError("A suggested player needs all eight skater attributes")
        expected = set(GOALIE_ATTRIBUTES) if self.primary_position == "G" else set()
        if {item.attribute for item in self.goalie_attributes} != expected or len(self.goalie_attributes) != len(expected):
            raise ValueError("Goalie attribute suggestions must match the proposed position")
        return self


class AIContent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=6000)
    facts: list[str] = Field(max_length=12)
    source_game_ids: list[int] = Field(max_length=10)
    proposed_characters: list[SuggestedCharacter] = Field(max_length=3)


class AIRequest(Schema):
    purpose: Literal["season_recap", "hockey_news", "gm_dialogue", "strategy_explanation", "character_scouting", "draft_prospects"]
    request_key: UUID
    franchise_id: int | None = Field(default=None, gt=0)
    notes: str = Field(default="", max_length=1000)


class StoryApproval(Schema):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=6000)
    facts_reviewed: Literal[True]
