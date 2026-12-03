import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.models import CommissionerActivity, Franchise, GeneralManager, GeneralManagerPrivateProfile, GeneralManagerTenure, League, LeagueOperation
from app.services.gm_careers import GMCareerService, Performance, contextual_strategy
from app.services.league import DomainError, write_transaction
from conftest import gm_payload


def test_strategy_uses_results_and_roster_trajectory_while_preserving_specialists():
    young = [SimpleNamespace(overall_rating=73, potential_rating=90, league_experience=2)]
    mature = [SimpleNamespace(overall_rating=80, potential_rating=81, league_experience=10)]
    losses = [Performance(3, 80, .2)]
    wins = [Performance(3, 80, .7)]
    assert contextual_strategy('Balanced', {}, young, losses)[0] == 'prospect accumulation'
    assert contextual_strategy('Balanced', {}, mature, losses)[0] == 'rebuild'
    assert contextual_strategy('Balanced', {}, mature, wins)[0] == 'win-now'
    assert contextual_strategy('Defense-first', {}, mature, losses)[0] == 'defense-first'
    assert contextual_strategy('Balanced', {}, young, [Performance(3, 4, 0)])[0] == 'balanced'


def employment_league(client, league, teams=1, candidates=1):
    franchises = []
    for index in range(teams):
        response = client.post('/api/v1/franchises', json={'league_id': league['id'], 'name': f'Career Club {index}', 'abbreviation': f'C{index}', 'conference': 'East', 'character_universe': 'Test Universe'})
        assert response.status_code == 201, response.text
        team = response.json()
        assert client.post('/api/v1/general-managers', json=gm_payload(character_name=f'Incumbent {index}', current_franchise_id=team['id'])).status_code == 201
        franchises.append(team)
    for index in range(candidates):
        assert client.post('/api/v1/general-managers', json=gm_payload(character_name=f'Approved candidate {index}')).status_code == 201
    with client.app.state.session_factory() as session:
        stored = session.get(League, league['id'])
        stored.current_phase = 'offseason'
        stored.current_season = 3
        session.add(LeagueOperation(league_id=league['id'], season=3, action='offseason', request_key=str(uuid4()), result={'stage': 'development_review'}))
        for profile in session.scalars(select(GeneralManagerPrivateProfile)):
            profile.preferences = profile.preferences | {'internal_notes': 'PRIVATE_CAREER_MARKER'}
        session.commit()
    return franchises


def poor_history(self, league, teams):
    return {team.id: [Performance(season, 80, .2) for season in (3, 2, 1)] for team in teams}


def test_employment_is_bounded_historical_private_and_idempotent(client, league, monkeypatch):
    employment_league(client, league, teams=3, candidates=3)
    monkeypatch.setattr(GMCareerService, 'performance_history', poor_history)
    with client.app.state.session_factory() as session:
        summary = GMCareerService(session).run(league['id'])
        assert summary['replacements'] == 2
        assert len(summary['strategies']) == 3
        assert session.scalar(select(func.count()).select_from(GeneralManager).where(GeneralManager.job_status == 'active')) == 3
        assert session.scalar(select(func.count()).select_from(GeneralManagerTenure).where(GeneralManagerTenure.ended_at.is_(None))) == 3
        closed = session.scalars(select(GeneralManagerTenure).where(GeneralManagerTenure.ended_at.is_not(None))).all()
        assert len(closed) == 2 and all(tenure.ended_season == 3 and tenure.end_reason == 'replaced' for tenure in closed)
        # This fixture has no recorded games. Employment management cannot
        # manufacture experience; advancement credits actual participation.
        assert all(session.get(GeneralManager, tenure.gm_id).executive_experience == 0 for tenure in closed)
        public = json.dumps(summary) + ' '.join(session.scalars(select(CommissionerActivity.summary)))
        assert 'PRIVATE_CAREER_MARKER' not in public and 'points_fraction' not in public and 'patience' not in public
        counts = (session.scalar(select(func.count()).select_from(GeneralManagerTenure)), session.scalar(select(func.count()).select_from(CommissionerActivity)))
        session.rollback()
        assert GMCareerService(session).run(league['id']) == summary
        assert counts == (session.scalar(select(func.count()).select_from(GeneralManagerTenure)), session.scalar(select(func.count()).select_from(CommissionerActivity)))


def test_short_tenure_is_retained_and_persistent_strategy_records_context(client, league, monkeypatch):
    teams = employment_league(client, league)
    monkeypatch.setattr(GMCareerService, 'performance_history', poor_history)
    with client.app.state.session_factory() as session:
        tenure = session.scalar(select(GeneralManagerTenure).where(GeneralManagerTenure.franchise_id == teams[0]['id']))
        tenure.started_season = 2
        session.commit()
        summary = GMCareerService(session).run(league['id'])
        assert summary['replacements'] == 0
        gm = session.scalar(select(GeneralManager).where(GeneralManager.current_franchise_id == teams[0]['id']))
        context = session.get(GeneralManagerPrivateProfile, gm.id).preferences['contextual_strategy']
        assert context == {'season': 3, 'franchise_id': teams[0]['id'], 'strategy': 'retool'}
        assert gm.archetype == 'Balanced'
        assert gm.executive_experience == 0


def test_no_available_replacement_keeps_incumbent_and_never_invents_a_gm(client, league, monkeypatch):
    employment_league(client, league, candidates=0)
    monkeypatch.setattr(GMCareerService, 'performance_history', poor_history)
    with client.app.state.session_factory() as session:
        assert GMCareerService(session).run(league['id'])['replacements'] == 0
        assert session.scalar(select(func.count()).select_from(GeneralManager)) == 1
        assert session.scalar(select(func.count()).select_from(GeneralManagerTenure)) == 1


def test_expected_tenure_is_checked_before_replacement(client, league):
    teams = employment_league(client, league)
    with client.app.state.session_factory() as session:
        with pytest.raises(DomainError, match='expected executive appointment changed'):
            with write_transaction(session):
                GMCareerService(session).replace(session.get(League, league['id']), session.get(Franchise, teams[0]['id']), session.scalar(select(GeneralManager).where(GeneralManager.job_status == 'unassigned')), 999)
        assert session.scalar(select(func.count()).select_from(GeneralManagerTenure)) == 1
