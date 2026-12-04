"""Season records reference stable identities; game events own statistical truth."""
from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base
from app.models import utcnow


class LeagueRulesVersion(Base):
    __tablename__ = "league_rules_versions"
    __table_args__ = (UniqueConstraint("league_id", "version"), CheckConstraint("version >= 1"), CheckConstraint("status IN ('proposed','approved')"))
    id: Mapped[int] = mapped_column(primary_key=True)
    league_id: Mapped[int] = mapped_column(ForeignKey("leagues.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    proposal: Mapped[dict] = mapped_column(JSON)
    fingerprint: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="proposed")
    calibration_report: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LeagueSeason(Base):
    __tablename__ = "league_seasons"
    __table_args__ = (UniqueConstraint("league_id", "season"), CheckConstraint("season >= 1"), CheckConstraint("status IN ('regular_running','regular_complete','playoffs_running','playoffs_complete','offseason_running','offseason_complete')"))
    id: Mapped[int] = mapped_column(primary_key=True)
    league_id: Mapped[int] = mapped_column(ForeignKey("leagues.id"), index=True)
    season: Mapped[int] = mapped_column(Integer)
    rules_id: Mapped[int] = mapped_column(ForeignKey("league_rules_versions.id"))
    random_seed: Mapped[int] = mapped_column(Integer)
    engine_version: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(24))
    champion_franchise_id: Mapped[int | None] = mapped_column(ForeignKey("franchises.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PlayoffSeries(Base):
    __tablename__ = "playoff_series"
    __table_args__ = (UniqueConstraint("season_id", "round_number", "series_number"), CheckConstraint("round_number BETWEEN 1 AND 3"), CheckConstraint("home_franchise_id != away_franchise_id"))
    id: Mapped[int] = mapped_column(primary_key=True)
    season_id: Mapped[int] = mapped_column(ForeignKey("league_seasons.id"), index=True)
    round_number: Mapped[int] = mapped_column(Integer)
    series_number: Mapped[int] = mapped_column(Integer)
    home_franchise_id: Mapped[int] = mapped_column(ForeignKey("franchises.id"))
    away_franchise_id: Mapped[int] = mapped_column(ForeignKey("franchises.id"))
    winner_franchise_id: Mapped[int | None] = mapped_column(ForeignKey("franchises.id"))


class SeasonGame(Base):
    __tablename__ = "season_games"
    __table_args__ = (UniqueConstraint("season_id", "competition", "game_number"), CheckConstraint("competition IN ('regular','playoffs')"), CheckConstraint("home_franchise_id != away_franchise_id"), CheckConstraint("(payload IS NULL AND played_at IS NULL) OR (payload IS NOT NULL AND played_at IS NOT NULL)"))
    id: Mapped[int] = mapped_column(primary_key=True)
    season_id: Mapped[int] = mapped_column(ForeignKey("league_seasons.id"), index=True)
    competition: Mapped[str] = mapped_column(String(16))
    game_number: Mapped[int] = mapped_column(Integer)
    schedule_round: Mapped[int] = mapped_column(Integer)
    scheduled_date: Mapped[date | None] = mapped_column(Date)
    series_id: Mapped[int | None] = mapped_column(ForeignKey("playoff_series.id"), index=True)
    home_franchise_id: Mapped[int] = mapped_column(ForeignKey("franchises.id"), index=True)
    away_franchise_id: Mapped[int] = mapped_column(ForeignKey("franchises.id"), index=True)
    random_seed: Mapped[int] = mapped_column(Integer)
    payload: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    played_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LeagueOperation(Base):
    __tablename__ = "league_operations"
    __table_args__ = (UniqueConstraint("league_id", "season", "action"), UniqueConstraint("request_key"), CheckConstraint("action IN ('regular','playoffs','offseason','advance')"), CheckConstraint("status IN ('running','blocked','complete')"))
    id: Mapped[int] = mapped_column(primary_key=True)
    league_id: Mapped[int] = mapped_column(ForeignKey("leagues.id"), index=True)
    season: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(16))
    request_key: Mapped[str] = mapped_column(String(36))
    status: Mapped[str] = mapped_column(String(16), default="running")
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PlayerInjury(Base):
    __tablename__ = "player_injuries"
    __table_args__ = (UniqueConstraint("player_id", "game_id"), CheckConstraint("remaining_games >= 0"))
    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), index=True)
    replacement_player_id: Mapped[int | None] = mapped_column(ForeignKey("players.id"))
    game_id: Mapped[int] = mapped_column(ForeignKey("season_games.id"))
    franchise_id: Mapped[int] = mapped_column(ForeignKey("franchises.id"), index=True)
    season_id: Mapped[int] = mapped_column(ForeignKey("league_seasons.id"), index=True)
    remaining_games: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(String(120), default="Game injury")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DevelopmentReview(Base):
    __tablename__ = "development_reviews"
    __table_args__ = (UniqueConstraint("season_id", "player_id"), CheckConstraint("status IN ('proposed','approved')"))
    id: Mapped[int] = mapped_column(primary_key=True)
    season_id: Mapped[int] = mapped_column(ForeignKey("league_seasons.id"), index=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    proposal: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), default="proposed")
