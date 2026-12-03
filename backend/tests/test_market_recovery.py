from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.models import CommissionerActivity, GeneralManager, GeneralManagerPrivateProfile, GeneralManagerTenure, League, LeagueOperation, RosterMembership, TradeNegotiationRecord
from app.services.league import DomainError
from app.services.trades import TradeService
from conftest import gm_payload, player_payload
from test_trades import proposal, trading_teams


def persist_market(client, league, trades):
    with client.app.state.session_factory() as session:
        session.add(LeagueOperation(league_id=league['id'], season=1, action='offseason', request_key=str(uuid4()), result={'stage': 'development_review', 'market_trade_ids': [trade['id'] for trade in trades]}))
        session.commit()


@pytest.mark.parametrize('status', ['proposed', 'accepted'])
@pytest.mark.parametrize('drift', ['membership', 'gm', 'lineup'])
def test_stale_market_offer_is_rejected_without_moving_players_and_retry_is_stable(client, league, status, drift):
    teams = trading_teams(client, league)
    trade, bench = proposal(client, league, teams)
    persist_market(client, league, [trade])
    prefix = f"/api/v1/leagues/{league['id']}/trades/{trade['id']}"
    if status == 'accepted':
        assert client.post(f'{prefix}/negotiate').json()['status'] == 'accepted'
    if drift == 'membership':
        roster = client.get(f"/api/v1/franchises/{teams[0]['id']}/roster").json()
        assignments = [{'player_id': member['player_id'], 'membership_id': member['id'], 'assigned_position': 'B2' if member['assigned_position'] == 'B1' else 'B1' if member['assigned_position'] == 'B2' else member['assigned_position']} for member in roster]
        assert client.put(f"/api/v1/franchises/{teams[0]['id']}/lineup", json={'assignments': assignments}).status_code == 200
    elif drift == 'gm':
        candidate = client.post('/api/v1/general-managers', json=gm_payload(character_name='Replacement executive')).json()
        with client.app.state.session_factory() as session:
            tenure = session.scalar(select(GeneralManagerTenure).where(GeneralManagerTenure.franchise_id == teams[0]['id'], GeneralManagerTenure.ended_at.is_(None)))
            expected = tenure.id
        assert client.put(f"/api/v1/franchises/{teams[0]['id']}/general-manager", json={'gm_id': candidate['id'], 'expected_tenure_id': expected}).status_code == 200
    else:
        roster = client.get(f"/api/v1/franchises/{teams[0]['id']}/roster").json()
        goalie = next(member for member in roster if member['assigned_position'] == 'G')
        assert client.post(f"/api/v1/leagues/{league['id']}/free-agents/release", json={'player_id': goalie['player_id'], 'expected_membership_id': goalie['id']}).status_code == 200
    with client.app.state.session_factory() as session:
        before = list(session.scalars(select(RosterMembership.id)))
        session.rollback()
        assert TradeService(session).run_autonomous_market(league['id']) == {'proposals': 1, 'completed': 0}
        record = session.get(TradeNegotiationRecord, trade['id'])
        assert record.status == 'rejected' and 'No players moved' in record.public_reasoning
        assert list(session.scalars(select(RosterMembership.id))) == before
        activity_count = session.scalar(select(func.count()).select_from(CommissionerActivity))
        session.rollback()
        assert TradeService(session).run_autonomous_market(league['id']) == {'proposals': 1, 'completed': 0}
        assert list(session.scalars(select(RosterMembership.id))) == before
        assert session.scalar(select(func.count()).select_from(CommissionerActivity)) == activity_count


def test_accepted_market_offer_is_rejected_if_current_valuations_no_longer_support_it(client, league):
    teams = trading_teams(client, league)
    trade, _ = proposal(client, league, teams)
    persist_market(client, league, [trade])
    prefix = f"/api/v1/leagues/{league['id']}/trades/{trade['id']}"
    assert client.post(f'{prefix}/negotiate').json()['status'] == 'accepted'
    with client.app.state.session_factory() as session:
        gm = session.scalar(select(GeneralManager).where(GeneralManager.current_franchise_id == teams[0]['id']))
        profile = session.get(GeneralManagerPrivateProfile, gm.id)
        profile.preferences = profile.preferences | {'minimum_trade_ratio': 1.2}
        session.commit()
        assert TradeService(session).run_autonomous_market(league['id']) == {'proposals': 1, 'completed': 0}
        assert session.get(TradeNegotiationRecord, trade['id']).status == 'rejected'
        assert session.scalar(select(func.count()).select_from(RosterMembership)) == 18


