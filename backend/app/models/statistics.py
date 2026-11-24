from sqlalchemy import Boolean, ForeignKey, JSON, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class PlayerGameStatistics(Base):
    """Indexed, rebuildable projection; recorded game events remain authoritative."""
    __tablename__ = "player_game_statistics"
    __table_args__ = (UniqueConstraint("game_id", "player_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("season_games.id"), index=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), index=True)
    franchise_id: Mapped[int] = mapped_column(ForeignKey("franchises.id"), index=True)
    is_goalie: Mapped[bool] = mapped_column(Boolean)
    data: Mapped[dict] = mapped_column(JSON)
