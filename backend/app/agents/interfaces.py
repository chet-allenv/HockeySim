from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class TeamEvaluation:
    franchise_id: int
    needs: tuple[str, ...]
    strategy: str


@dataclass(frozen=True)
class PlayerValuation:
    player_id: int
    internal_value: float  # Internal only; never a public API response.
    rationale: str


@dataclass(frozen=True)
class TradeProposal:
    offering_franchise_id: int
    receiving_franchise_id: int
    offered_player_ids: tuple[int, ...]
    requested_player_ids: tuple[int, ...]


@dataclass(frozen=True)
class TradeNegotiation:
    proposal: TradeProposal
    status: str
    counterproposal: TradeProposal | None = None


@dataclass(frozen=True)
class RosterDecision:
    assignments: tuple[tuple[int, str], ...]
    rationale: str


@dataclass(frozen=True)
class DraftDecision:
    prospect_id: int
    rationale: str


class GeneralManagerAgent(Protocol):
    gm_id: int
    def evaluate_team(self, franchise_id: int) -> TeamEvaluation: ...
    def value_player(self, player_id: int) -> PlayerValuation: ...
    def consider_trade(self, proposal: TradeProposal) -> TradeNegotiation: ...
    def choose_roster(self, evaluation: TeamEvaluation) -> RosterDecision: ...
    def choose_draft(self, prospect_ids: tuple[int, ...]) -> DraftDecision: ...
