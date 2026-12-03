"""Recap persistence, history, and failure recovery without simulating seasons."""
import json
from types import SimpleNamespace

from sqlalchemy import select

from app.models import AIUsageRecord, LeagueRulesVersion, LeagueSeason
from app.schemas.ai import AIContent
from app.services.broadcast import recover_recaps
from app.services.newsroom import archive_workflow_report
from app.services.optional_ai import ProviderResult
from app.simulation.policy import RulesProposal


def archive(client, league_id, champion_id):
    with client.app.state.session_factory() as session:
        policy = RulesProposal()
        rule = LeagueRulesVersion(league_id=league_id, version=1, proposal=policy.payload(),
                                  fingerprint=policy.fingerprint(), status="approved")
        session.add(rule)
        session.flush()
        for number, phase in enumerate(("regular", "playoffs", "offseason"), 1):
            season = LeagueSeason(league_id=league_id, season=number, rules_id=rule.id, random_seed=1,
                                  engine_version="event-engine-3", status="offseason_complete",
                                  champion_franchise_id=champion_id if phase != "regular" else None)
            session.add(season)
            session.flush()
            archive_workflow_report(session, SimpleNamespace(league_id=league_id, season=number, kind=phase))
        session.commit()


class MockCommentator:
    def __init__(self, *, broken=False):
        self.broken = broken
        self.contexts = []

    def generate(self, prompt, context, settings):
        self.contexts.append(json.loads(context))
        assert "Greek hockey commentator" in prompt
        if self.broken:
            raise TimeoutError("internal provider details")
        body = {"subtitle": "The league turns the page", "opening": "Ella re, here we go.",
                "sections": [{"heading": topic, "body": "Editorial analysis of the record."}
                             for topic in ("The team", "The bench", "What comes next")],
                "predictions": ["The competition could tighten."], "closing": "See you at the rink."}
        return ProviderResult(AIContent(title="At the final horn", body=json.dumps(body), facts=[],
                                       source_game_ids=[], proposed_characters=[]), 130, 70)


def test_phase_archives_and_editorial_retry_preserve_official_records(client, league, franchise):
    archive(client, league["id"], franchise["id"])
    prefix = f"/api/v1/leagues/{league['id']}/stories"
    reports = client.get(prefix).json()
    assert [story["recap"]["phase"] for story in reports] == ["offseason", "playoffs", "regular"]
    playoff = client.get(prefix, params={"recap_phase": "playoffs", "recap_season": 2}).json()[0]
    assert any(table["title"] == "Championship history" for table in playoff["recap"]["tables"])
    path = f'{prefix}/{playoff["id"]}/recap'
    assert client.post(path).json()["status"] == "unavailable"
    client.app.state.ai_provider = MockCommentator(broken=True)
    failed = client.post(path).json()
    assert failed["status"] == "failed"
    assert failed["tables"] == playoff["recap"]["tables"]
    assert "internal provider details" not in failed["error"]
    provider = MockCommentator()
    client.app.state.ai_provider = provider
    ready = client.post(path).json()
    assert ready["status"] == "complete"
    assert len(ready["sections"]) == 3
    assert provider.contexts[0]["previous_coverage"][0]["phase"] == "regular"
    assert client.post(path).json() == ready
    assert len(provider.contexts) == 1
    persisted = client.get(prefix, params={"recap_phase": "playoffs"}).json()[0]
    assert persisted["body"] == playoff["body"]
    assert persisted["recap"] == ready
    with client.app.state.session_factory() as session:
        attempts = session.scalars(select(AIUsageRecord).where(AIUsageRecord.purpose == "broadcast_recap")
                                   .order_by(AIUsageRecord.id)).all()
        assert [attempt.status for attempt in attempts] == ["failed", "complete"]
        assert attempts[-1].output_tokens == 70


def test_recap_recovery_marks_interrupted_attempts_retryable(client, league, franchise):
    archive(client, league["id"], franchise["id"])
    factory = client.app.state.session_factory
    with factory() as session:
        report = session.scalar(select(AIUsageRecord).where(AIUsageRecord.purpose == "league_report"))
        report.result = report.result | {"recap": report.result["recap"] | {"status": "pending"}}
        report_id = report.id
        session.commit()
    recover_recaps(factory)
    with factory() as session:
        assert session.get(AIUsageRecord, report_id).result["recap"]["status"] == "failed"
