from uuid import uuid4
from datetime import date

import pytest
from sqlalchemy import func, select

from app.models import DevelopmentReview, DraftProspect, DraftSelection, Franchise, GeneralManager, GeneralManagerPrivateProfile, League, LeagueOperation, LeagueRulesVersion, LeagueSeason, Player, RosterMembership, SeasonGame, TradeNegotiationRecord
from app.services.league import DomainError, identity
from app.services.offseason import OffseasonService
from app.services.trades import TradeService
from app.simulation.game import ENGINE_VERSION
from app.simulation.policy import RulesProposal
from conftest import gm_payload, player_payload
from test_trades import trading_teams


def test_autonomous_market_resumes_accepted_trade_without_repeating_it(client, league, monkeypatch):
    teams = trading_teams(client, league)
    with client.app.state.session_factory() as session:
        for index, team in enumerate(teams):
            gm = session.scalar(select(GeneralManager).where(GeneralManager.current_franchise_id == team['id']))
            session.get(GeneralManagerPrivateProfile, gm.id).preferences = {'minimum_trade_ratio': .9, 'universe_loyalty': 0, 'position_bias': {'C': -10 if index == 0 else 10, 'RW': 10 if index == 0 else -10}}
            bench = session.scalar(select(RosterMembership).where(RosterMembership.franchise_id == team['id'], RosterMembership.assigned_position == 'B2', RosterMembership.end_date.is_(None)))
            session.get(Player, bench.player_id).primary_position = 'RW'
        session.add(LeagueOperation(league_id=league['id'], season=1, action='offseason', request_key=str(uuid4()), result={'stage': 'development_review'}))
        session.commit()
    execute = TradeService.execute
    with monkeypatch.context() as patch:
        patch.setattr(TradeService, 'execute', lambda *args: (_ for _ in ()).throw(RuntimeError('simulated interruption')))
        with client.app.state.session_factory() as session, pytest.raises(RuntimeError):
            TradeService(session).run_autonomous_market(league['id'])
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(TradeNegotiationRecord)) == 1
        assert session.scalar(select(TradeNegotiationRecord)).status == 'accepted'
        assert TradeService.execute is execute
        assert TradeService(session).run_autonomous_market(league['id']) == {'proposals': 1, 'completed': 1}
        count = session.scalar(select(func.count()).select_from(RosterMembership))
        session.rollback()
        assert TradeService(session).run_autonomous_market(league['id']) == {'proposals': 1, 'completed': 1}
        assert session.scalar(select(func.count()).select_from(RosterMembership)) == count


def reviewed_draft_league(client):
    league = client.post('/api/v1/leagues', json={'name': 'Reviewed draft tests'}).json()
    teams = []
    for number in range(16):
        team = client.post('/api/v1/franchises', json={'league_id': league['id'], 'name': f'Reviewed Club {number}', 'abbreviation': f'R{number:02d}', 'conference': 'East' if number < 8 else 'West', 'character_universe': 'Test Universe'}).json()
        assert client.post('/api/v1/general-managers', json=gm_payload(character_name=f'Reviewed GM {number}', current_franchise_id=team['id'])).status_code == 201
        for index, slot in enumerate(('C', 'LW', 'RW', 'LD', 'RD', 'G', 'B1', 'B2', 'B3')):
            payload = player_payload(f'Reviewed Player {number}-{index}', slot if index < 6 else 'C', franchise_id=team['id'], assigned_position=slot)
            assert client.post('/api/v1/players', json=payload).status_code == 201
        teams.append(team)
    with client.app.state.session_factory() as session:
        session.get(League, league['id']).current_phase = 'offseason'
        rules = LeagueRulesVersion(league_id=league['id'], version=1, proposal=RulesProposal().payload(), fingerprint=RulesProposal().fingerprint(), status='approved')
        session.add(rules)
        session.flush()
        season = LeagueSeason(league_id=league['id'], season=1, rules_id=rules.id, random_seed=42, engine_version=ENGINE_VERSION, status='offseason_running')
        session.add(season)
        session.flush()
        session.add(LeagueOperation(league_id=league['id'], season=1, action='offseason', request_key=str(uuid4()), result={'stage': 'development_review'}))
        for index in range(8):
            session.add(SeasonGame(season_id=season.id, competition='regular', game_number=index + 1, schedule_round=1, home_franchise_id=teams[index * 2]['id'], away_franchise_id=teams[index * 2 + 1]['id'], random_seed=index))
        for index, team in enumerate(teams):
            profile = player_payload(f'Reviewed Rookie {index}', 'C')
            profile['attributes']['season'] = 2
            session.add(DraftProspect(league_id=league['id'], season=2, eligible_franchise_id=team['id'], identity_key=identity(profile['name'], profile['character_universe']), profile=profile, status='approved'))
        session.commit()
    return league, teams


