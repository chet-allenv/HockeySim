"""Reviewable rule proposals. A proposal is never automatically league policy."""
from dataclasses import asdict, dataclass, field, fields
from hashlib import sha256
import json
from math import isfinite

SKATER_ATTRIBUTES = ("skating", "shooting", "passing", "defense", "physicality", "hockey_iq", "stamina", "discipline")
GOALIE_ATTRIBUTES = ("reflexes", "positioning", "glove", "blocking", "rebound_control", "movement", "hockey_iq", "stamina")
POSITIONS = ("C", "LW", "RW", "LD", "RD", "G")


def proposed_weights() -> dict[str, dict[str, float]]:
    return {
        "C": dict(zip(SKATER_ATTRIBUTES, (.17, .19, .23, .12, .07, .14, .05, .03))),
        "LW": dict(zip(SKATER_ATTRIBUTES, (.22, .28, .17, .08, .08, .10, .04, .03))),
        "RW": dict(zip(SKATER_ATTRIBUTES, (.22, .28, .17, .08, .08, .10, .04, .03))),
        "LD": dict(zip(SKATER_ATTRIBUTES, (.13, .08, .14, .31, .14, .13, .04, .03))),
        "RD": dict(zip(SKATER_ATTRIBUTES, (.13, .08, .14, .31, .14, .13, .04, .03))),
        "G": dict(zip(GOALIE_ATTRIBUTES, (.24, .22, .10, .10, .13, .10, .07, .04))),
    }


@dataclass(frozen=True)
class RulesProposal:
    version: str = "proposed-1"
    regular_games: int = 40
    schedule_method: str = "balanced_home_away_round_robin"
    tiebreakers: tuple[str, ...] = ("points", "wins", "regulation_wins", "goal_difference", "goals_for", "franchise_id")
    overtime_minutes: int = 5
    shootout_rounds: int = 3
    attempts_per_minute: float = .95
    scoring_probability: float = .082
    home_advantage: float = .012
    injury_probability: float = .003
    injury_max_games: int = 8
    retirement_start_experience: int = 12
    retirement_probability: float = .06
    exceptional_growth_probability: float = .03
    draft_order: str = "reverse_regular_standings"
    contracts: str = "no_contracts_or_salary_cap"
    pick_trading: bool = False
    trade_window: str = "offseason_only"
    gm_preferences: str = "persisted_identity_seeded_profiles_v1"
    weights: dict[str, dict[str, float]] = field(default_factory=proposed_weights)

    def validate(self) -> None:
        if self.regular_games not in (40, 80):
            raise ValueError("The supported season formats are 40 or 80 games per franchise")
        if self.schedule_method != "balanced_home_away_round_robin":
            raise ValueError("Unsupported schedule method")
        if self.gm_preferences != "persisted_identity_seeded_profiles_v1":
            raise ValueError("Unsupported GM preference policy")
        if tuple(self.tiebreakers) != ("points", "wins", "regulation_wins", "goal_difference", "goals_for", "franchise_id"):
            raise ValueError("Unsupported tiebreaker order")
        if self.draft_order != "reverse_regular_standings" or self.contracts != "no_contracts_or_salary_cap" or self.pick_trading or self.trade_window != "offseason_only":
            raise ValueError("This rules version supports reverse-standings draft order, no contracts/cap, and no pick trading")
        for key, minimum, maximum in (("overtime_minutes", 1, 20), ("shootout_rounds", 1, 10), ("injury_max_games", 1, 30), ("retirement_start_experience", 1, 50)):
            value = getattr(self, key)
            if type(value) is not int or not minimum <= value <= maximum:
                raise ValueError(f"{key} must be an integer from {minimum} to {maximum}")
        for key, minimum, maximum in (("attempts_per_minute", .2, 1.5), ("scoring_probability", .02, .2), ("home_advantage", 0, .08), ("injury_probability", 0, .05), ("retirement_probability", 0, .5), ("exceptional_growth_probability", 0, .2)):
            value = getattr(self, key)
            if isinstance(value, bool) or not isinstance(value, (float, int)) or not isfinite(value) or not minimum <= value <= maximum:
                raise ValueError(f"{key} must be between {minimum} and {maximum}")
        if set(self.weights) != set(POSITIONS):
            raise ValueError("Rating weights must cover every position")
        for position, weights in self.weights.items():
            attributes = GOALIE_ATTRIBUTES if position == "G" else SKATER_ATTRIBUTES
            if set(weights) != set(attributes) or any(not isinstance(value, (int, float)) or not isfinite(value) or value < 0 for value in weights.values()) or abs(sum(weights.values()) - 1) > 1e-8:
                raise ValueError(f"{position} weights must cover its attributes and sum to one")

    def payload(self) -> dict:
        return json.loads(json.dumps(asdict(self)))

    def fingerprint(self) -> str:
        return sha256(json.dumps(self.payload(), sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    @classmethod
    def from_payload(cls, payload: dict) -> "RulesProposal":
        if not isinstance(payload, dict) or set(payload) != {item.name for item in fields(cls)}:
            raise ValueError("Rules payload must contain every proposed field and no unknown fields")
        result = cls(**(payload | {"tiebreakers": tuple(payload["tiebreakers"])}))
        result.validate()
        return result


def weighted_overall(position: str, attributes: dict[str, int], policy: RulesProposal) -> int:
    weights = policy.weights[position]
    if any(type(attributes.get(key)) is not int or not 1 <= attributes[key] <= 99 for key in weights):
        raise ValueError("All required ratings must be integers from 1 to 99")
    return max(1, min(99, int(sum(attributes[key] * weight for key, weight in weights.items()) + .5)))


def game_seed(seed: int, identity: str) -> int:
    return int.from_bytes(sha256(f"{seed}:{identity}".encode()).digest()[:8], "big") % (2 ** 63)
