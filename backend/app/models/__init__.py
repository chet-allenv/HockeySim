"""Typed persistent entities; historical rows use restrictive foreign keys."""
from datetime import date, datetime, timezone

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class League(Base):
    __tablename__ = "leagues"
    __table_args__ = (CheckConstraint("current_season >= 1"), CheckConstraint("current_phase IN ('setup','regular_season','playoffs','offseason')"))
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    current_season: Mapped[int] = mapped_column(default=1)
    current_phase: Mapped[str] = mapped_column(String(24), default="setup")
    current_date: Mapped[date] = mapped_column(Date, default=date(2000, 9, 1), server_default=text("'2000-09-01'"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Franchise(Base):
    __tablename__ = "franchises"
    __table_args__ = (UniqueConstraint("league_id", "name"), UniqueConstraint("league_id", "abbreviation"), CheckConstraint("founding_season >= 1"))
    id: Mapped[int] = mapped_column(primary_key=True)
    league_id: Mapped[int] = mapped_column(ForeignKey("leagues.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    abbreviation: Mapped[str] = mapped_column(String(5))
    conference: Mapped[str] = mapped_column(String(60))
    character_universe: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    logo_path: Mapped[str | None] = mapped_column(String(500))
    primary_color: Mapped[str] = mapped_column(String(7), default="#173B45")
    secondary_color: Mapped[str] = mapped_column(String(7), default="#E5B65A")
    founding_season: Mapped[int] = mapped_column(default=1)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Player(Base):
    __tablename__ = "players"
    __table_args__ = (
        UniqueConstraint("identity_key"),
        CheckConstraint("overall_rating BETWEEN 1 AND 99"), CheckConstraint("potential_rating BETWEEN 1 AND 99"),
        CheckConstraint("league_experience >= 0"),
        CheckConstraint("primary_position IN ('C','LW','RW','LD','RD','G')"),
        CheckConstraint("career_status IN ('active','retired')"),
        *[CheckConstraint(f"{field} BETWEEN 1 AND 99") for field in ("morale", "consistency", "injury_proneness")],
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    identity_key: Mapped[str] = mapped_column(String(300))
    name: Mapped[str] = mapped_column(String(120), index=True)
    character_universe: Mapped[str] = mapped_column(String(120), index=True)
    primary_position: Mapped[str] = mapped_column(String(2))
    secondary_positions: Mapped[list[str]] = mapped_column(JSON, default=list)
    archetype: Mapped[str] = mapped_column(String(80), default="Balanced")
    overall_rating: Mapped[int] = mapped_column(Integer)
    potential_rating: Mapped[int] = mapped_column(Integer)
    league_experience: Mapped[int] = mapped_column(default=0)
    career_status: Mapped[str] = mapped_column(String(16), default="active", index=True)
    morale: Mapped[int] = mapped_column(Integer, default=50, server_default=text("50"))
    consistency: Mapped[int] = mapped_column(Integer, default=50, server_default=text("50"))
    injury_proneness: Mapped[int] = mapped_column(Integer, default=50, server_default=text("50"))
    portrait_path: Mapped[str | None] = mapped_column(String(500))
    portrait_source: Mapped[str | None] = mapped_column(String(300))
    portrait_license: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    attributes: Mapped[list["PlayerAttributes"]] = relationship(lazy="selectin")
    goalie_attributes: Mapped[list["GoalieAttributes"]] = relationship(lazy="selectin")


class PlayerAttributes(Base):
    __tablename__ = "player_attributes"
    __table_args__ = (UniqueConstraint("player_id", "season"), CheckConstraint("season >= 1"), *[CheckConstraint(f"{field} BETWEEN 1 AND 99") for field in ("skating", "shooting", "passing", "defense", "physicality", "hockey_iq", "stamina", "discipline", "overall_rating", "potential_rating", "morale", "consistency", "injury_proneness")])
    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), index=True)
    season: Mapped[int] = mapped_column(Integer)
    skating: Mapped[int] = mapped_column(Integer)
    shooting: Mapped[int] = mapped_column(Integer)
    passing: Mapped[int] = mapped_column(Integer)
    defense: Mapped[int] = mapped_column(Integer)
    physicality: Mapped[int] = mapped_column(Integer)
    hockey_iq: Mapped[int] = mapped_column(Integer)
    stamina: Mapped[int] = mapped_column(Integer)
    discipline: Mapped[int] = mapped_column(Integer)
    overall_rating: Mapped[int] = mapped_column(Integer)
    potential_rating: Mapped[int] = mapped_column(Integer)

    morale: Mapped[int] = mapped_column(Integer, default=50, server_default=text("50"))
    consistency: Mapped[int] = mapped_column(Integer, default=50, server_default=text("50"))
    injury_proneness: Mapped[int] = mapped_column(Integer, default=50, server_default=text("50"))


class GoalieAttributes(Base):
    __tablename__ = "goalie_attributes"
    __table_args__ = (UniqueConstraint("player_id", "season"), CheckConstraint("season >= 1"), *[CheckConstraint(f"{field} BETWEEN 1 AND 99") for field in ("reflexes", "positioning", "glove", "blocking", "rebound_control", "movement", "hockey_iq", "stamina")])
    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), index=True)
    season: Mapped[int] = mapped_column(Integer)
    reflexes: Mapped[int] = mapped_column(Integer)
    positioning: Mapped[int] = mapped_column(Integer)
    glove: Mapped[int] = mapped_column(Integer)
    blocking: Mapped[int] = mapped_column(Integer)
    rebound_control: Mapped[int] = mapped_column(Integer)
    movement: Mapped[int] = mapped_column(Integer)
    hockey_iq: Mapped[int] = mapped_column(Integer)
    stamina: Mapped[int] = mapped_column(Integer)


class RosterMembership(Base):
    __tablename__ = "roster_memberships"
    __table_args__ = (
        CheckConstraint("season >= 1"), CheckConstraint("end_date IS NULL OR end_date >= start_date"),
        CheckConstraint("roster_status IN ('active','inactive')"),
        CheckConstraint("assigned_position IN ('C','LW','RW','LD','RD','G','B1','B2','B3')"),
        Index("uq_current_player", "player_id", unique=True, sqlite_where=text("end_date IS NULL")),
        Index("uq_current_slot", "franchise_id", "assigned_position", unique=True, sqlite_where=text("end_date IS NULL AND roster_status = 'active'")),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), index=True)
    franchise_id: Mapped[int] = mapped_column(ForeignKey("franchises.id"), index=True)
    season: Mapped[int] = mapped_column(Integer)
    start_date: Mapped[date] = mapped_column(Date, default=date(2000, 9, 1))
    end_date: Mapped[date | None] = mapped_column(Date)
    roster_status: Mapped[str] = mapped_column(String(16), default="active")
    assigned_position: Mapped[str] = mapped_column(String(2))
    injured_reserve: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("0"))
    injury_replacement: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("0"))


