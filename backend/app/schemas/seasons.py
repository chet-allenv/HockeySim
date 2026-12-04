from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.schemas import Schema


class RulesSubmission(Schema):
    proposal: dict


class RulesApproval(Schema):
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    franchises_reviewed: Literal[True]
    characters_reviewed: Literal[True]
    ratings_reviewed: Literal[True]
    test_season_reviewed: Literal[True]


class RulesOut(Schema):
    id: int
    league_id: int
    version: int
    proposal: dict
    fingerprint: str
    status: str
    calibration_report: dict | None
    created_at: datetime
    approved_at: datetime | None


class RunPhase(Schema):
    expected_season: int = Field(ge=1)
    request_key: UUID
    seed: int = Field(default=42, ge=0, lt=2**63)


class CalendarAdvance(Schema):
    expected_season: int = Field(ge=1)
    request_key: UUID
    seed: int = Field(default=42, ge=0, lt=2**63)
    through_date: date
    expected_schedule_round: int | None = Field(default=None, ge=1)


class OperationOut(Schema):
    id: int
    league_id: int
    season: int
    action: str
    request_key: str
    status: str
    result: dict
    created_at: datetime


class SeasonOut(Schema):
    id: int
    league_id: int
    season: int
    rules_id: int
    random_seed: int
    engine_version: str
    status: str
    champion_franchise_id: int | None
    created_at: datetime


class GameOut(Schema):
    id: int
    competition: str
    game_number: int
    schedule_round: int
    scheduled_date: date | None = None
    series_id: int | None
    home_franchise_id: int
    away_franchise_id: int
    home_goals: int | None
    away_goals: int | None
    decision: str | None
    played_at: datetime | None


class SeriesGameOut(Schema):
    id: int
    game_number: int
    scheduled_date: date | None = None
    home_franchise_id: int
    away_franchise_id: int
    home_goals: int
    away_goals: int
    decision: str


class SeriesOut(Schema):
    id: int
    round_number: int
    series_number: int
    home_franchise_id: int
    away_franchise_id: int
    winner_franchise_id: int | None
    home_wins: int
    away_wins: int
    games: list[SeriesGameOut] = Field(default_factory=list)
