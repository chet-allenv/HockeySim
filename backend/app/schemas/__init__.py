from datetime import date, datetime, timezone
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Rating = Annotated[int, Field(ge=1, le=99, strict=True)]
Position = Literal["C", "LW", "RW", "LD", "RD", "G"]
Slot = Literal["C", "LW", "RW", "LD", "RD", "G", "B1", "B2", "B3"]
Color = Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")]


class Schema(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid", str_strip_whitespace=True)


class LeagueCreate(Schema):
    name: Name
    current_season: int = Field(default=1, ge=1)


class LeagueOut(LeagueCreate):
    id: int
    current_phase: str
    current_date: date
    created_at: datetime
    updated_at: datetime


class ImageFields(Schema):
    portrait_path: str | None = Field(default=None, max_length=500)
    portrait_source: str | None = Field(default=None, max_length=300)
    portrait_license: str | None = Field(default=None, max_length=300)

    @field_validator("portrait_path")
    @classmethod
    def safe_image(cls, value):
        if value and not (value.startswith("https://") or value.startswith("http://") or (value.startswith("/portraits/") and ".." not in value)):
            raise ValueError("Use an approved HTTP(S) URL or a /portraits/ asset path")
        return value

    @model_validator(mode="after")
    def attribution(self):
        if self.portrait_path and (not self.portrait_source or not self.portrait_license):
            raise ValueError("Portraits require source and license metadata")
        return self


class FranchiseCreate(Schema):
    league_id: int = Field(gt=0)
    name: Name
    abbreviation: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Z0-9]{2,5}$")]
    conference: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)] | None = None
    character_universe: Name
    description: str = Field(default="", max_length=3000)
    logo_path: str | None = Field(default=None, max_length=500)
    primary_color: Color = "#173B45"
    secondary_color: Color = "#E5B65A"
    founding_season: int = Field(default=1, ge=1)
    active: bool = True

    @field_validator("conference", mode="before")
    @classmethod
    def unassigned_conference(cls, value):
        return None if value == "" else value

    @field_validator("logo_path")
    @classmethod
    def safe_logo(cls, value):
        return ImageFields.safe_image(value)


class FranchisePatch(Schema):
    name: Name | None = None
    abbreviation: Annotated[str, StringConstraints(pattern=r"^[A-Z0-9]{2,5}$")] | None = None
    conference: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)] | None = None
    description: str | None = Field(default=None, max_length=3000)
    logo_path: str | None = Field(default=None, max_length=500)
    primary_color: Color | None = None
    secondary_color: Color | None = None
    active: bool | None = None

    _logo = field_validator("logo_path")(FranchiseCreate.safe_logo.__func__)


class FranchiseOut(FranchiseCreate):
    id: int
    roster_count: int
    general_manager_id: int | None
    general_manager_name: str | None


class Attributes(Schema):
    season: int = Field(default=1, ge=1)
    skating: Rating
    shooting: Rating
    passing: Rating
    defense: Rating
    physicality: Rating
    hockey_iq: Rating
    stamina: Rating
    discipline: Rating


class AttributesOut(Attributes):
    overall_rating: Rating
    potential_rating: Rating
    morale: Rating
    consistency: Rating
    injury_proneness: Rating


class GoalieRatings(Schema):
    season: int = Field(default=1, ge=1)
    reflexes: Rating
    positioning: Rating
    glove: Rating
    blocking: Rating
    rebound_control: Rating
    movement: Rating
    hockey_iq: Rating
    stamina: Rating


class PlayerCreate(ImageFields):
    name: Name
    character_universe: Name
    primary_position: Position
    secondary_positions: list[Position] = Field(default_factory=list, max_length=5)
    archetype: Annotated[str, StringConstraints(min_length=1, max_length=80)] = "Balanced"
    overall_rating: Rating
    potential_rating: Rating
    league_experience: int = Field(default=0, ge=0)
    career_status: Literal["active", "retired"] = "active"
    morale: Rating = 50
    consistency: Rating = 50
    injury_proneness: Rating = 50
    attributes: Attributes
    goalie_attributes: GoalieRatings | None = None
    franchise_id: int | None = Field(default=None, gt=0)
    assigned_position: Slot | None = None

    @model_validator(mode="after")
    def valid_assignment(self):
        if (self.franchise_id is None) != (self.assigned_position is None):
            raise ValueError("Franchise and roster slot must be provided together")
        if self.primary_position == "G" and self.goalie_attributes is None:
            raise ValueError("Goalies require goalie attributes")
        if self.goalie_attributes and self.goalie_attributes.season != self.attributes.season:
            raise ValueError("Goalie and skater attributes must use the same season")
        if len(set(self.secondary_positions)) != len(self.secondary_positions) or self.primary_position in self.secondary_positions:
            raise ValueError("Secondary positions must be distinct from each other and the primary position")
        return self


