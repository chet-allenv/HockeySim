from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from app.schemas import PlayerCreate, Schema, Slot


class ProspectCreate(Schema):
    eligible_franchise_id: int = Field(gt=0)
    profile: PlayerCreate


class ProspectApproval(Schema):
    eligibility_confirmed: Literal[True]
    ratings_confirmed: Literal[True]
    notes: str = Field(min_length=1, max_length=1000)


class DraftPickRequest(Schema):
    prospect_id: int = Field(gt=0)
    expected_selection_number: int = Field(ge=1, le=16)
    assigned_position: Slot


class DevelopmentApproval(Schema):
    retire: bool


class DevelopmentBatchEntry(Schema):
    review_id: int = Field(gt=0)
    retire: bool


class DevelopmentBatch(Schema):
    reviews: list[DevelopmentBatchEntry] = Field(min_length=1, max_length=10000)

    @model_validator(mode="after")
    def unique_reviews(self):
        if len({review.review_id for review in self.reviews}) != len(self.reviews):
            raise ValueError("Every review must appear once")
        return self


class FreeAgentSigning(Schema):
    player_id: int = Field(gt=0)
    franchise_id: int = Field(gt=0)
    assigned_position: Slot


class PlayerRelease(Schema):
    player_id: int = Field(gt=0)
    expected_membership_id: int = Field(gt=0)


class TradeCreate(Schema):
    offering_franchise_id: int = Field(gt=0)
    receiving_franchise_id: int = Field(gt=0)
    offered_player_ids: list[int] = Field(min_length=1, max_length=9)
    requested_player_ids: list[int] = Field(min_length=1, max_length=9)
    request_key: UUID
    parent_id: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def distinct_parties(self):
        if self.offering_franchise_id == self.receiving_franchise_id:
            raise ValueError("Trade partners must be different franchises")
        if len(set(self.offered_player_ids)) != len(self.offered_player_ids) or len(set(self.requested_player_ids)) != len(self.requested_player_ids) or set(self.offered_player_ids) & set(self.requested_player_ids):
            raise ValueError("Every traded player must appear exactly once")
        return self


class TradeOut(Schema):
    id: int
    league_id: int
    season: int
    offering_franchise_id: int
    receiving_franchise_id: int
    offered_player_ids: list[int]
    requested_player_ids: list[int]
    parent_id: int | None
    status: str
    public_reasoning: str
    request_key: str
    created_at: datetime
    completed_at: datetime | None
