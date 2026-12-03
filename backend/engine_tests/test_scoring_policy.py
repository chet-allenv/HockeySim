"""Pure policy/version tests. These tests never run a simulated game."""
from types import SimpleNamespace

import pytest

from app.simulation import game
from app.simulation.policy import RulesProposal


@pytest.mark.parametrize("position", ("C", "LW", "RW", "LD", "RD"))
def test_engine5_shot_opportunity_is_position_neutral(position):
    player = SimpleNamespace(position=position, attributes={"shooting": 75})
    assert game.shot_opportunity_weight(player) == 1


def test_engine5_shooting_preference_is_mild_and_bench_discount_is_small():
    low = SimpleNamespace(attributes={"shooting": 60})
    high = SimpleNamespace(attributes={"shooting": 90})
    assert game.shot_opportunity_weight(high) / game.shot_opportunity_weight(low) < 1.4
    assert game.shot_opportunity_weight(high, reserve=True) == pytest.approx(game.shot_opportunity_weight(high) * .9)


def test_engine5_assists_are_not_a_hard_stat_cap():
    primary, secondary = game.assist_probabilities()
    assert primary == .75
    assert secondary == .45
    assert primary + secondary == 1.2


def test_new_seasons_default_to_v5_while_historical_engines_remain_supported():
    assert game.ENGINE_VERSION == "event-engine-5"
    assert game.SUPPORTED_ENGINE_VERSIONS == frozenset(("event-engine-3", "event-engine-4", "event-engine-5"))


@pytest.mark.parametrize("version,module_name", (("event-engine-3", "app.simulation.legacy_v3"), ("event-engine-4", "app.simulation.legacy_v4")))
def test_historical_engine_versions_dispatch_to_frozen_implementations(monkeypatch, version, module_name):
    import importlib

    frozen = importlib.import_module(module_name)
    if version == "event-engine-4":
        assert frozen.PlayedGame is game.PlayedGame
    sentinel = object()
    monkeypatch.setattr(frozen, "simulate_game", lambda *args, **kwargs: sentinel)
    assert game.simulate_game(None, None, 1, RulesProposal(), engine_version=version) is sentinel