class GeneralManager(Base):
    __tablename__ = "general_managers"
    __table_args__ = (
        UniqueConstraint("identity_key"), CheckConstraint("executive_experience >= 0"),
        CheckConstraint("job_status IN ('active','unassigned','retired')"),
        CheckConstraint("(job_status = 'active' AND current_franchise_id IS NOT NULL) OR (job_status != 'active' AND current_franchise_id IS NULL)"),
        Index("uq_active_gm_franchise", "current_franchise_id", unique=True, sqlite_where=text("job_status = 'active'")),
        Index("uq_gm_former_player", "former_player_id", unique=True, sqlite_where=text("former_player_id IS NOT NULL")),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    identity_key: Mapped[str] = mapped_column(String(300))
    character_name: Mapped[str] = mapped_column(String(120))
    character_universe: Mapped[str] = mapped_column(String(120))
    current_franchise_id: Mapped[int | None] = mapped_column(ForeignKey("franchises.id"))
    former_player_id: Mapped[int | None] = mapped_column(ForeignKey("players.id"))
    executive_experience: Mapped[int] = mapped_column(default=0)
    archetype: Mapped[str] = mapped_column(String(80), default="Balanced")
    job_status: Mapped[str] = mapped_column(String(16), default="unassigned")
    attributes: Mapped["GeneralManagerAttributes"] = relationship(lazy="selectin", uselist=False)


class GeneralManagerAttributes(Base):
    __tablename__ = "gm_attributes"
    __table_args__ = tuple(CheckConstraint(f"{field} BETWEEN 1 AND 99") for field in ("trading", "drafting", "player_development", "negotiation", "analytics", "leadership", "risk_management"))
    gm_id: Mapped[int] = mapped_column(ForeignKey("general_managers.id"), primary_key=True)
    trading: Mapped[int] = mapped_column(Integer)
    drafting: Mapped[int] = mapped_column(Integer)
    player_development: Mapped[int] = mapped_column(Integer)
    negotiation: Mapped[int] = mapped_column(Integer)
    analytics: Mapped[int] = mapped_column(Integer)
    leadership: Mapped[int] = mapped_column(Integer)
    risk_management: Mapped[int] = mapped_column(Integer)


class GeneralManagerPrivateProfile(Base):
    __tablename__ = "gm_private_profiles"
    gm_id: Mapped[int] = mapped_column(ForeignKey("general_managers.id"), primary_key=True)
    preferences: Mapped[dict] = mapped_column(JSON, default=dict)


class SimulationCheckpoint(Base):
    __tablename__ = "simulation_checkpoints"
    __table_args__ = (CheckConstraint("season >= 1"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    league_id: Mapped[int] = mapped_column(ForeignKey("leagues.id"), index=True)
    season: Mapped[int] = mapped_column(Integer)
    phase: Mapped[str] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    engine_version: Mapped[str] = mapped_column(String(40))
    random_seed: Mapped[int] = mapped_column(Integer)
    database_backup_path: Mapped[str] = mapped_column(String(500))
    validation_status: Mapped[str] = mapped_column(String(24))


class GeneralManagerTenure(Base):
    __tablename__ = "gm_tenures"
    __table_args__ = (
        CheckConstraint("started_season >= 1"),
        CheckConstraint("ended_season IS NULL OR ended_season >= started_season"),
        CheckConstraint("ended_at IS NULL OR ended_at >= started_at"),
        CheckConstraint("record_source IN ('commissioner','migration_snapshot')"),
        CheckConstraint("(ended_at IS NULL AND ended_season IS NULL AND end_reason IS NULL) OR (ended_at IS NOT NULL AND ended_season IS NOT NULL AND end_reason IS NOT NULL AND end_reason IN ('dismissed','replaced'))"),
        Index("uq_open_tenure_gm", "gm_id", unique=True, sqlite_where=text("ended_at IS NULL")),
        Index("uq_open_tenure_franchise", "franchise_id", unique=True, sqlite_where=text("ended_at IS NULL")),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    gm_id: Mapped[int] = mapped_column(ForeignKey("general_managers.id"), index=True)
    franchise_id: Mapped[int] = mapped_column(ForeignKey("franchises.id"), index=True)
    started_season: Mapped[int] = mapped_column(Integer)
    ended_season: Mapped[int | None] = mapped_column(Integer)
    contracted_through_season: Mapped[int | None] = mapped_column(
        Integer, default=lambda context: context.get_current_parameters()["started_season"] + 2,
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_reason: Mapped[str | None] = mapped_column(String(20))
    record_source: Mapped[str] = mapped_column(String(24), default="commissioner")


class CommissionerActivity(Base):
    __tablename__ = "commissioner_activity"
    __table_args__ = (CheckConstraint("season IS NULL OR season >= 1"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    league_id: Mapped[int | None] = mapped_column(ForeignKey("leagues.id"), index=True)
    franchise_id: Mapped[int | None] = mapped_column(ForeignKey("franchises.id", ondelete="SET NULL"), index=True)
    player_id: Mapped[int | None] = mapped_column(ForeignKey("players.id"))
    gm_id: Mapped[int | None] = mapped_column(ForeignKey("general_managers.id"))
    season: Mapped[int | None] = mapped_column(Integer)
    event_date: Mapped[date | None] = mapped_column(Date)
    event_type: Mapped[str] = mapped_column(String(40))
    summary: Mapped[str] = mapped_column(String(600))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# Register season tables after identity models and timestamp helpers are defined.
from app.models.seasons import DevelopmentReview, LeagueOperation, LeagueRulesVersion, LeagueSeason, PlayerInjury, PlayoffSeries, SeasonGame  # noqa: E402
from app.models.transactions import AIUsageRecord, DraftProspect, DraftSelection, LeagueStory, TradeNegotiationRecord  # noqa: E402
from app.models.awards import SeasonAward  # noqa: E402
from app.models.statistics import PlayerGameStatistics  # noqa: E402
from app.models.jobs import WorkflowJob  # noqa: E402