def test_missing_active_gm_is_not_hidden_as_a_stale_offer_rejection(client, league):
    teams = trading_teams(client, league)
    trade, _ = proposal(client, league, teams)
    persist_market(client, league, [trade])
    with client.app.state.session_factory() as session:
        gm = session.scalar(select(GeneralManager).where(GeneralManager.current_franchise_id == teams[0]['id']))
        gm.current_franchise_id, gm.job_status = None, 'unassigned'
        session.commit()
        with pytest.raises(DomainError, match='needs an active GM'):
            TradeService(session).run_autonomous_market(league['id'])
        assert session.get(TradeNegotiationRecord, trade['id']).status == 'proposed'


def test_counteroffer_descendant_is_resumed_and_counted_once(client, league):
    teams = trading_teams(client, league)
    trade, bench = proposal(client, league, teams)
    persist_market(client, league, [trade])
    payload = {'offering_franchise_id': teams[0]['id'], 'receiving_franchise_id': teams[1]['id'], 'offered_player_ids': [bench[0]['player_id']], 'requested_player_ids': [bench[1]['player_id']], 'parent_id': trade['id'], 'request_key': str(uuid4())}
    response = client.post(f"/api/v1/leagues/{league['id']}/trades", json=payload)
    assert response.status_code == 201, response.text
    child = response.json()
    with client.app.state.session_factory() as session:
        assert TradeService(session).run_autonomous_market(league['id']) == {'proposals': 1, 'completed': 1}
        assert session.get(TradeNegotiationRecord, trade['id']).status == 'countered'
        assert session.get(TradeNegotiationRecord, child['id']).status == 'completed'
        before = list(session.scalars(select(RosterMembership.id)))
        session.rollback()
        assert TradeService(session).run_autonomous_market(league['id']) == {'proposals': 1, 'completed': 1}
        assert list(session.scalars(select(RosterMembership.id))) == before


def test_market_continues_an_independent_valid_offer_after_rejecting_a_stale_one(client, league):
    first_pair = trading_teams(client, league)
    with client.app.state.session_factory() as session:
        session.get(League, league['id']).current_phase = 'setup'
        session.commit()
    other_pair = []
    for number in (2, 3):
        team = client.post('/api/v1/franchises', json={'league_id': league['id'], 'name': f'Recovery Club {number}', 'abbreviation': f'R{number}', 'conference': 'East', 'character_universe': 'Test Universe'}).json()
        response = client.post('/api/v1/general-managers', json=gm_payload(character_name=f'Recovery GM {number}', current_franchise_id=team['id']))
        assert response.status_code == 201, response.text
        gm = response.json()
        with client.app.state.session_factory() as session:
            session.get(GeneralManagerPrivateProfile, gm['id']).preferences = {'minimum_trade_ratio': .9, 'universe_loyalty': 0}
            session.commit()
        for slot in ('C', 'LW', 'RW', 'LD', 'RD', 'G', 'B1', 'B2', 'B3'):
            response = client.post('/api/v1/players', json=player_payload(f'Recovery Player {number}-{slot}', 'C' if slot.startswith('B') else slot, franchise_id=team['id'], assigned_position=slot))
            assert response.status_code == 201, response.text
        other_pair.append(team)
    with client.app.state.session_factory() as session:
        session.get(League, league['id']).current_phase = 'offseason'
        session.commit()
    first, bench = proposal(client, league, first_pair)
    second, _ = proposal(client, league, other_pair)
    persist_market(client, league, [first, second])
    assert client.post(f"/api/v1/leagues/{league['id']}/free-agents/release", json={'player_id': bench[0]['player_id'], 'expected_membership_id': bench[0]['id']}).status_code == 200
    with client.app.state.session_factory() as session:
        assert TradeService(session).run_autonomous_market(league['id']) == {'proposals': 2, 'completed': 1}
        assert session.get(TradeNegotiationRecord, first['id']).status == 'rejected'
        assert session.get(TradeNegotiationRecord, second['id']).status == 'completed'
