from dataclasses import replace

from app.agents.deterministic import DeterministicGMAgent, ScoutedPlayer


def agent(strategy, players, preferences=None):
    return DeterministicGMAgent(1, 1, 'Tests', strategy, {'analytics': 50}, preferences or {'universe_loyalty': 0}, players, tuple(players))


def test_strategy_changes_prospect_and_veteran_choices():
    players = {1: ScoutedPlayer(1, 'C', (), 86, 86, 7, 'Tests'), 2: ScoutedPlayer(2, 'C', (), 73, 98, 0, 'Tests')}
    assert agent('Win now', players).choose_draft((1, 2)).prospect_id == 1
    assert agent('Prospect accumulation', players).choose_draft((1, 2)).prospect_id == 2
    assert agent('Veteran preference', players).value_player(1).internal_value > agent('Balanced', players).value_player(1).internal_value


def test_position_and_archetype_strategies_change_real_values():
    players = {1: ScoutedPlayer(1, 'C', (), 80, 85, 3, 'Tests'), 2: ScoutedPlayer(2, 'LD', (), 80, 85, 3, 'Tests'), 3: ScoutedPlayer(3, 'G', (), 80, 85, 3, 'Tests')}
    assert agent('Defense-first', players).value_player(2).internal_value > agent('Balanced', players).value_player(2).internal_value
    assert agent('Offense-first', players).value_player(1).internal_value > agent('Balanced', players).value_player(1).internal_value
    assert agent('Goaltending emphasis', players).value_player(3).internal_value > agent('Balanced', players).value_player(3).internal_value
    assert agent('Loyal', players).value_player(1).internal_value > agent('Balanced', players).value_player(1).internal_value


def test_persistent_risk_preference_penalizes_injuries_and_inconsistency():
    players = {1: ScoutedPlayer(1, 'C', (), 80, 90, 3, 'Tests', consistency=20, injury_proneness=90)}
    players[2] = replace(players[1], id=2, consistency=90, injury_proneness=10)
    careful = agent('Risk-averse', players, {'risk_aversion': 1})
    aggressive = agent('Aggressive', players, {'risk_aversion': 0})
    assert careful.value_player(2).internal_value > careful.value_player(1).internal_value
    assert aggressive.value_player(1).internal_value == aggressive.value_player(2).internal_value
