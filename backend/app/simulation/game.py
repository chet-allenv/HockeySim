"""Seeded event-level hockey. Scores and every statistic derive from events."""
from collections import Counter
from dataclasses import asdict, dataclass
from random import Random

from app.simulation.policy import POSITIONS, RulesProposal

ENGINE_VERSION = "event-engine-5"
SUPPORTED_ENGINE_VERSIONS = frozenset(("event-engine-3", "event-engine-4", ENGINE_VERSION))


def shot_opportunity_weight(player: "RatedPlayer", reserve: bool = False) -> float:
    """Give all skater positions access to shots; compress rating-based skew.

    Engine 4 multiplied forwards by 1.25 and defense by .65, before applying
    shooting. That concentrated goals among a small set of forwards. Engine 5
    uses a mild shooting preference, independent of position, with a modest
    workload discount for reserves. This is not a scoring cap.
    """
    shooting = player.attributes["shooting"]
    return max(.5, 1 + (shooting - 75) / 100) * (.9 if reserve else 1)


def assist_probabilities() -> tuple[float, float]:
    """Return primary/secondary assist chances for the engine-5 scoring model."""
    return .75, .45


@dataclass(frozen=True)
class RatedPlayer:
    id: int
    position: str
    attributes: dict[str, int]
    goalie_attributes: dict[str, int]
    archetype: str = "Balanced"
    morale: int = 50
    consistency: int = 50
    injury_proneness: int = 50


@dataclass(frozen=True)
class TeamLineup:
    id: int
    starters: dict[str, RatedPlayer]
    bench: tuple[RatedPlayer, ...] = ()

    def validate(self):
        if set(self.starters) != set(POSITIONS):
            raise ValueError("Six eligible starting positions are required")
        ids = [p.id for p in self.starters.values()] + [p.id for p in self.bench]
        if len(ids) > 9 or len(set(ids)) != len(ids):
            raise ValueError("Lineup has duplicate players or exceeds nine players")
        if not self.starters["G"].goalie_attributes:
            raise ValueError("Goalie ratings are required")

    def skaters(self) -> list[RatedPlayer]:
        return [p for slot, p in self.starters.items() if slot != "G"]


@dataclass(frozen=True)
class HockeyEvent:
    sequence: int
    second: int
    kind: str
    franchise_id: int
    player_id: int | None = None
    goalie_id: int | None = None
    assists: tuple[int, ...] = ()
    strength: str = "even"
    successful: bool = False
    duration: int = 0


@dataclass(frozen=True)
class PlayedGame:
    home_id: int
    away_id: int
    events: tuple[HockeyEvent, ...]
    participants: tuple[tuple[int, int, bool], ...]  # player, franchise, goalie
    decision: str

    def score(self) -> tuple[int, int]:
        scores = Counter(event.franchise_id for event in self.events if event.kind in ("goal", "shootout_decision"))
        return scores[self.home_id], scores[self.away_id]

    @property
    def winner_id(self) -> int:
        home, away = self.score()
        if home == away:
            raise ValueError("A completed game cannot end tied")
        return self.home_id if home > away else self.away_id

    def payload(self) -> dict:
        return {"home_id": self.home_id, "away_id": self.away_id, "decision": self.decision, "participants": list(self.participants), "events": [asdict(event) for event in self.events]}

    @classmethod
    def from_payload(cls, payload: dict) -> "PlayedGame":
        return cls(payload["home_id"], payload["away_id"], tuple(HockeyEvent(**(event | {"assists": tuple(event["assists"])})) for event in payload["events"]), tuple(tuple(participant) for participant in payload["participants"]), payload["decision"])


