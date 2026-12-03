"""One deterministic implementation, instantiated independently for every GM."""
from dataclasses import dataclass

from app.agents.interfaces import DraftDecision, PlayerValuation, RosterDecision, TeamEvaluation, TradeNegotiation, TradeProposal


@dataclass(frozen=True)
class ScoutedPlayer:
    id: int
    position: str
    secondary_positions: tuple[str, ...]
    overall: int
    potential: int
    experience: int
    universe: str
    archetype: str = "Balanced"
    consistency: int = 50
    injury_proneness: int = 50


def match_lineup(candidates: dict[str, list[int]]) -> dict[str, int] | None:
    """Find a complete eligible matching rather than greedily consuming backups."""
    slots = sorted(candidates, key=lambda slot: (len(candidates[slot]), slot))
    def choose(index, assigned, used):
        if index == len(slots):
            return assigned.copy()
        slot = slots[index]
        for player_id in candidates[slot]:
            if player_id not in used:
                assigned[slot] = player_id
                result = choose(index + 1, assigned, used | {player_id})
                if result is not None:
                    return result
                assigned.pop(slot)
        return None
    return choose(0, {}, set())


class DeterministicGMAgent:
    def __init__(self, gm_id: int, franchise_id: int, universe: str, philosophy: str, public_attributes: dict[str, int], private_preferences: dict, players: dict[int, ScoutedPlayer], roster_ids: tuple[int, ...], ownership: dict[int, int] | None = None):
        self.gm_id = gm_id
        self.franchise_id = franchise_id
        self.universe = universe
        self.philosophy = philosophy.casefold()
        self.public = public_attributes
        self.private = private_preferences
        self.players = players
        self.roster_ids = roster_ids
        self.ownership = ownership or {}

    def evaluate_team(self, franchise_id: int) -> TeamEvaluation:
        if franchise_id != self.franchise_id:
            raise ValueError("An independent GM evaluates only their own franchise")
        owned = [self.players[player_id] for player_id in self.roster_ids]
        missing = tuple(position for position in ("C", "LW", "RW", "LD", "RD", "G") if not any(position in (player.position, *player.secondary_positions) for player in owned))
        labels = (("rebuild", ("rebuild", "patient")), ("prospect accumulation", ("prospect",)), ("retool", ("retool",)), ("win-now", ("win-now", "win now")), ("veteran preference", ("veteran",)), ("defense-first", ("defens",)), ("offense-first", ("offens",)), ("goaltending emphasis", ("goal",)), ("opportunistic", ("opportun",)), ("loyal", ("loyal",)), ("risk-averse", ("risk-averse", "risk averse", "cautious")), ("aggressive", ("aggress",)))
        strategy = next((label for label, words in labels if any(word in self.philosophy for word in words)), "balanced")
        return TeamEvaluation(franchise_id, missing, strategy)

    def value_player(self, player_id: int) -> PlayerValuation:
        player = self.players[player_id]
        strategy = self.evaluate_team(self.franchise_id).strategy
        developing = strategy in ("rebuild", "prospect accumulation")
        potential_weight = {"rebuild": .45, "prospect accumulation": .6, "retool": .3, "win-now": .08, "veteran preference": .1}.get(strategy, .18) + (self.public.get("analytics", 50) - 50) / 1000
        potential_weight += max(-.1, min(.1, float(self.private.get("prospect_preference", 0)) * .1))
        potential_weight = max(.03, min(.7, potential_weight))
        value = player.overall * (1 - potential_weight) + player.potential * potential_weight
        value -= max(0, player.experience - 8) * (.8 if developing else .4)
        if strategy == "veteran preference":
            value += min(7, player.experience) * .65
        if strategy == "defense-first" and (player.position in ("LD", "RD") or any(word in player.archetype.casefold() for word in ("defens", "shutdown", "two-way"))):
            value += 5
        if strategy == "offense-first" and (player.position in ("C", "LW", "RW") or any(word in player.archetype.casefold() for word in ("sniper", "playmak", "offens"))):
            value += 5
        risk = max(0, min(1, float(self.private.get("risk_aversion", .8 if strategy == "risk-averse" else .25))))
        value -= risk * ((100 - player.consistency) / 15 + player.injury_proneness / 20)
        if strategy == "loyal" and player_id in self.roster_ids:
            value += 4
        if player.position in self.evaluate_team(self.franchise_id).needs:
            value += 8
        if player.position == "G":
            # Six starters and only three bench places make goalie utility
            # marginal: protect a strong starter and useful first backup without
            # rewarding every redundant goalie as another starting upgrade.
            # Rank on playing/development quality, so an exceptional incoming
            # goalie can still displace the incumbent rather than inherit an
            # arbitrary "third goalie" penalty merely for being unowned.
            def goalie_quality(candidate):
                quality = candidate.overall * (1 - potential_weight) + candidate.potential * potential_weight
                quality -= max(0, candidate.experience - 8) * (.8 if developing else .4)
                quality -= risk * ((100 - candidate.consistency) / 15 + candidate.injury_proneness / 20)
                if strategy == "veteran preference":
                    quality += min(7, candidate.experience) * .65
                return round(quality, 6)

            quality = goalie_quality(player)
            incoming = player_id not in self.roster_ids
            goalie_rank = sum(
                goalie_quality(peer) > quality or (goalie_quality(peer) == quality and (incoming or peer.id < player.id))
                for owned in self.roster_ids
                if owned != player_id and (peer := self.players[owned]).position == "G"
            )
            value += 3 if goalie_rank == 0 else 1 if goalie_rank == 1 else 0
            value -= max(0, goalie_rank - 1) * 8
            if strategy == "goaltending emphasis":
                value += 8 if goalie_rank == 0 else 4 if goalie_rank == 1 else 0
        peers = [self.players[owned] for owned in self.roster_ids if self.players[owned].position == player.position and owned != player_id]
        if player_id not in self.roster_ids and peers:
            value += max(-4, min(4, (player.overall - max(peer.overall for peer in peers)) / 3))
        loyalty = max(-10, min(10, float(self.private.get("universe_loyalty", 2))))
        if player.universe.casefold() == self.universe.casefold():
            value += loyalty
        bias = self.private.get("position_bias", {})
        value += max(-10, min(10, float(bias.get(player.position, 0)))) if isinstance(bias, dict) else 0
        # Exact values are internal inputs, never ordinary public API fields.
        return PlayerValuation(player_id, round(value, 3), "Internal strategy, ability, potential, experience and positional fit.")

    def consider_trade(self, proposal: TradeProposal) -> TradeNegotiation:
        if self.franchise_id == proposal.receiving_franchise_id:
            giving, receiving = proposal.requested_player_ids, proposal.offered_player_ids
        elif self.franchise_id == proposal.offering_franchise_id:
            giving, receiving = proposal.offered_player_ids, proposal.requested_player_ids
        else:
            raise ValueError("GM is not a participant in this trade")
        if not giving or not receiving or any(player_id not in self.roster_ids for player_id in giving):
            return TradeNegotiation(proposal, "rejected")
        outgoing = sum(self.value_player(player_id).internal_value for player_id in giving)
        incoming = sum(self.value_player(player_id).internal_value for player_id in receiving)
        threshold = max(.9, min(1.2, float(self.private.get("minimum_trade_ratio", 1.01)) + (self.public.get("trading", 50) - 50) / 2000))
        strategy = self.evaluate_team(self.franchise_id).strategy
        threshold += {"aggressive": -.025, "opportunistic": -.015, "risk-averse": .03, "loyal": .02}.get(strategy, 0)
        projected = (set(self.roster_ids) - set(giving)) | set(receiving)
        if len(projected) > 9:
            return TradeNegotiation(proposal, "rejected")
        candidates = {position: [player_id for player_id in sorted(projected) if position in (self.players[player_id].position, *self.players[player_id].secondary_positions)] for position in ("C", "LW", "RW", "LD", "RD", "G")}
        if match_lineup(candidates) is None:
            return TradeNegotiation(proposal, "rejected")
        if incoming >= outgoing * threshold:
            return TradeNegotiation(proposal, "accepted")
        partner = proposal.offering_franchise_id if self.franchise_id == proposal.receiving_franchise_id else proposal.receiving_franchise_id
        options = sorted((player_id for player_id, owner in self.ownership.items() if owner == partner), key=lambda player_id: (self.value_player(player_id).internal_value, player_id))
        for alternative in options:
            if self.value_player(alternative).internal_value < outgoing * threshold:
                continue
            projected = (set(self.roster_ids) - set(giving)) | {alternative}
            candidates = {position: [player_id for player_id in sorted(projected) if position in (self.players[player_id].position, *self.players[player_id].secondary_positions)] for position in ("C", "LW", "RW", "LD", "RD", "G")}
            if len(projected) <= 9 and match_lineup(candidates) is not None:
                counter = TradeProposal(proposal.offering_franchise_id, proposal.receiving_franchise_id, (alternative,) if self.franchise_id == proposal.receiving_franchise_id else giving, giving if self.franchise_id == proposal.receiving_franchise_id else (alternative,))
                if counter != proposal:
                    return TradeNegotiation(proposal, "countered", counter)
        return TradeNegotiation(proposal, "rejected")

    def choose_roster(self, evaluation: TeamEvaluation) -> RosterDecision:
        if evaluation.franchise_id != self.franchise_id:
            raise ValueError("Roster decision must concern this GM's franchise")
        ordered = sorted(self.roster_ids, key=lambda player_id: (-self.value_player(player_id).internal_value, player_id))
        candidates = {position: [player_id for player_id in ordered if position in (self.players[player_id].position, *self.players[player_id].secondary_positions)] for position in ("C", "LW", "RW", "LD", "RD", "G")}
        matched = match_lineup(candidates)
        if matched is None:
            return RosterDecision((), "A complete eligible lineup is unavailable; commissioner roster action is required.")
        assignments = [(player_id, position) for position, player_id in matched.items()]
        assignments += [(player_id, f"B{index}") for index, player_id in enumerate((p for p in ordered if p not in matched.values()), 1)]
        return RosterDecision(tuple(assignments), "Selected a complete eligible lineup using this GM's roster evaluation.")

    def choose_draft(self, prospect_ids: tuple[int, ...]) -> DraftDecision:
        if not prospect_ids:
            raise ValueError("No commissioner-approved eligible prospects are available")
        prospect = max(prospect_ids, key=lambda player_id: (self.value_player(player_id).internal_value, -player_id))
        return DraftDecision(prospect, "Selected for positional fit and the franchise's development strategy.")
