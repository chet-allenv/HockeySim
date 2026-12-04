"""Explicit public activity payloads, recorded within the caller's transaction."""
from sqlalchemy.orm import Session

from app.models import CommissionerActivity, League


def record_activity(
    session: Session, event_type: str, summary: str, *,
    league: League | None = None, franchise_id: int | None = None,
    player_id: int | None = None, gm_id: int | None = None,
) -> None:
    session.add(CommissionerActivity(
        league_id=league.id if league else None,
        season=league.current_season if league else None,
        event_date=league.current_date if league else None,
        franchise_id=franchise_id, player_id=player_id, gm_id=gm_id,
        event_type=event_type, summary=summary,
    ))