def simulate_game(home: TeamLineup, away: TeamLineup, seed: int, policy: RulesProposal, playoff: bool = False, *, engine_version: str = ENGINE_VERSION) -> PlayedGame:
    if engine_version == "event-engine-3":
        from app.simulation.legacy_v3 import simulate_game as legacy_simulate
        return legacy_simulate(home, away, seed, policy, playoff)
    if engine_version == "event-engine-4":
        from app.simulation.legacy_v4 import simulate_game as legacy_simulate
        return legacy_simulate(home, away, seed, policy, playoff)
    if engine_version != ENGINE_VERSION:
        raise ValueError("Unsupported simulation engine version")
    home.validate()
    away.validate()
    if home.id == away.id or {p.id for p in [*home.starters.values(), *home.bench]} & {p.id for p in [*away.starters.values(), *away.bench]}:
        raise ValueError("Opponents and player identities must be distinct")
    rng = Random(seed)
    form = {player.id: rng.uniform(-1, 1) * (100 - player.consistency) / 10 + (player.morale - 50) / 25 for team in (home, away) for player in (*team.starters.values(), *team.bench)}
    events: list[HockeyEvent] = []
    participants = {(p.id, team.id, slot == "G") for team in (home, away) for slot, p in team.starters.items()}
    penalties: dict[int, list[tuple[int, int]]] = {home.id: [], away.id: []}
    penalty_until: dict[int, int] = {}
    goals = Counter()

    def emit(second, kind, team, player=None, **kwargs):
        events.append(HockeyEvent(len(events) + 1, second, kind, team.id, player.id if player else None, **kwargs))
        if player:
            participants.add((player.id, team.id, player.id == team.starters["G"].id))

    reserve_ids = {p.id for team in (home, away) for p in team.bench}

    def stamina_adjustment(player: RatedPlayer, second: int, goalie: bool = False) -> float:
        # Centered at the calibration roster. Low endurance matters progressively
        # through regulation and overtime; reserves carry a smaller workload.
        ratings = player.goalie_attributes if goalie else player.attributes
        workload = .65 if player.id in reserve_ids else 1.0
        return (ratings["stamina"] - 75) * min(second / 3600, 1.5) * .18 * workload

    def minute(start: int, sudden_death: bool = False) -> bool:
        actions = []
        for team, opponent in ((home, away), (away, home)):
            penalties[team.id] = [(until, player_id) for until, player_id in penalties[team.id] if until > start]
            discipline = sum(p.attributes["discipline"] for p in team.skaters()) / 5
            available_penalty_candidates = [player for player in team.skaters() if penalty_until.get(player.id, 0) <= start]
            if rng.random() < .025 * (125 - discipline) / 50 and available_penalty_candidates:
                player = rng.choice(available_penalty_candidates)
                actions.append((start, "penalty", team, opponent, player))
            pressure = (sum(p.attributes["passing"] + p.attributes["skating"] + .35 * (p.attributes["physicality"] - 75) + stamina_adjustment(p, start) for p in team.skaters()) - sum(p.attributes["defense"] + p.attributes["hockey_iq"] + .35 * (p.attributes["physicality"] - 75) + stamina_adjustment(p, start) for p in opponent.skaters())) / 5000
            strength_factor = max(.5, 1 + .13 * (len(penalties[opponent.id]) - len(penalties[team.id])))
            attempts = policy.attempts_per_minute * strength_factor * max(.7, 1 + pressure)
            count = int(attempts) + int(rng.random() < attempts % 1)
            for _ in range(count):
                reserves = [p for p in team.bench if p.position != "G"]
                skaters = [player for player in team.skaters() + reserves if penalty_until.get(player.id, 0) <= start]
                if not skaters:
                    continue
                weights = [shot_opportunity_weight(p, reserve=p in reserves) for p in skaters]
                player = rng.choices(skaters, weights=weights)[0]
                actions.append((start + rng.randrange(60), "attempt", team, opponent, player))
        actions.sort(key=lambda action: action[0])
        for second, kind, team, opponent, player in actions:
            for franchise_id in (team.id, opponent.id):
                penalties[franchise_id] = [(until, player_id) for until, player_id in penalties[franchise_id] if until > second]
            if kind == "penalty":
                penalties[team.id].append((second + 120, player.id))
                penalty_until[player.id] = second + 120
                emit(second, "penalty", team, player, duration=2)
                continue
            if penalty_until.get(player.id, 0) > second:
                continue
            defense = sum(p.attributes["defense"] + stamina_adjustment(p, second) for p in opponent.skaters()) / 5
            block = max(.05, min(.3, .12 + (defense - 75) / 500))
            if rng.random() < block:
                emit(second, "blocked_shot", team, player)
                continue
            if rng.random() < .28 - (player.attributes["shooting"] - 75) / 500:
                emit(second, "missed_shot", team, player)
                continue
            goalie = opponent.starters["G"]
            # Save technique, lateral movement, rebound positioning and anticipation
            # all contribute; stamina changes sustained effectiveness over time.
            goalie_quality = sum(goalie.goalie_attributes[key] * weight for key, weight in (("reflexes", .23), ("positioning", .21), ("glove", .12), ("blocking", .12), ("rebound_control", .14), ("movement", .11), ("hockey_iq", .07))) + form[goalie.id] + stamina_adjustment(goalie, second, goalie=True)
            attack = .55 * player.attributes["shooting"] + .2 * player.attributes["hockey_iq"] + .25 * player.attributes["skating"] + form[player.id] + stamina_adjustment(player, second)
            advantage = len(penalties[opponent.id]) - len(penalties[team.id])
            strength = "power_play" if advantage > 0 else "short_handed" if advantage < 0 else "even"
            probability = policy.scoring_probability * max(.35, 1 + (attack - goalie_quality) / 85 + (75 - defense) / 250 + advantage * .15)
            if team.id == home.id:
                probability *= 1 + policy.home_advantage
            if "sniper" in player.archetype.casefold():
                probability *= 1.04
            if rng.random() >= min(.4, probability):
                emit(second, "save", team, player, goalie_id=goalie.id, strength=strength)
                continue
            helpers = [p for p in [*team.skaters(), *team.bench] if p.id != player.id and p.position != "G" and penalty_until.get(p.id, 0) <= second]
            assists = []
            for chance in assist_probabilities():
                if helpers and rng.random() < chance:
                    helper = rng.choices(helpers, weights=[p.attributes["passing"] for p in helpers])[0]
                    assists.append(helper.id)
                    helpers.remove(helper)
                    participants.add((helper.id, team.id, False))
            emit(second, "goal", team, player, goalie_id=goalie.id, assists=tuple(assists), strength=strength)
            goals[team.id] += 1
            if advantage > 0 and penalties[opponent.id]:
                _, returning = penalties[opponent.id].pop(0)
                penalty_until[returning] = second
            if sudden_death:
                return True
        return False

    for index in range(60):
        minute(index * 60)
    decision = "regulation"
    elapsed = 3600
    if goals[home.id] == goals[away.id]:
        decision = "overtime"
        for index in range(1000 if playoff else policy.overtime_minutes):
            elapsed = 3600 + index * 60
            if minute(elapsed, True):
                break
        else:
            if playoff:
                raise ValueError("Playoff overtime failed to resolve within the safety limit")
        if goals[home.id] == goals[away.id]:
            decision = "shootout"
            shootout = Counter()
            for round_index in range(1000):
                for team, opponent in ((home, away), (away, home)):
                    shooter = sorted(team.skaters(), key=lambda p: (-p.attributes["shooting"], p.id))[round_index % 5]
                    goalie = opponent.starters["G"]
                    chance = max(.1, min(.65, .3 + (shooter.attributes["shooting"] - goalie.goalie_attributes["reflexes"]) / 200))
                    successful = rng.random() < chance
                    emit(3600 + policy.overtime_minutes * 60 + round_index * 2 + (team.id == away.id), "shootout_attempt", team, shooter, goalie_id=goalie.id, successful=successful)
                    shootout[team.id] += int(successful)
                remaining = max(0, policy.shootout_rounds - round_index - 1)
                if (round_index + 1 >= policy.shootout_rounds and shootout[home.id] != shootout[away.id]) or abs(shootout[home.id] - shootout[away.id]) > remaining:
                    winner = home if shootout[home.id] > shootout[away.id] else away
                    emit(3602 + policy.overtime_minutes * 60 + round_index * 2, "shootout_decision", winner)
                    break
            else:
                raise ValueError("Shootout failed to resolve within the safety limit")
    last_second = max(3600, max((event.second for event in events), default=elapsed))
    for team in (home, away):
        for player in team.starters.values():
            probability = policy.injury_probability * (150 - (player.goalie_attributes if player.id == team.starters["G"].id else player.attributes)["stamina"]) / 75 * (player.injury_proneness + 25) / 75
            if rng.random() < probability:
                emit(last_second + 1, "injury", team, player, duration=rng.randint(1, policy.injury_max_games))
    result = PlayedGame(home.id, away.id, tuple(events), tuple(sorted(participants)), decision)
    validate_game(result)
    return result


