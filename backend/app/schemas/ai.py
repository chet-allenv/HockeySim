from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas import Color, Name, Position, Schema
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


class SuggestedFranchise(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    abbreviation: str = Field(pattern=r"^[A-Z0-9]{2,5}$")
    character_universe: Name
    description: str = Field(max_length=700)
    primary_color: Color
    secondary_color: Color
    rationale: str = Field(max_length=500)

    @model_validator(mode="after")
    def distinct_brand_colors(self):
        if self.primary_color.casefold() == self.secondary_color.casefold():
            raise ValueError("Franchise primary and secondary colors must differ")
        return self


class FoundingPlayer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    character_universe: Name
    primary_position: Position
    archetype: str = Field(min_length=1, max_length=80)
    overall_rating: int = Field(ge=1, le=99)
    potential_rating: int = Field(ge=1, le=99)
    attributes: list[SuggestedAttribute]
    goalie_attributes: list[SuggestedAttribute]
    assigned_position: Literal["C", "LW", "RW", "LD", "RD", "G", "B1", "B2", "B3"]
    secondary_positions: list[Literal["C", "LW", "RW", "LD", "RD", "G"]] = Field(max_length=5)

    @model_validator(mode="after")
    def valid_roster_player(self):
        if len(self.attributes) != 8 or {item.attribute for item in self.attributes} != set(SKATER_ATTRIBUTES):
            raise ValueError("A founding player needs all eight skater attributes")
        expected_goalie = set(GOALIE_ATTRIBUTES) if self.primary_position == "G" else set()
        if {item.attribute for item in self.goalie_attributes} != expected_goalie or len(self.goalie_attributes) != len(expected_goalie):
            raise ValueError("Goalie attributes must match a founding player's position")
        if self.assigned_position in ("C", "LW", "RW", "LD", "RD", "G") and self.assigned_position not in (self.primary_position, *self.secondary_positions):
            raise ValueError("A starting position must match the player's primary or secondary position")
        if len(set(self.secondary_positions)) != len(self.secondary_positions) or self.primary_position in self.secondary_positions:
            raise ValueError("Secondary positions must be distinct and different from the primary position")
        return self


class SuggestedGMAttributes(BaseModel):
    model_config = ConfigDict(extra="forbid")
    trading: int = Field(ge=1, le=99)
    drafting: int = Field(ge=1, le=99)
    player_development: int = Field(ge=1, le=99)
    negotiation: int = Field(ge=1, le=99)
    analytics: int = Field(ge=1, le=99)
    leadership: int = Field(ge=1, le=99)
    risk_management: int = Field(ge=1, le=99)


class SuggestedFoundingGM(BaseModel):
    model_config = ConfigDict(extra="forbid")
    character_name: Name
    character_universe: Name
    archetype: str = Field(min_length=1, max_length=80)
    attributes: SuggestedGMAttributes
    rationale: str = Field(max_length=1000)


class FoundingFranchisePackage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    franchise_id: int = Field(gt=0)
    general_manager: SuggestedFoundingGM
    players: list[FoundingPlayer] = Field(min_length=9, max_length=9)

    @model_validator(mode="after")
    def complete_roster(self):
        required = {"C", "LW", "RW", "LD", "RD", "G", "B1", "B2", "B3"}
        if {player.assigned_position for player in self.players} != required:
            raise ValueError("A founding roster must fill all six starting positions and three bench slots exactly once")
        keys = [(player.name.casefold(), player.character_universe.casefold()) for player in self.players]
        if len(keys) != len(set(keys)):
            raise ValueError("A founding roster cannot repeat a character")
        return self


class FranchiseDraftClass(BaseModel):
    model_config = ConfigDict(extra="forbid")
    franchise_id: int = Field(gt=0)
    prospects: list[SuggestedCharacter] = Field(min_length=3, max_length=3)

    @model_validator(mode="after")
    def distinct_prospects(self):
        identities = [(item.name.casefold(), item.character_universe.casefold()) for item in self.prospects]
        if len(set(identities)) != 3:
            raise ValueError("Each franchise draft class must contain three distinct characters")
        return self


GMStrategy = Literal['balanced', 'win-now', 'rebuild', 'retool', 'prospect accumulation', 'veteran preference', 'defense-first', 'offense-first', 'goaltending emphasis', 'opportunistic', 'loyal', 'risk-averse', 'aggressive']


class StrategyDecision(BaseModel):
    model_config = ConfigDict(extra='forbid')
    franchise_id: int = Field(gt=0)
    strategy: GMStrategy
    rationale: str = Field(min_length=1, max_length=600)


class AIContent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=6000)
    facts: list[str] = Field(max_length=12)
    source_game_ids: list[int] = Field(max_length=10)
    proposed_characters: list[SuggestedCharacter] = Field(max_length=3)
    proposed_franchises: list[SuggestedFranchise] = Field(default_factory=list, max_length=3)
    founding_rosters: list[FoundingFranchisePackage] = Field(default_factory=list, max_length=16)
    draft_classes: list[FranchiseDraftClass] = Field(default_factory=list, max_length=16)
    strategy_decision: StrategyDecision | None = None


class AIRequest(Schema):
    purpose: Literal["season_recap", "hockey_news", "gm_dialogue", "strategy_explanation", "character_scouting", "draft_prospects", "franchise_ideas", "founding_rosters", "draft_classes", "gm_strategy"]
    request_key: UUID
    franchise_id: int | None = Field(default=None, gt=0)
    notes: str = Field(default="", max_length=1000)


class StoryApproval(Schema):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=6000)
    facts_reviewed: Literal[True]
