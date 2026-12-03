"""Independent privacy and crash-retry checks for contextual GM careers."""
import json
from types import SimpleNamespace
from uuid import uuid4

from openpyxl import load_workbook
import pytest
from sqlalchemy import select

from app.exports.workbook import export_league
from app.models import GeneralManager, GeneralManagerPrivateProfile, League
from app.services.gm_careers import GMCareerService, Performance
from app.services.offseason import OffseasonService
from app.services.trades import gm_agent
from app.services.workflows import WorkflowService
from test_gm_careers import employment_league


def winning_history(self, league, teams):
    return {team.id: [Performance(3, 80, .7)] for team in teams}


def test_contextual_strategy_affects_current_agent_but_private_inputs_stay_hidden(client, league, monkeypatch):
    teams = employment_league(client, league, candidates=0)
    monkeypatch.setattr(GMCareerService, "performance_history", winning_history)
    with client.app.state.session_factory() as session:
        summary = GMCareerService(session).run(league["id"])
        gm = session.scalar(select(GeneralManager).where(GeneralManager.current_franchise_id == teams[0]["id"]))
        assert gm_agent(session, teams[0]["id"]).evaluate_team(teams[0]["id"]).strategy == "win-now"
        assert gm.archetype == "Balanced"
        # Context belongs to one franchise and one offseason, not all future
        # appointments or regular-season decisions.
        session.get(League, league["id"]).current_phase = "regular_season"
        session.flush()
        assert gm_agent(session, teams[0]["id"]).evaluate_team(teams[0]["id"]).strategy == "balanced"
        session.rollback()
        book = load_workbook(export_league(session, league["id"]), read_only=True)
        exported = str([row for sheet in book for row in sheet.iter_rows(values_only=True)])
        book.close()
    public = json.dumps(summary) + client.get("/api/v1/general-managers").text + exported
    assert "PRIVATE_CAREER_MARKER" not in public
    assert "contextual_strategy" not in public
    assert "minimum_trade_ratio" not in public and "patience" not in public


def test_career_stage_retry_does_not_credit_experience_before_advancement(client, league, monkeypatch):
    employment_league(client, league, candidates=0)
    monkeypatch.setattr(GMCareerService, "performance_history", winning_history)
    monkeypatch.setattr(OffseasonService, "prepare_development", lambda *_: [])
    original = GMCareerService.run
    attempts = 0
    def commit_then_interrupt(careers, league_id):
        nonlocal attempts
        result = original(careers, league_id)
        attempts += 1
        if attempts == 1:
            raise RuntimeError("Synthetic interruption after career transaction committed")
        return result
    monkeypatch.setattr(GMCareerService, "run", commit_then_interrupt)
    workflow = WorkflowService(client.app.state.session_factory, client.app.state.settings)
    job = SimpleNamespace(kind="offseason", season=3, league_id=league["id"], stage_index=0, payload={"seed": 7}, request_key=str(uuid4()), id=-1)
    with pytest.raises(RuntimeError, match="after career transaction"):
        workflow.execute_stage(job, "development")
    result = workflow.execute_stage(job, "development")
    assert len(result["gm_management"]["strategies"]) == 1
    with client.app.state.session_factory() as session:
        gm = session.scalar(select(GeneralManager))
        # Experience is credited only by the advancement transaction.
        assert gm.executive_experience == 0
        assert session.get(GeneralManagerPrivateProfile, gm.id).preferences["contextual_strategy"]["strategy"] == "win-now"