def player_statistics(game: PlayedGame) -> dict[int, dict[str, int]]:
    stats = {player_id: {key: 0 for key in ("games", "goals", "assists", "points", "shots", "penalty_minutes", "saves", "goals_allowed", "shots_against", "wins", "power_play_goals", "short_handed_goals")} for player_id, _, _ in game.participants}
    for player_id in stats:
        stats[player_id]["games"] = 1
    for event in game.events:
        if event.kind in ("goal", "save"):
            stats[event.player_id]["shots"] += 1
            stats[event.goalie_id]["shots_against"] += 1
        if event.kind == "goal":
            stats[event.player_id]["goals"] += 1
            stats[event.player_id]["points"] += 1
            stats[event.goalie_id]["goals_allowed"] += 1
            if event.strength in ("power_play", "short_handed"):
                stats[event.player_id][f"{event.strength}_goals"] += 1
            for helper in event.assists:
                stats[helper]["assists"] += 1
                stats[helper]["points"] += 1
        if event.kind == "save":
            stats[event.goalie_id]["saves"] += 1
        if event.kind == "penalty":
            stats[event.player_id]["penalty_minutes"] += event.duration
    for player_id, team_id, goalie in game.participants:
        if goalie and team_id == game.winner_id:
            stats[player_id]["wins"] = 1
    return stats


