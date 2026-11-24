from collections.abc import Iterable

from app.simulation.game import PlayedGame, player_statistics, validate_game


def standings(franchise_ids: list[int], games: list[PlayedGame]) -> list[dict[str, int]]:
    rows = {team: {"franchise_id": team, **{key: 0 for key in ("games", "wins", "losses", "overtime_losses", "regulation_wins", "points", "goals_for", "goals_against", "goal_difference")}} for team in franchise_ids}
    for game in games:
        validate_game(game)
        home, away = game.score()
        for team_id, opponent, scored, conceded in ((game.home_id, game.away_id, home, away), (game.away_id, game.home_id, away, home)):
            row = rows[team_id]
            row["games"] += 1
            row["goals_for"] += scored
            row["goals_against"] += conceded
            if team_id == game.winner_id:
                row["wins"] += 1
                row["points"] += 2
                row["regulation_wins"] += int(game.decision == "regulation")
            elif game.decision != "regulation":
                row["overtime_losses"] += 1
                row["points"] += 1
            else:
                row["losses"] += 1
            row["goal_difference"] = row["goals_for"] - row["goals_against"]
    return sorted(rows.values(), key=lambda row: (-row["points"], -row["wins"], -row["regulation_wins"], -row["goal_difference"], -row["goals_for"], row["franchise_id"]))


def aggregate_players(games: Iterable[PlayedGame]) -> list[dict[str, int | float]]:
    totals = {}
    for game in games:
        for player_id, statistics in player_statistics(game).items():
            row = totals.setdefault(player_id, {"player_id": player_id, **{key: 0 for key in statistics}})
            for key, value in statistics.items():
                row[key] += value
    for row in totals.values():
        row["save_percentage"] = round(row["saves"] / row["shots_against"], 4) if row["shots_against"] else 0
    return sorted(totals.values(), key=lambda row: (-row["points"], -row["goals"], row["player_id"]))


def validate_season(franchise_ids: list[int], games: list[PlayedGame], games_per_team: int = 80) -> list[str]:
    issues = []
    rows = standings(franchise_ids, games)
    if len(games) != len(franchise_ids) * games_per_team // 2:
        issues.append("Season does not contain the required total games")
    if any(row["games"] != games_per_team for row in rows):
        issues.append("Franchise game counts do not reconcile")
    if sum(row["wins"] for row in rows) != len(games):
        issues.append("Every completed game must have exactly one winner")
    if sum(row["goals_for"] for row in rows) != sum(row["goals_against"] for row in rows):
        issues.append("Goals for and against do not reconcile")
    expected_points = 2 * len(games) + sum(game.decision != "regulation" for game in games)
    if sum(row["points"] for row in rows) != expected_points:
        issues.append("Standings points do not reconcile")
    return issues
