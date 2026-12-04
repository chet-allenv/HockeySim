"""In-game league calendar helpers.

Season one begins on September 1, 2000. Each following season begins on the
same month and day in the next in-game year.
"""
from datetime import date, timedelta

FIRST_SEASON_YEAR = 2000
SEASON_START_MONTH = 9
SEASON_START_DAY = 1
REGULAR_SEASON_END_MONTH = 3
REGULAR_SEASON_END_DAY = 31


def season_start_date(season: int) -> date:
    if season < 1:
        raise ValueError("Season numbers start at one")
    return date(FIRST_SEASON_YEAR + season - 1, SEASON_START_MONTH, SEASON_START_DAY)


def regular_season_end_date(season: int) -> date:
    start = season_start_date(season)
    return date(start.year + 1, REGULAR_SEASON_END_MONTH, REGULAR_SEASON_END_DAY)


def schedule_round_date(season: int, round_number: int, round_count: int) -> date:
    """Distribute schedule rounds evenly from September through March."""
    if round_count < 1 or not 1 <= round_number <= round_count:
        raise ValueError("Schedule rounds must be within the season schedule")
    start = season_start_date(season)
    if round_count == 1:
        return start
    span = (regular_season_end_date(season) - start).days
    return start + timedelta(days=(span * (round_number - 1)) // (round_count - 1))
