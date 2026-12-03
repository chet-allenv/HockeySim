from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.services.league import DomainError
from app.services.seasons import SeasonService
from app.simulation.policy import GOALIE_ATTRIBUTES, POSITIONS, SKATER_ATTRIBUTES


def fixture_lineup(monkeypatch, injured, backup_goalie=False):
    players = []
    members = []
    for index, slot in enumerate((*POSITIONS, "B1"), 1):
        position = ("G" if backup_goalie else "C") if slot == "B1" else slot
        attributes = SimpleNamespace(season=1, **dict.fromkeys(SKATER_ATTRIBUTES, 75))
        goalie = [SimpleNamespace(season=1, **dict.fromkeys(GOALIE_ATTRIBUTES, 75))] if position == "G" else []
        players.append(SimpleNamespace(id=index, name=f"Synthetic {index}", primary_position=position, secondary_positions=["LW"] if slot == "C" else [], career_status="active", overall_rating=75, attributes=[attributes], goalie_attributes=goalie, archetype="Balanced", morale=50, consistency=50, injury_proneness=50))
        members.append(SimpleNamespace(player_id=index, assigned_position=slot))
    monkeypatch.setattr("app.services.seasons.DirectoryRepository", lambda _: SimpleNamespace(roster=lambda _: members))
    session = Mock()
    session.scalars.side_effect = [injured, players]
    return session, SimpleNamespace(id=1, name="Synthetic Team"), SimpleNamespace(id=1, season=1)


def test_injury_recovery_reassigns_versatile_starter_to_unlock_bench(monkeypatch):
    # LW hurt, starting C can move to LW, reserve C can fill center.
    lineup = SeasonService.lineup(*fixture_lineup(monkeypatch, [2]))
    assert lineup.starters["LW"].id == 1
    assert lineup.starters["C"].id == 7
    assert len({player.id for player in lineup.starters.values()}) == 6


def test_injured_goalie_uses_eligible_healthy_backup(monkeypatch):
    lineup = SeasonService.lineup(*fixture_lineup(monkeypatch, [6], backup_goalie=True))
    assert lineup.starters["G"].id == 7


def test_only_goalie_injured_preserves_state_and_explains_blocker(monkeypatch):
    session, franchise, season = fixture_lineup(monkeypatch, [6])
    with pytest.raises(DomainError, match="healthy starters at G.*play is paused"):
        SeasonService.lineup(session, franchise, season)
    session.add.assert_not_called()
    session.commit.assert_not_called()


def test_existing_v3_season_continues_and_replays(client):
    from uuid import uuid4
    from sqlalchemy import select
    from app.models import League, LeagueSeason, SeasonGame
    from app.schemas.seasons import RunPhase
    from test_full_cycle import build_league

    league, _ = build_league(client)
    service = SeasonService(client.app.state.session_factory)
    service.start(league["id"], "regular", RunPhase(expected_season=1, request_key=uuid4(), seed=17))
    with client.app.state.session_factory() as session:
        season = session.scalar(select(LeagueSeason).where(LeagueSeason.league_id == league["id"]))
        season.engine_version = "event-engine-3"
        game = session.scalar(select(SeasonGame).where(SeasonGame.season_id == season.id).order_by(SeasonGame.game_number))
        service.play(session, session.get(League, league["id"]), season, game)
        game_id = game.id
        assert game.payload["engine_version"] == "event-engine-3"
        session.commit()
    replay = client.post(f"/api/v1/games/{game_id}/replay")
    assert replay.status_code == 200, replay.text
    assert replay.json() == {"matches": True, "engine_version": "event-engine-3"}