def validate_game(game: PlayedGame) -> None:
    home, away = game.score()
    if home == away or game.decision not in ("regulation", "overtime", "shootout"):
        raise ValueError("Invalid game decision")
    members = {player_id: (team_id, goalie) for player_id, team_id, goalie in game.participants}
    if len(members) != len(game.participants) or any(sum(goalie and team_id == franchise_id for _, team_id, goalie in game.participants) != 1 for franchise_id in (game.home_id, game.away_id)):
        raise ValueError("Game participants require unique player identities and one goalie per franchise")
    prior_second = -1
    for index, event in enumerate(game.events, 1):
        if event.kind not in ("goal", "save", "penalty", "blocked_shot", "missed_shot", "shootout_attempt", "shootout_decision", "injury"):
            raise ValueError("Unknown hockey event")
        if event.sequence != index or event.second < prior_second or event.franchise_id not in (game.home_id, game.away_id):
            raise ValueError("Event sequence, time or ownership is invalid")
        prior_second = event.second
        if event.player_id is not None and (event.player_id not in members or members[event.player_id][0] != event.franchise_id):
            raise ValueError("Event player does not belong to the scoring/acting franchise")
        if event.kind in ("goal", "save"):
            if event.goalie_id not in members or not members[event.goalie_id][1] or members[event.goalie_id][0] == event.franchise_id:
                raise ValueError("A shot requires an opposing goalie")
        if len(set(event.assists)) != len(event.assists) or len(event.assists) > 2 or event.player_id in event.assists:
            raise ValueError("Goal assists must be distinct from the scorer")
        if any(helper not in members or members[helper][0] != event.franchise_id for helper in event.assists):
            raise ValueError("Assists must belong to the scoring team")
    shootout = [event for event in game.events if event.kind == "shootout_decision"]
    if len(shootout) != int(game.decision == "shootout"):
        raise ValueError("Shootout team-goal adjustment is inconsistent")
    if shootout:
        attempts = Counter(event.franchise_id for event in game.events if event.kind == "shootout_attempt" and event.successful)
        winner = shootout[0].franchise_id
        loser = game.away_id if winner == game.home_id else game.home_id
        if attempts[winner] <= attempts[loser]:
            raise ValueError("Shootout winner must follow its recorded attempts")
    stats = player_statistics(game)
    if sum(s["goals"] for s in stats.values()) + len(shootout) != home + away:
        raise ValueError("Player and team goals do not reconcile")
    if sum(s["shots"] for s in stats.values()) != sum(s["saves"] + s["goals_allowed"] for s in stats.values()):
        raise ValueError("Shots, saves and goals allowed do not reconcile")
