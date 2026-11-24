"""Sparse 51-season archive fixture, not a claim of 51 full simulated seasons."""
from dataclasses import replace
from io import BytesIO
import json

from openpyxl import load_workbook
from sqlalchemy import select

from app.models import LeagueRulesVersion, LeagueSeason, PlayerGameStatistics, SeasonGame, utcnow
from app.simulation.game import ENGINE_VERSION, RatedPlayer, TeamLineup, player_statistics, simulate_game
from app.simulation.policy import RulesProposal, SKATER_ATTRIBUTES, GOALIE_ATTRIBUTES, POSITIONS
from app.simulation.standings import aggregate_players
from conftest import player_payload


def test_51_season_archive_retains_events_careers_and_export(client, league, franchise):
    other = client.post('/api/v1/franchises', json={"league_id": league['id'], "name": "Other Test Franchise", "abbreviation": "OTH", "conference": "Test West", "character_universe": "Test Universe"}).json()
    lineups = []
    for team in (franchise, other):
        starters = {}
        for position in POSITIONS:
            response = client.post('/api/v1/players', json=player_payload(f"Archive fixture {team['id']} {position}", position, franchise_id=team['id'], assigned_position=position))
            assert response.status_code == 201, response.text
            player = response.json()
            starters[position] = RatedPlayer(player['id'], position, dict.fromkeys(SKATER_ATTRIBUTES, 75), dict.fromkeys(GOALIE_ATTRIBUTES, 76) if position == 'G' else {})
        lineups.append(TeamLineup(team['id'], starters))
    policy = replace(RulesProposal(), injury_probability=0)
    played = []
    with client.app.state.session_factory() as session, session.begin():
        rules = LeagueRulesVersion(league_id=league['id'], version=1, proposal=policy.payload(), fingerprint=policy.fingerprint())
        session.add(rules)
        session.flush()
        for number in range(1, 52):
            season = LeagueSeason(league_id=league['id'], season=number, rules_id=rules.id, random_seed=number, engine_version=ENGINE_VERSION, status='regular_running')
            session.add(season)
            session.flush()
            result = simulate_game(*lineups, number, policy)
            played.append(result)
            game = SeasonGame(season_id=season.id, competition='regular', game_number=1, schedule_round=1, home_franchise_id=franchise['id'], away_franchise_id=other['id'], random_seed=number, payload=result.payload(), played_at=utcnow())
            session.add(game)
            session.flush()
            statistics = player_statistics(result)
            for player_id, franchise_id, goalie in result.participants:
                session.add(PlayerGameStatistics(game_id=game.id, player_id=player_id, franchise_id=franchise_id, is_goalie=goalie, data=statistics[player_id]))
    prefix = f"/api/v1/leagues/{league['id']}"
    assert len(client.get(f'{prefix}/seasons').json()) == 51
    assert client.get(f'{prefix}/history/careers').json() == aggregate_players(played)
    first = client.get(f'{prefix}/seasons/1/games').json()[0]
    assert client.get(f"/api/v1/games/{first['id']}/events").json()['events'] == json.loads(json.dumps(played[0].payload()['events']))
    export = client.get(f'{prefix}/export')
    assert export.status_code == 200
    workbook = load_workbook(BytesIO(export.content))
    assert workbook['Season Metadata'].max_row == 52
    assert workbook['Game Results'].max_row == 52
    assert workbook['Player Attributes'].max_row == 13
    assert workbook['Goalie Attributes'].max_row == 3
    assert 'private' not in ' '.join(workbook.sheetnames).lower()
