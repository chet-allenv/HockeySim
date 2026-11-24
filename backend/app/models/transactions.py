from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base
from app.models import utcnow


class DraftProspect(Base):
    __tablename__ = "draft_prospects"
    __table_args__ = (UniqueConstraint("league_id", "season", "identity_key"), CheckConstraint("season >= 1"), CheckConstraint("status IN ('proposed','approved','selected')"))
    id: Mapped[int] = mapped_column(primary_key=True)
    league_id: Mapped[int] = mapped_column(ForeignKey("leagues.id"), index=True)
    season: Mapped[int] = mapped_column(Integer)
    eligible_franchise_id: Mapped[int] = mapped_column(ForeignKey("franchises.id"))
    identity_key: Mapped[str] = mapped_column(String(300))
    profile: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), default="proposed")
    approval_notes: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DraftSelection(Base):
    __tablename__ = "draft_selections"
    __table_args__ = (UniqueConstraint("league_id", "season", "franchise_id"), UniqueConstraint("league_id", "season", "selection_number"), UniqueConstraint("player_id"))
    id: Mapped[int] = mapped_column(primary_key=True)
    league_id: Mapped[int] = mapped_column(ForeignKey("leagues.id"), index=True)
    season: Mapped[int] = mapped_column(Integer)
    selection_number: Mapped[int] = mapped_column(Integer)
    franchise_id: Mapped[int] = mapped_column(ForeignKey("franchises.id"))
    prospect_id: Mapped[int] = mapped_column(ForeignKey("draft_prospects.id"), unique=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    ratings_at_selection: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class TradeNegotiationRecord(Base):
    __tablename__ = "trade_negotiations"
    __table_args__ = (CheckConstraint("offering_franchise_id != receiving_franchise_id"), CheckConstraint("status IN ('proposed','accepted','rejected','completed','countered')"), UniqueConstraint("request_key"))
    id: Mapped[int] = mapped_column(primary_key=True)
    league_id: Mapped[int] = mapped_column(ForeignKey("leagues.id"), index=True)
    season: Mapped[int] = mapped_column(Integer)
    offering_franchise_id: Mapped[int] = mapped_column(ForeignKey("franchises.id"))
    receiving_franchise_id: Mapped[int] = mapped_column(ForeignKey("franchises.id"))
    offered_player_ids: Mapped[list[int]] = mapped_column(JSON)
    requested_player_ids: Mapped[list[int]] = mapped_column(JSON)
    expected_memberships: Mapped[dict] = mapped_column(JSON)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("trade_negotiations.id"))
    status: Mapped[str] = mapped_column(String(16), default="proposed")
    public_reasoning: Mapped[str] = mapped_column(String(1000), default="Awaiting GM evaluation.")
    request_key: Mapped[str] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AIUsageRecord(Base):
    __tablename__ = "ai_usage"
    __table_args__ = (UniqueConstraint("request_key"), CheckConstraint("reserved_tokens >= 0"), Index("ix_ai_usage_day", "league_id", "created_at"))
    id: Mapped[int] = mapped_column(primary_key=True)
    league_id: Mapped[int] = mapped_column(ForeignKey("leagues.id"), index=True)
    season: Mapped[int] = mapped_column(Integer)
    purpose: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(80))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(16))
    request_key: Mapped[str] = mapped_column(String(36))
    reserved_tokens: Mapped[int] = mapped_column(Integer)
    result: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LeagueStory(Base):
    __tablename__ = "league_stories"
    id: Mapped[int] = mapped_column(primary_key=True)
    league_id: Mapped[int] = mapped_column(ForeignKey("leagues.id"), index=True)
    season: Mapped[int] = mapped_column(Integer)
    usage_id: Mapped[int] = mapped_column(ForeignKey("ai_usage.id"), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
