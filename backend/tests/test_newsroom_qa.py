"""Independent tests of persisted factual articles, provenance and exports."""
from types import SimpleNamespace
from uuid import uuid4

from openpyxl import load_workbook
import pytest
from sqlalchemy import func, select

from app.exports.workbook import export_league
from app.models import AIUsageRecord, Franchise, GeneralManagerPrivateProfile, LeagueRulesVersion, LeagueSeason, LeagueStory, PlayoffSeries, SeasonGame, TradeNegotiationRecord, WorkflowJob, utcnow
from app.services.checkpoints import CheckpointService
from app.services.newsroom import archive_workflow_report
from app.simulation.game import simulate_game
from app.simulation.policy import RulesProposal
from conftest import gm_payload
from engine_tests.test_engine import team


@pytest.fixture
def news_fixture(client, league, franchise):
    other = client.post("/api/v1/franchises", json={"league_id": league["id"], "name": "Synthetic Other", "abbreviation": "OTH", "conference": franchise["conference"], "character_universe": "Test Universe"}).json()
    with client.app.state.session_factory() as session:
        policy = RulesProposal()
        rules = LeagueRulesVersion(league_id=league["id"], version=1, proposal=policy.payload(), fingerprint=policy.fingerprint(), status="approved")
        session.add(rules)
        session.flush()
        season = LeagueSeason(league_id=league["id"], season=1, rules_id=rules.id, engine_version="event-engine-3", random_seed=71, status="playoffs_complete", champion_franchise_id=franchise["id"])
        session.add(season)
        session.flush()
        game = SeasonGame(season_id=season.id, competition="playoffs", game_number=1, schedule_round=3, home_franchise_id=franchise["id"], away_franchise_id=other["id"], random_seed=71, played_at=utcnow(), payload=simulate_game(team(franchise["id"]), team(other["id"]), 71, policy, playoff=True).payload())
        session.add(game)
        series = PlayoffSeries(season_id=season.id, round_number=3, series_number=1, home_franchise_id=franchise["id"], away_franchise_id=other["id"], winner_franchise_id=franchise["id"])
        session.add(series)
        trades = []
        for status in ("completed", "proposed", "rejected"):
            trade = TradeNegotiationRecord(league_id=league["id"], season=1, offering_franchise_id=franchise["id"], receiving_franchise_id=other["id"], offered_player_ids=[], requested_player_ids=[], expected_memberships={}, request_key=str(uuid4()), status=status)
            session.add(trade)
            trades.append(trade)
        session.flush()
        result = {"league_id": league["id"], "team_name": franchise["name"], "season_id": season.id, "game_id": game.id, "series_id": series.id, "completed_trade_id": trades[0].id}
        session.commit()
    return result


def test_archived_champion_report_is_idempotent_factual_and_referenced(client, news_fixture):
    value = news_fixture
    job = SimpleNamespace(league_id=value["league_id"], season=1, kind="playoffs")
    with client.app.state.session_factory() as session:
        archive_workflow_report(session, job)
        archive_workflow_report(session, job)
        session.commit()
        assert session.scalar(select(func.count()).select_from(LeagueStory)) == 1
        usage = session.scalar(select(AIUsageRecord))
        assert usage.reserved_tokens == 0 and usage.model == "deterministic-records-v1"
        assert value["team_name"] + " won the season 1 championship." in usage.result["body"]
        assert usage.result["references"]["game_ids"] == [value["game_id"]]
        assert usage.result["references"]["season_id"] == value["season_id"]
    for _ in range(2):
        stories = client.get(f"/api/v1/leagues/{value['league_id']}/stories").json()
        assert len(stories) == 1
        assert stories[0]["source"] == "Recorded league events"
        assert stories[0]["source_game_ids"] == [value["game_id"]]
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(LeagueStory)) == 1
        assert session.scalar(select(func.count()).select_from(AIUsageRecord)) == 1


def test_offseason_report_and_rivalries_exclude_uncompleted_trades(client, news_fixture):
    value = news_fixture
    with client.app.state.session_factory() as session:
        archive_workflow_report(session, SimpleNamespace(league_id=value["league_id"], season=1, kind="offseason"))
        session.commit()
        usage = session.scalar(select(AIUsageRecord))
        assert usage.result["references"]["trade_ids"] == [value["completed_trade_id"]]
        assert "1 trades completed" in usage.result["body"]
        assert "3 trades" not in usage.result["body"]
        before = (session.scalar(select(func.count()).select_from(LeagueStory)), session.scalar(select(func.count()).select_from(AIUsageRecord)))
    for _ in range(2):
        evidence = client.get(f"/api/v1/leagues/{value['league_id']}/rivalries").json()
        assert len(evidence) == 1
        assert evidence[0]["playoff_meetings"] == 1
        assert evidence[0]["championship_meetings"] == 1
        assert evidence[0]["completed_trades"] == 1
        assert evidence[0]["series_ids"] == [value["series_id"]]
        assert evidence[0]["trade_ids"] == [value["completed_trade_id"]]
    with client.app.state.session_factory() as session:
        after = (session.scalar(select(func.count()).select_from(LeagueStory)), session.scalar(select(func.count()).select_from(AIUsageRecord)))
    assert before == after


def test_news_and_jobs_export_omit_private_payloads(client, news_fixture):
    value = news_fixture
    with client.app.state.session_factory() as session:
        franchise = session.scalar(select(Franchise).where(Franchise.league_id == value["league_id"]))
        team_id = franchise.id
    gm = client.post("/api/v1/general-managers", json=gm_payload(current_franchise_id=team_id)).json()
    with client.app.state.session_factory() as session:
        session.get(GeneralManagerPrivateProfile, gm["id"]).preferences = {"secret": "PRIVATE_PROFILE_SENTINEL"}
        session.add(WorkflowJob(league_id=value["league_id"], season=1, kind="offseason", request_key=str(uuid4()), status="blocked", payload={"secret": "PRIVATE_JOB_PAYLOAD_SENTINEL"}, result={"secret": "PRIVATE_JOB_RESULT_SENTINEL"}))
        archive_workflow_report(session, SimpleNamespace(league_id=value["league_id"], season=1, kind="playoffs"))
        session.commit()
        workbook = load_workbook(export_league(session, value["league_id"]), read_only=True)
    try:
        assert "News Archive" in workbook.sheetnames and "Workflow Jobs" in workbook.sheetnames
        assert len(workbook.sheetnames) == len(set(workbook.sheetnames)) == 24
        cells = str([row for sheet in workbook for row in sheet.iter_rows(values_only=True)])
        assert value["team_name"] in cells
        assert "PRIVATE_PROFILE_SENTINEL" not in cells
        assert "PRIVATE_JOB_PAYLOAD_SENTINEL" not in cells
        assert "PRIVATE_JOB_RESULT_SENTINEL" not in cells
    finally:
        workbook.close()


def test_legacy_checkpoint_records_actual_engine_and_seed(client, news_fixture):
    service = CheckpointService(client.app.state.session_factory, client.app.state.settings.data_dir)
    checkpoint = service.create(news_fixture["league_id"], 1, "end_playoffs", seed=999)
    assert checkpoint.engine_version == "event-engine-3"
    assert checkpoint.random_seed == 71
    assert checkpoint.validation_status == "verified"
    restored, report = service.restore_copy(news_fixture["league_id"], checkpoint.id)
    assert restored.is_file() and report["valid"]
