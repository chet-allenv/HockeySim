from dataclasses import replace

from app.agents.deterministic import DeterministicGMAgent, ScoutedPlayer


def roster(goalies=2, missing=()):
    players = {index: ScoutedPlayer(index, position, (), 76, 84, 3, 'Tests') for index, position in enumerate(('C', 'LW', 'RW', 'LD', 'RD'), 1) if position not in missing}
    players.update({index: ScoutedPlayer(index, 'G', (), 76, 84, 3, 'Tests') for index in range(10, 10 + goalies)})
    return players


def manager(players, roster_ids, philosophy='Balanced', preferences=None):
    return DeterministicGMAgent(1, 1, 'Tests', philosophy, {'analytics': 50}, preferences or {'universe_loyalty': 0, 'risk_aversion': 0}, players, roster_ids)


def test_equal_rated_third_goalie_loses_to_needed_skater_even_for_goalie_specialist():
    players = roster(missing=('RW',))
    owned = tuple(players)
    players[20] = ScoutedPlayer(20, 'G', (), 76, 84, 3, 'Tests')
    players[21] = replace(players[20], id=21, position='RW')
    for philosophy in ('Balanced', 'Goaltending emphasis', 'Prospect accumulation'):
        gm = manager(players, owned, philosophy)
        assert gm.value_player(21).internal_value > gm.value_player(20).internal_value
        assert gm.choose_draft((20, 21)).prospect_id == 21


def test_backup_has_value_but_third_and_fourth_goalies_have_increasing_opportunity_cost():
    players = roster(goalies=4)
    gm = manager(players, tuple(players), 'Goaltending emphasis')
    values = [gm.value_player(player_id).internal_value for player_id in (10, 11, 12, 13)]
    assert values[0] > values[1] > values[2] > values[3]
    # Equal ownership/ability needs no artificial positional rank tie-break;
    # deterministic identity ordering only chooses which equivalent goalie starts.
    assert gm.choose_roster(gm.evaluate_team(1)).assignments


def test_four_goalie_roster_prefers_skater_draft_and_legal_surplus_goalie_cut():
    players = roster(goalies=4)
    owned = tuple(players)
    players[20] = ScoutedPlayer(20, 'G', (), 76, 84, 3, 'Tests')
    players[21] = replace(players[20], id=21, position='LW')
    gm = manager(players, owned, 'Goaltending emphasis')
    assert len(owned) == 9
    assert gm.choose_draft((20, 21)).prospect_id == 21
    legal_plans = []
    for incoming in (20, 21):
        for outgoing in owned:
            projected = tuple(player_id for player_id in owned if player_id != outgoing) + (incoming,)
            projected_gm = manager(players, projected, 'Goaltending emphasis')
            decision = projected_gm.choose_roster(projected_gm.evaluate_team(1))
            if decision.assignments:
                legal_plans.append((gm.value_player(incoming).internal_value - gm.value_player(outgoing).internal_value, incoming, outgoing, decision))
    gain, incoming, outgoing, decision = max(legal_plans, key=lambda plan: plan[:3])
    assert gain > 0 and incoming == 21 and players[outgoing].position == 'G'
    assert len(decision.assignments) == 9
    assert {'C', 'LW', 'RW', 'LD', 'RD', 'G'} <= {slot for _, slot in decision.assignments}


def test_goalie_emphasis_still_rewards_elite_starter_upgrade_without_a_goalie_cap():
    players = roster(goalies=4)
    owned = tuple(players)
    players[20] = ScoutedPlayer(20, 'G', (), 96, 98, 3, 'Tests')
    players[21] = ScoutedPlayer(21, 'LW', (), 82, 86, 3, 'Tests')
    specialist = manager(players, owned, 'Goaltending emphasis')
    balanced = manager(players, owned)
    assert specialist.value_player(20).internal_value > balanced.value_player(20).internal_value
    assert specialist.choose_draft((20, 21)).prospect_id == 20
    assert specialist.value_player(20).internal_value > specialist.value_player(10).internal_value


def test_depth_discount_does_not_mutate_persistent_preferences_or_player_ratings():
    players = roster(goalies=4)
    preferences = {'universe_loyalty': 3, 'position_bias': {'G': 2}, 'risk_aversion': .4}
    before = repr(preferences)
    gm = manager(players, tuple(players), preferences=preferences)
    for player_id in players:
        gm.value_player(player_id)
    assert repr(preferences) == before
    assert all(player.overall == 76 and player.potential == 84 for player in players.values())
