"""Real engine tests runnable with stdlib unittest even without web dependencies."""
from dataclasses import replace
import unittest

from app.simulation.game import PlayedGame, RatedPlayer, TeamLineup, player_statistics, simulate_game, validate_game
from app.simulation.policy import GOALIE_ATTRIBUTES, POSITIONS, SKATER_ATTRIBUTES, RulesProposal, game_seed, weighted_overall
from app.simulation.schedule import schedule_games
from app.simulation.standings import aggregate_players, standings, validate_season


def team(team_id, rating=75):
    players = [RatedPlayer(team_id * 10 + index, position, {key: rating for key in SKATER_ATTRIBUTES}, {key: rating for key in GOALIE_ATTRIBUTES} if position == "G" else {}) for index, position in enumerate(POSITIONS)]
    bench = tuple(RatedPlayer(team_id * 10 + 6 + index, position, {key: rating for key in SKATER_ATTRIBUTES}, {}) for index, position in enumerate(("C", "LW", "RW")))
    return TeamLineup(team_id, dict(zip(POSITIONS, players)), bench)


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.policy = replace(RulesProposal(), injury_probability=0)

    def test_proposed_policy_validates_and_roundtrips(self):
        self.policy.validate()
        self.assertEqual(RulesProposal.from_payload(self.policy.payload()), self.policy)
        self.assertEqual(weighted_overall("G", dict.fromkeys(GOALIE_ATTRIBUTES, 75), self.policy), 75)
        self.assertEqual(weighted_overall("LD", dict.fromkeys(SKATER_ATTRIBUTES, 75), self.policy), 75)
        self.assertNotEqual(replace(self.policy, scoring_probability=.1).fingerprint(), self.policy.fingerprint())
        with self.assertRaises(ValueError):
            replace(self.policy, injury_probability=float("nan")).validate()

    def test_schedule_640_games_80_each_40_home_40_away(self):
        schedule = schedule_games(list(range(1, 17)), 42)
        self.assertEqual(len(schedule), 640)
        self.assertEqual(schedule, schedule_games(list(range(1, 17)), 42))
        for franchise_id in range(1, 17):
            self.assertEqual(sum(game.home_franchise_id == franchise_id for game in schedule), 40)
            self.assertEqual(sum(game.away_franchise_id == franchise_id for game in schedule), 40)

    def test_game_determinism_serialization_and_conservation(self):
        first = simulate_game(team(1), team(2), 123, self.policy)
        self.assertEqual(first, simulate_game(team(1), team(2), 123, self.policy))
        self.assertEqual(first, PlayedGame.from_payload(first.payload()))
        validate_game(first)
        stats = player_statistics(first)
        self.assertEqual(sum(row["points"] for row in stats.values()), sum(row["goals"] + row["assists"] for row in stats.values()))
        self.assertTrue(all(len(event.assists) <= 2 for event in first.events))

    def test_season_standings_derive_from_games(self):
        ids = [1, 2, 3, 4]
        games = [simulate_game(team(g.home_franchise_id), team(g.away_franchise_id), game_seed(42, g.game_id), self.policy) for g in schedule_games(ids, 42)]
        self.assertEqual(validate_season(ids, games), [])
        self.assertEqual(sum(row["wins"] for row in standings(ids, games)), 160)
        self.assertEqual(sum(row["goals"] for row in aggregate_players(games)), sum(sum(game.score()) - (game.decision == "shootout") for game in games))

    def test_scoring_environment_and_stronger_team_advantage(self):
        games = [simulate_game(team(1), team(2), seed, self.policy) for seed in range(250)]
        mean = sum(sum(game.score()) for game in games) / 500
        self.assertGreater(mean, 2.5)
        self.assertLess(mean, 4)
        advantages = [simulate_game(team(1, 90), team(2, 65), seed, self.policy) for seed in range(100)]
        self.assertGreater(sum(game.winner_id == 1 for game in advantages), 65)

    def test_playoff_overtime_has_no_shootouts(self):
        for seed in range(75):
            game = simulate_game(team(1), team(2), seed, self.policy, playoff=True)
            self.assertNotEqual(game.decision, "shootout")
            self.assertNotEqual(*game.score())

    def test_shootout_and_long_overtime_event_times_are_ordered(self):
        policy = replace(self.policy, scoring_probability=.02, overtime_minutes=20)
        for seed in range(50):
            validate_game(simulate_game(team(1), team(2), seed, policy))


if __name__ == "__main__":
    unittest.main()