class PlayerPatch(ImageFields):
    archetype: Annotated[str, StringConstraints(min_length=1, max_length=80)] | None = None
    career_status: Literal["active", "retired"] | None = None


class RosterOut(Schema):
    id: int
    player_id: int
    franchise_id: int
    season: int
    start_date: date
    end_date: date | None
    roster_status: str
    assigned_position: str
    injured_reserve: bool = False
    injury_replacement: bool = False


class PlayerOut(ImageFields):
    id: int
    name: str
    character_universe: str
    primary_position: str
    secondary_positions: list[str]
    archetype: str
    overall_rating: int
    potential_rating: int
    league_experience: int
    career_status: str
    morale: int
    consistency: int
    injury_proneness: int
    created_at: datetime
    attributes: list[AttributesOut]
    goalie_attributes: list[GoalieRatings]
    current_franchise_id: int | None
    current_franchise_name: str | None


class RosterAssignment(Schema):
    expected_membership_id: int | None = Field(..., gt=0)
    franchise_id: int | None = Field(..., gt=0)
    assigned_position: Slot | None = None

    @model_validator(mode="after")
    def target_slot(self):
        if (self.franchise_id is None) != (self.assigned_position is None):
            raise ValueError("Supply a franchise and slot together, or null for both to release")
        return self


class AssignmentResult(Schema):
    membership: RosterOut | None
    changed: bool


class LineupEntry(Schema):
    player_id: int = Field(gt=0)
    membership_id: int = Field(gt=0)
    assigned_position: Slot


class LineupUpdate(Schema):
    assignments: list[LineupEntry] = Field(max_length=9)

    @model_validator(mode="after")
    def unique_players_and_slots(self):
        if len({a.player_id for a in self.assignments}) != len(self.assignments):
            raise ValueError("Each rostered player must appear exactly once")
        if len({a.assigned_position for a in self.assignments}) != len(self.assignments):
            raise ValueError("Each lineup slot can hold only one player")
        return self


class GMAttributes(Schema):
    trading: Rating
    drafting: Rating
    player_development: Rating
    negotiation: Rating
    analytics: Rating
    leadership: Rating
    risk_management: Rating


class GMCreate(Schema):
    character_name: Name
    character_universe: Name
    current_franchise_id: int | None = Field(default=None, gt=0)
    former_player_id: int | None = Field(default=None, gt=0)
    executive_experience: int = Field(default=0, ge=0)
    archetype: Annotated[str, StringConstraints(min_length=1, max_length=80)] = "Balanced"
    attributes: GMAttributes


class GMOut(GMCreate):
    id: int
    job_status: str


class GMTenureOut(Schema):
    id: int
    gm_id: int
    franchise_id: int
    started_season: int
    ended_season: int | None
    contracted_through_season: int | None = None
    started_at: datetime
    ended_at: datetime | None
    end_reason: Literal["dismissed", "replaced"] | None
    record_source: Literal["commissioner", "migration_snapshot"]

    @field_validator("started_at", "ended_at")
    @classmethod
    def utc_timestamps(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class GMAppointment(Schema):
    gm_id: int | None = Field(..., gt=0)
    expected_tenure_id: int | None = Field(..., gt=0)


class GMAppointmentResult(Schema):
    tenure: GMTenureOut | None
    changed: bool


class ActivityOut(Schema):
    id: int
    league_id: int | None
    franchise_id: int | None
    player_id: int | None
    gm_id: int | None
    season: int | None
    event_date: date | None
    event_type: str
    summary: str
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def utc_timestamp(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class ValidationIssue(Schema):
    code: str
    message: str
    franchise_id: int | None = None


class ValidationReport(Schema):
    league_id: int
    ready: bool
    issues: list[ValidationIssue]
