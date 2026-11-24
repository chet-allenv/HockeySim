from collections.abc import Iterator

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import LeagueSeason, PlayerGameStatistics, SeasonAward, SeasonGame
from app.simulation.game import PlayedGame
from app.simulation.standings import aggregate_players


def historical_games(session: Session, league_id: int, competition: str, season_id: int | None = None) -> Iterator[PlayedGame]:
    statement = select(SeasonGame.payload).join(LeagueSeason).where(LeagueSeason.league_id == league_id, SeasonGame.competition == competition, SeasonGame.played_at.is_not(None))
    if season_id is not None:
        statement = statement.where(SeasonGame.season_id == season_id)
    for payload in session.scalars(statement.order_by(SeasonGame.id).execution_options(yield_per=25)):
        yield PlayedGame.from_payload(payload)


def career_leaders(session: Session, league_id: int, competition: str = "regular") -> list[dict]:
    return indexed_statistics(session, league_id, competition)


STATISTICS = ("games", "goals", "assists", "points", "shots", "penalty_minutes", "saves", "goals_allowed", "shots_against", "wins", "power_play_goals", "short_handed_goals")


def indexed_statistics(session: Session, league_id: int, competition: str = "regular", season_id: int | None = None, player_id: int | None = None) -> list[dict]:
    statement = select(PlayerGameStatistics.player_id, *[func.sum(PlayerGameStatistics.data[key].as_integer()).label(key) for key in STATISTICS]).join(SeasonGame).join(LeagueSeason).where(LeagueSeason.league_id == league_id, SeasonGame.competition == competition)
    if season_id is not None:
        statement = statement.where(SeasonGame.season_id == season_id)
    if player_id is not None:
        statement = statement.where(PlayerGameStatistics.player_id == player_id)
    rows = [dict(row) for row in session.execute(statement.group_by(PlayerGameStatistics.player_id)).mappings()]
    for row in rows:
        row["save_percentage"] = round(row["saves"] / row["shots_against"], 4) if row["shots_against"] else 0
    return sorted(rows, key=lambda row: (-row["points"], -row["goals"], row["player_id"]))


def season_records(session: Session, league_id: int, competition: str = "regular") -> dict:
    records = {"points": None, "goals": None, "assists": None, "wins": None, "saves": None}
    for season in session.scalars(select(LeagueSeason).where(LeagueSeason.league_id == league_id).order_by(LeagueSeason.season)):
        for row in indexed_statistics(session, league_id, competition, season.id):
            for metric in records:
                if row[metric] > 0 and (records[metric] is None or row[metric] > records[metric]["value"]):
                    records[metric] = {"player_id": row["player_id"], "season": season.season, "value": row[metric]}
    return records


def awards(session: Session, league_id: int) -> list[SeasonAward]:
    return list(session.scalars(select(SeasonAward).where(SeasonAward.league_id == league_id).order_by(SeasonAward.season.desc(), SeasonAward.id.desc())))
