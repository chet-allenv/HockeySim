from collections import Counter
from random import Random

from app.simulation.interfaces import ScheduledGame


def schedule_games(franchise_ids: list[int], seed: int, games_per_team: int = 80) -> list[ScheduledGame]:
    """Paired home/away rounds: exactly 40 home and away games for 16 teams.

    Proposed balancing rule: complete double round robins followed by a seeded
    selection of additional paired rounds. Opponent frequencies differ by two.
    """
    teams = sorted(franchise_ids)
    if len(teams) < 2 or len(teams) % 2 or len(set(teams)) != len(teams) or games_per_team < 2 or games_per_team % 2:
        raise ValueError("Scheduling requires distinct teams, an even team count, and an even game count")
    rng = Random(seed)
    rng.shuffle(teams)
    rotation = teams[:]
    rounds = []
    for _ in range(len(teams) - 1):
        rounds.append([(rotation[i], rotation[-i - 1]) for i in range(len(teams) // 2)])
        rotation = [rotation[0], rotation[-1], *rotation[1:-1]]
    full, extra = divmod(games_per_team // 2, len(rounds))
    chosen = rounds * full
    order = list(range(len(rounds)))
    rng.shuffle(order)
    chosen += [rounds[i] for i in order[:extra]]
    result = []
    for pair_index, pairings in enumerate(chosen):
        for reverse in (False, True):
            for home, away in pairings:
                if reverse:
                    home, away = away, home
                sequence = pair_index * 2 + int(reverse) + 1
                result.append(ScheduledGame(f"regular-{len(result) + 1:04}", home, away, sequence))
    validate_schedule(result, franchise_ids, games_per_team)
    return result


def validate_schedule(games: list[ScheduledGame], franchise_ids: list[int], games_per_team: int = 80) -> None:
    counts, home_counts, by_round = Counter(), Counter(), {}
    if len({game.game_id for game in games}) != len(games):
        raise ValueError("Duplicate game identifiers")
    for game in games:
        if game.home_franchise_id == game.away_franchise_id or {game.home_franchise_id, game.away_franchise_id} - set(franchise_ids):
            raise ValueError("Invalid schedule opponent")
        counts.update((game.home_franchise_id, game.away_franchise_id))
        home_counts[game.home_franchise_id] += 1
        playing = by_round.setdefault(game.sequence, set())
        if game.home_franchise_id in playing or game.away_franchise_id in playing:
            raise ValueError("A franchise cannot play twice in one schedule round")
        playing.update((game.home_franchise_id, game.away_franchise_id))
    if any(counts[team] != games_per_team or home_counts[team] != games_per_team // 2 for team in franchise_ids):
        raise ValueError("Schedule game or home/away totals do not reconcile")
