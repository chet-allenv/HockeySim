"""Event-summary queries must reconcile with canonical full-event calculations."""
from dataclasses import replace
from uuid import uuid4

from openpyxl import load_workbook
import pytest
from sqlalchemy import select

from app.exports.workbook import export_league
from app.models import LeagueRulesVersion, LeagueSeason, SeasonGame, utcnow
from app.services.game_summaries import event_game_summaries, summary_standings
from app.simulation.game import PlayedGame, simulate_game
from app.simulation.policy import RulesProposal
from app.simulation.standings import standings
from engine_tests.test_engine import team


@pytest.fixture
def historical_games(client, league, franchise):
    other = client.post("/api/v1/franchises", json={"league_id": league["id"], "name": "Summary Opponent", "abbreviation": "SUM", "conference": franchise["conference"], "character_universe": "Test Universe"}).json()
    teams = [franchise["id"], other["id"]]
    policy = replace(RulesProposal(), scoring_probability=.02, injury_probability=0)
    games = [simulate_game(team(teams[index % 2]), team(teams[1 - index % 2]), index, policy) for index in range(100)]
    assert {game.decision for game in games} == {"regulation", "overtime", "shootout"}
    with client.app.state.session_factory() as session:
        rule = LeagueRulesVersion(league_id=league["id"], version=1, proposal=policy.payload(), fingerprint=policy.fingerprint(), status="approved")
        session.add(rule)
        session.flush()
        seasons = [LeagueSeason(league_id=league["id"], season=number, rules_id=rule.id, random_seed=number, engine_version="event-engine-4", status="regular_running") for number in (1, 2)]
        session.add_all(seasons)
        session.flush()
        for index, game in enumerate(games, 1):
            # Cached-looking payload values must never become score authority.
            session.add(SeasonGame(season_id=seasons[0].id, competition="regular", game_number=index, schedule_round=index, home_franchise_id=game.home_id, away_franchise_id=game.away_id, random_seed=index - 1, played_at=utcnow(), payload=game.payload() | {"home_score": 999, "away_score": 999}))
        session.add(SeasonGame(season_id=seasons[0].id, competition="regular", game_number=101, schedule_round=101, home_franchise_id=teams[0], away_franchise_id=teams[1], random_seed=100))
        session.add(SeasonGame(season_id=seasons[1].id, competition="playoffs", game_number=1, schedule_round=1, home_franchise_id=games[0].home_id, away_franchise_id=games[0].away_id, random_seed=0, played_at=utcnow(), payload=games[0].payload()))
        ids = [row.id for row in seasons]
        session.commit()
    return {"league_id": league["id"], "teams": teams, "games": games, "season_ids": ids}


def test_event_counts_and_historical_standings_exactly_match_full_engine(client, historical_games):
    fixture = historical_games
    with client.app.state.session_factory() as session:
        rows = event_game_summaries(session, fixture["league_id"])
    regular = [row for row in rows if row["season_id"] == fixture["season_ids"][0]]
    assert len(rows) == 102 and len(regular) == 101
    assert [(row["home_score"], row["away_score"]) for row in regular[:-1]] == [game.score() for game in fixture["games"]]
    assert regular[-1]["home_score"] is None and regular[-1]["away_score"] is None
    assert regular[-1]["decision"] == "Scheduled"
    assert summary_standings(rows, fixture["season_ids"][0]) == standings(fixture["teams"], fixture["games"])
    assert summary_standings(rows, fixture["season_ids"][1]) == []


def test_workbook_reconciles_without_reconstructing_event_objects(client, historical_games, monkeypatch):
    fixture = historical_games
    expected = standings(fixture["teams"], fixture["games"])
    def fail(*args, **kwargs):
        pytest.fail("Export reconstructed full historical event objects")
    monkeypatch.setattr(PlayedGame, "from_payload", fail)
    with client.app.state.session_factory() as session:
        workbook = load_workbook(export_league(session, fixture["league_id"]), read_only=True)
    try:
        results = list(workbook["Game Results"].values)[1:]
        assert len(results) == 102
        assert [(row[5], row[6]) for row in results[:100]] == [game.score() for game in fixture["games"]]
        actual = list(workbook["Season Standings"].values)[1:]
        expected_rows = [(1, row["franchise_id"], *[row[key] for key in ("games", "wins", "losses", "overtime_losses", "points", "goals_for", "goals_against", "goal_difference")]) for row in expected]
        assert actual == expected_rows
    finally:
        workbook.close()


def test_summary_reader_does_not_hide_compact_identity_corruption(client, historical_games):
    with client.app.state.session_factory() as session:
        game = session.scalar(select(SeasonGame).where(SeasonGame.played_at.is_not(None)))
        game.payload = game.payload | {"home_id": 9999}
        session.commit()
        with pytest.raises(ValueError, match="identities disagree"):
            event_game_summaries(session, historical_games["league_id"])
