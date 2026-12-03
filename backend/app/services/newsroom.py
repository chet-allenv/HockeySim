"""Fact-only local reports and rivalry evidence from canonical records."""
from collections import defaultdict
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select

from app.models import AIUsageRecord, DraftSelection, Franchise, LeagueSeason, LeagueStory, PlayoffSeries, SeasonGame, TradeNegotiationRecord
from app.schemas.ai import AIContent


def workflow_report_key(league_id, season, phase):
    return str(uuid5(NAMESPACE_URL, f"hockeysim-report-{league_id}-{season}-{phase}"))


def archive_workflow_report(session, job):
    """Caller owns the transaction. Never generate articles on page load."""
    if job.kind not in ("regular", "playoffs", "offseason"):
        return
    key = workflow_report_key(job.league_id, job.season, job.kind)
    if session.scalar(select(AIUsageRecord.id).where(AIUsageRecord.request_key == key)):
        return
    season = session.scalar(select(LeagueSeason).where(LeagueSeason.league_id == job.league_id, LeagueSeason.season == job.season))
    if not season:
        return
    names = dict(session.execute(select(Franchise.id, Franchise.name).where(Franchise.league_id == job.league_id)).all())
    competition = "regular" if job.kind == "regular" else "playoffs"
    game_ids = list(session.scalars(select(SeasonGame.id).where(SeasonGame.season_id == season.id, SeasonGame.competition == competition, SeasonGame.played_at.is_not(None)).order_by(SeasonGame.game_number)))
    facts = [f"Season {job.season} has {len(game_ids)} recorded {competition} games."]
    references = {"season_id": season.id, "game_ids": game_ids}
    if job.kind == "playoffs" and season.champion_franchise_id:
        facts.append(f"{names[season.champion_franchise_id]} won the season {job.season} championship.")
    if job.kind == "offseason":
        picks = list(session.scalars(select(DraftSelection).where(DraftSelection.league_id == job.league_id, DraftSelection.season == job.season + 1)))
        trades = list(session.scalars(select(TradeNegotiationRecord).where(TradeNegotiationRecord.league_id == job.league_id, TradeNegotiationRecord.season == job.season, TradeNegotiationRecord.status == "completed")))
        facts = [f"Franchises made {len(picks)} draft selections for season {job.season + 1}.", f"{len(trades)} trades completed during season {job.season}.", f"Season {job.season + 1} is ready for the next regular season."]
        references |= {"draft_selection_ids": [pick.id for pick in picks], "trade_ids": [trade.id for trade in trades]}
    from app.services.recap_context import recap_context

    recap_status, error = "ready", None
    try:
        extra_facts, tables = recap_context(session, job.league_id, season, job.kind)
        facts.extend(extra_facts)
    except Exception:
        tables = []
        recap_status, error = "failed", "Could not prepare the detailed recap. Linked official game records remain available."
    recap = {"phase": job.kind, "status": recap_status, "error": error, "tables": tables}
    title = f"Season {job.season}: {job.kind.replace('_', ' ')} report"
    content = AIContent(title=title, body=" ".join(facts), facts=facts, source_game_ids=game_ids[-10:], proposed_characters=[])
    usage = AIUsageRecord(league_id=job.league_id, season=job.season, purpose="league_report", model="deterministic-records-v1", status="complete", request_key=key, reserved_tokens=0, result=content.model_dump(mode="json") | {"authoritative_report": True, "references": references, "recap": recap})
    session.add(usage)
    session.flush()
    session.add(LeagueStory(league_id=job.league_id, season=job.season, usage_id=usage.id, title=title, body=content.body))


def rivalry_evidence(session, league_id):
    pairs = defaultdict(lambda: {"playoff_meetings": 0, "championship_meetings": 0, "completed_trades": 0, "series_ids": [], "trade_ids": []})
    series = session.scalars(select(PlayoffSeries).join(LeagueSeason).where(LeagueSeason.league_id == league_id, PlayoffSeries.winner_franchise_id.is_not(None)))
    for row in series:
        entry = pairs[tuple(sorted((row.home_franchise_id, row.away_franchise_id)))]
        entry["playoff_meetings"] += 1
        entry["championship_meetings"] += int(row.round_number == 3)
        entry["series_ids"].append(row.id)
    trades = session.scalars(select(TradeNegotiationRecord).where(TradeNegotiationRecord.league_id == league_id, TradeNegotiationRecord.status == "completed"))
    for row in trades:
        entry = pairs[tuple(sorted((row.offering_franchise_id, row.receiving_franchise_id)))]
        entry["completed_trades"] += 1
        entry["trade_ids"].append(row.id)
    # Counts are observable indicators, not an invented league rating or rule.
    return [{"franchise_ids": list(pair), **entry} for pair, entry in sorted(pairs.items(), key=lambda item: (-item[1]["playoff_meetings"], -item[1]["championship_meetings"], -item[1]["completed_trades"], item[0]))]
