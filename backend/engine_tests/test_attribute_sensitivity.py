"""Seed ensembles test direction of attribute effects, not one lucky game."""
from dataclasses import replace
import hashlib
import json

import pytest

from app.simulation.game import simulate_game
from app.simulation.policy import GOALIE_ATTRIBUTES, RulesProposal
from test_engine import team

POLICY = replace(RulesProposal(), injury_probability=0)


def changed(lineup, attribute, rating, goalie=False):
    starters = {}
    for slot, player in lineup.starters.items():
        if goalie and slot == "G":
            player = replace(player, goalie_attributes=player.goalie_attributes | {attribute: rating})
        elif not goalie and slot != "G":
            player = replace(player, attributes=player.attributes | {attribute: rating})
        starters[slot] = player
    return replace(lineup, starters=starters)


@pytest.mark.parametrize("attribute", GOALIE_ATTRIBUTES)
def test_each_goalie_attribute_reduces_goals_allowed(attribute):
    totals = []
    for rating in (20, 95):
        goalie_team = changed(team(2), attribute, rating, goalie=True)
        totals.append(sum(simulate_game(team(1), goalie_team, seed, POLICY).score()[0] for seed in range(160)))
    assert totals[1] < totals[0], (attribute, totals)


@pytest.mark.parametrize("attribute", ("physicality", "stamina"))
def test_possession_and_endurance_improve_team_results(attribute):
    totals = []
    for rating in (20, 95):
        lineup = changed(team(1), attribute, rating)
        results = [simulate_game(lineup, team(2), seed, POLICY).score() for seed in range(200)]
        totals.append(sum(home - away for home, away in results))
    assert totals[1] > totals[0], (attribute, totals)


def test_frozen_v3_replay_matches_pre_refactor_fingerprint():
    result = simulate_game(team(1), team(2), 123, POLICY, engine_version="event-engine-3")
    assert hashlib.sha256(json.dumps(result.payload(), sort_keys=True).encode()).hexdigest() == "743047f18876d58bd5acfc48d9e443a070bc7dad0bd9e7692eb8fe3bec248fb2"
    with pytest.raises(ValueError, match="Unsupported simulation"):
        simulate_game(team(1), team(2), 123, POLICY, engine_version="unknown")
