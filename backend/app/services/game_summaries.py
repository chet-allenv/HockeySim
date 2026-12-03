"""Read-only event-derived scores for historical exports.

No score cache or second authoritative representation is stored. Games are
validated on commit by the event engine; these reads retain compact identity,
decision and winner checks while avoiding Python reconstruction of every event.
Full event reconciliation remains the engine validation/replay responsibility.
"""
import json

from sqlalchemy import text
from sqlalchemy.orm import Session


def event_game_summaries(session: Session, league_id: int) -> list[dict]:
    rows = session.execute(text("""
        SELECT g.id, g.season_id, s.season, g.competition, g.game_number,
               g.home_franchise_id AS home_id, g.away_franchise_id AS away_id,
               g.random_seed, g.played_at,
               json_extract(g.payload, '$.home_id') AS payload_home_id,
               json_extract(g.payload, '$.away_id') AS payload_away_id,
               CASE WHEN g.played_at IS NULL THEN 'Scheduled'
                    ELSE json_extract(g.payload, '$.decision') END AS decision,
               CASE WHEN g.played_at IS NULL THEN NULL ELSE (
                   SELECT json_array(
                       COALESCE(SUM(CASE WHEN json_extract(e.value, '$.franchise_id') = g.home_franchise_id THEN 1 ELSE 0 END), 0),
                       COALESCE(SUM(CASE WHEN json_extract(e.value, '$.franchise_id') = g.away_franchise_id THEN 1 ELSE 0 END), 0))
                   FROM json_each(g.payload, '$.events') e
                   WHERE json_extract(e.value, '$.kind') IN ('goal', 'shootout_decision')
               ) END AS event_scores
        FROM league_seasons s
        JOIN season_games g ON g.season_id = s.id
        WHERE s.league_id = :league_id
        ORDER BY g.season_id, g.competition, g.game_number
    """), {"league_id": league_id}).mappings()
    summaries = []
    for row in rows:
        item = dict(row)
        scores = item.pop("event_scores")
        item["home_score"], item["away_score"] = json.loads(scores) if scores is not None else (None, None)
        if item["played_at"] is not None:
            if (item.pop("payload_home_id"), item.pop("payload_away_id")) != (item["home_id"], item["away_id"]):
                raise ValueError("Stored game identities disagree with its event payload")
            if item["decision"] not in ("regulation", "overtime", "shootout") or item["home_score"] == item["away_score"]:
                raise ValueError("Stored completed game has an invalid decision or tied score")
        else:
            item.pop("payload_home_id")
            item.pop("payload_away_id")
        summaries.append(item)
    return summaries


def summary_standings(summaries: list[dict], season_id: int) -> list[dict[str, int]]:
    """Same standings/tiebreakers as the engine, from committed event counts.

    Keep reconciliation tests against simulation.standings when its policy
    changes. Scheduled franchise IDs remain visible with zero played games.
    """
    regular = [row for row in summaries if row["season_id"] == season_id and row["competition"] == "regular"]
    ids = {team_id for row in regular for team_id in (row["home_id"], row["away_id"])}
    rows = {team_id: {"franchise_id": team_id, **dict.fromkeys(("games", "wins", "losses", "overtime_losses", "regulation_wins", "points", "goals_for", "goals_against", "goal_difference"), 0)} for team_id in ids}
    for game in regular:
        if game["played_at"] is None:
            continue
        winner = game["home_id"] if game["home_score"] > game["away_score"] else game["away_id"]
        for team_id, scored, conceded in ((game["home_id"], game["home_score"], game["away_score"]), (game["away_id"], game["away_score"], game["home_score"])):
            row = rows[team_id]
            row["games"] += 1
            row["goals_for"] += scored
            row["goals_against"] += conceded
            if team_id == winner:
                row["wins"] += 1
                row["points"] += 2
                row["regulation_wins"] += int(game["decision"] == "regulation")
            elif game["decision"] != "regulation":
                row["overtime_losses"] += 1
                row["points"] += 1
            else:
                row["losses"] += 1
            row["goal_difference"] = row["goals_for"] - row["goals_against"]
    return sorted(rows.values(), key=lambda row: (-row["points"], -row["wins"], -row["regulation_wins"], -row["goal_difference"], -row["goals_for"], row["franchise_id"]))
