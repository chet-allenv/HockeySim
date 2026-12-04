from dataclasses import replace
from random import Random

from app.simulation.game import ENGINE_VERSION, RatedPlayer, TeamLineup, simulate_game
from app.simulation.policy import GOALIE_ATTRIBUTES, POSITIONS, SKATER_ATTRIBUTES, RulesProposal, game_seed
from app.simulation.schedule import schedule_games
from app.simulation.standings import aggregate_players, validate_season


def calibration_report(policy: RulesProposal, seed: int = 42) -> dict:
    """Synthetic in-memory engine review; never creates league identities/results."""
    policy.validate()
    rng = Random(seed)
    teams = {}
    for team_id in range(1, 17):
        players = []
        for index, position in enumerate((*POSITIONS, "C", "LW", "RD")):
            rating = rng.randint(70, 84)
            players.append(RatedPlayer(team_id * 100 + index, position, {key: max(1, min(99, rating + rng.randint(-4, 4))) for key in SKATER_ATTRIBUTES}, {key: max(1, min(99, rating + rng.randint(-4, 4))) for key in GOALIE_ATTRIBUTES} if position == "G" else {}))
        teams[team_id] = TeamLineup(team_id, dict(zip(POSITIONS, players[:6])), tuple(players[6:]))
    # The scoring/schedule calibration isolates injury availability. Injury
    # lifecycle belongs to persistent integration tests, not fictitious careers.
    isolated_policy = replace(policy, injury_probability=0)
    games = [simulate_game(teams[game.home_franchise_id], teams[game.away_franchise_id], game_seed(seed, game.game_id), isolated_policy) for game in schedule_games(list(teams), seed, policy.regular_games)]
    issues = validate_season(list(teams), games, policy.regular_games)
    statistics = aggregate_players(games)
    goals = sum(sum(game.score()) for game in games)
    return {"valid": not issues, "issues": issues, "kind": "synthetic_engine_calibration", "engine_version": ENGINE_VERSION, "rules_fingerprint": policy.fingerprint(), "seed": seed, "games": len(games), "goals_per_team_game": round(goals / (2 * len(games)), 3), "top_player_points": max(row["points"] for row in statistics), "top_player_goals": max(row["goals"] for row in statistics), "skater_seasons": sum(row["shots"] > 0 for row in statistics), "players_100_points": sum(row["points"] >= 100 for row in statistics), "players_50_goals": sum(row["goals"] >= 50 for row in statistics), "players_60_goals": sum(row["goals"] >= 60 for row in statistics), "overtime_games": sum(game.decision != "regulation" for game in games), "limitations": "Synthetic in-memory identities; injuries disabled to isolate scoring. Does not replace database/injury integration tests or commissioner approval of a real league."}