def test_reviewed_draft_is_legal_atomic_and_idempotent_without_ai(client):
    league, teams = reviewed_draft_league(client)
    with client.app.state.session_factory() as session:
        summary = OffseasonService(session).automate_reviewed_draft(league['id'])
        assert summary['draft_selections'] == 16
        before = list(session.scalars(select(DraftSelection.id)))
        assert len(before) == 16
        for team in teams:
            roster = session.scalars(select(RosterMembership).where(RosterMembership.franchise_id == team['id'], RosterMembership.end_date.is_(None))).all()
            assert len(roster) == 9
            assert {'C', 'LW', 'RW', 'LD', 'RD', 'G'} <= {row.assigned_position for row in roster}
        session.rollback()
        assert OffseasonService(session).automate_reviewed_draft(league['id']) == summary
        assert list(session.scalars(select(DraftSelection.id))) == before


def test_missing_reviewed_pool_rolls_back_every_pick_and_release(client):
    league, teams = reviewed_draft_league(client)
    with client.app.state.session_factory() as session:
        # The last team in the computed order fails after earlier teams planned
        # their picks; the enclosing transaction must preserve every roster.
        service = OffseasonService(session)
        final_team = service.draft_order(session.get(League, league['id']))[-1]
        prospect = session.scalar(select(DraftProspect).where(DraftProspect.eligible_franchise_id == final_team))
        prospect.status = 'proposed'
        session.commit()
        with pytest.raises(DomainError, match='no player was released'):
            service.automate_reviewed_draft(league['id'])
        assert session.scalar(select(func.count()).select_from(DraftSelection)) == 0
        assert session.scalar(select(func.count()).select_from(RosterMembership).where(RosterMembership.end_date.is_(None))) == 144
        assert session.scalar(select(func.count()).select_from(RosterMembership)) == 144


def test_multiple_starter_retirements_plan_established_free_agency_with_the_draft(client):
    league, teams = reviewed_draft_league(client)
    free_ids = []
    for position in ('LW', 'RW'):
        response = client.post('/api/v1/players', json=player_payload(f'Established depth {position}', position))
        assert response.status_code == 201, response.text
        free_ids.append(response.json()['id'])
    with client.app.state.session_factory() as session:
        season = session.scalar(select(LeagueSeason).where(LeagueSeason.league_id == league['id']))
        retiring = list(session.scalars(select(RosterMembership.player_id).where(RosterMembership.franchise_id == teams[0]['id'], RosterMembership.assigned_position.in_(('LW', 'RW')), RosterMembership.end_date.is_(None))))
        for player_id in retiring:
            session.add(DevelopmentReview(season_id=season.id, player_id=player_id, proposal={'retire': True}))
        for player_id in free_ids:
            session.add(RosterMembership(player_id=player_id, franchise_id=teams[1]['id'], season=1, assigned_position='B1', roster_status='inactive', start_date=date.today(), end_date=date.today()))
        session.commit()
        summary = OffseasonService(session).automate_reviewed_draft(league['id'])
        assert summary['draft_recovery_signings'] == 2
        roster = list(session.scalars(select(RosterMembership).where(RosterMembership.franchise_id == teams[0]['id'], RosterMembership.end_date.is_(None))))
        assert len(roster) == 9
        assert set(free_ids) <= {member.player_id for member in roster}
        assert not set(retiring) & {member.player_id for member in roster}
        assert {'C', 'LW', 'RW', 'LD', 'RD', 'G'} <= {member.assigned_position for member in roster}
        assert session.scalar(select(func.count()).select_from(DraftSelection)) == 16
