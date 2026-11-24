"""Future engine contracts. No arbitrary game results or aggregate statistics."""
from dataclasses import dataclass
from random import Random
from typing import Protocol, Sequence

ENGINE_VERSION = "foundation-0.1"


@dataclass(frozen=True)
class SimulationContext:
    league_id: int
    season: int
    seed: int
    engine_version: str = ENGINE_VERSION


class SeededRandom:
    """One injected RNG per run; never use module-global random functions."""
    def __init__(self, seed: int):
        self.seed = seed
        self.generator = Random(seed)

    def snapshot(self) -> tuple:
        return self.generator.getstate()

    def restore(self, state: tuple) -> None:
        self.generator.setstate(state)


@dataclass(frozen=True)
class ScheduledGame:
    game_id: str
    home_franchise_id: int
    away_franchise_id: int
    sequence: int


@dataclass(frozen=True)
class GameEvent:
    sequence: int
    elapsed_seconds: int
    kind: str
    franchise_id: int
    player_ids: tuple[int, ...]


class ScheduleGenerator(Protocol):
    def generate(self, context: SimulationContext, franchise_ids: Sequence[int], rng: SeededRandom) -> Sequence[ScheduledGame]: ...


class GameSimulator(Protocol):
    def simulate(self, game: ScheduledGame, context: SimulationContext, rng: SeededRandom) -> Sequence[GameEvent]: ...


class StandingsCalculator(Protocol):
    def derive(self, context: SimulationContext, events_by_game: dict[str, Sequence[GameEvent]]) -> dict[int, dict[str, int]]: ...


class PlayerDevelopment(Protocol):
    def propose(self, context: SimulationContext, player_id: int, rng: SeededRandom) -> dict[str, int]: ...


class InjuryEngine(Protocol):
    def evaluate(self, context: SimulationContext, events: Sequence[GameEvent], rng: SeededRandom) -> Sequence[GameEvent]: ...


class PlayoffEngine(Protocol):
    def next_games(self, context: SimulationContext, completed_events: dict[str, Sequence[GameEvent]]) -> Sequence[ScheduledGame]: ...


class StatisticalValidator(Protocol):
    def validate(self, context: SimulationContext, events_by_game: dict[str, Sequence[GameEvent]]) -> Sequence[str]: ...
