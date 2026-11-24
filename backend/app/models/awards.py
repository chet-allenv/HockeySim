from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base
from app.models import utcnow


class SeasonAward(Base):
    __tablename__ = "season_awards"
    __table_args__ = (UniqueConstraint("league_id", "season", "competition", "name"), CheckConstraint("season >= 1"), CheckConstraint("competition IN ('regular','playoffs')"), CheckConstraint("(player_id IS NOT NULL AND franchise_id IS NULL) OR (player_id IS NULL AND franchise_id IS NOT NULL)"))
    id: Mapped[int] = mapped_column(primary_key=True)
    league_id: Mapped[int] = mapped_column(ForeignKey("leagues.id"), index=True)
    season: Mapped[int] = mapped_column(Integer)
    competition: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(120))
    player_id: Mapped[int | None] = mapped_column(ForeignKey("players.id"))
    franchise_id: Mapped[int | None] = mapped_column(ForeignKey("franchises.id"))
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
