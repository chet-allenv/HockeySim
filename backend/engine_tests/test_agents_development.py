from dataclasses import replace
import unittest

from app.agents.deterministic import DeterministicGMAgent, ScoutedPlayer, match_lineup
from app.agents.preferences import initial_preferences
from app.simulation.development import development_proposal
from app.simulation.policy import GOALIE_ATTRIBUTES, POSITIONS, SKATER_ATTRIBUTES, RulesProposal


class AgentDevelopmentTests(unittest.TestCase):
    def test_hidden_profiles_are_independent_and_reproducible(self):
        first = initial_preferences('first-character', 'Loyal')
        self.assertEqual(first, initial_preferences('first-character', 'Loyal'))
        self.assertNotEqual(first, initial_preferences('second-character', 'Loyal'))
        self.assertEqual(set(first['position_bias']), set(POSITIONS))
    def test_matching_preserves_scarce_eligible_backup(self):
        self.assertEqual(match_lineup({"C": [1, 2], "LW": [1]}), {"LW": 1, "C": 2})
        self.assertIsNone(match_lineup({"C": [1], "LW": [1]}))

    def test_independent_gms_use_their_own_strategy_and_private_preferences(self):
        players = {index: ScoutedPlayer(index, position, (), 75, 82, 0, "Tests") for index, position in enumerate(POSITIONS, 1)}
        players[10] = ScoutedPlayer(10, "C", (), 70, 95, 0, "Tests")
        patient = DeterministicGMAgent(1, 1, "Tests", "Patient", {"analytics": 90}, {"universe_loyalty": 5}, players, tuple(range(1, 7)))
        compete = DeterministicGMAgent(2, 2, "Tests", "Win now", {"analytics": 65}, {"universe_loyalty": 0}, players, tuple(range(1, 7)))
        self.assertGreater(patient.value_player(10).internal_value, compete.value_player(10).internal_value)
        decision = patient.choose_roster(patient.evaluate_team(1))
        self.assertEqual({slot for _, slot in decision.assignments}, set(POSITIONS))
        self.assertEqual(patient.choose_draft((1, 10)).prospect_id, 10)
        with self.assertRaises(ValueError):
            patient.evaluate_team(2)

    def test_development_replays_without_canonical_age(self):
        args = dict(position="C", attributes=dict.fromkeys(SKATER_ATTRIBUTES, 75), goalie_attributes={}, overall=75, potential=90, experience=1, games_played=80, policy=RulesProposal(), seed=42)
        first = development_proposal(**args)
        self.assertEqual(first, development_proposal(**args))
        self.assertGreaterEqual(first["attribute_change"], 0)
        self.assertLessEqual(first["attribute_change"], 5)
        self.assertEqual(first["league_experience"], 2)
        self.assertFalse(first["retire"])

    def test_goalie_development_keeps_position_specific_attributes(self):
        proposal = development_proposal("G", dict.fromkeys(SKATER_ATTRIBUTES, 75), dict.fromkeys(GOALIE_ATTRIBUTES, 75), 75, 82, 2, 65, RulesProposal(), 7)
        self.assertEqual(set(proposal["goalie_attributes"]), set(GOALIE_ATTRIBUTES))
        self.assertTrue(all(1 <= value <= 99 for value in proposal["goalie_attributes"].values()))

    def test_retirement_is_a_reviewable_experience_based_proposal(self):
        policy = replace(RulesProposal(), retirement_probability=.5)
        proposals = [development_proposal("C", dict.fromkeys(SKATER_ATTRIBUTES, 75), {}, 75, 75, 18, 80, policy, seed) for seed in range(40)]
        self.assertTrue(any(p["retire"] for p in proposals))
        self.assertTrue(any(not p["retire"] for p in proposals))
        self.assertTrue(all(p["attribute_change"] in (-2, -1, 0) for p in proposals))


if __name__ == "__main__":
    unittest.main()
