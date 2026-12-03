"""Derived directory export. Never reads or serializes private GM profiles."""
from io import BytesIO
import json

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import CommissionerActivity, DraftSelection, Franchise, GeneralManager, GeneralManagerTenure, League, LeagueRulesVersion, LeagueSeason, LeagueStory, Player, PlayerInjury, PlayoffSeries, RosterMembership, SeasonAward, SeasonGame, SimulationCheckpoint, TradeNegotiationRecord, WorkflowJob
from app.services.analytics import career_leaders, indexed_statistics
from app.services.league import LeagueService
from app.services.game_summaries import event_game_summaries, summary_standings
from app.simulation.policy import SKATER_ATTRIBUTES, GOALIE_ATTRIBUTES


def literal(value):
    # Prevent spreadsheet formula injection from commissioner-controlled text.
    return "'" + value if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")) else value


def export_league(session: Session, league_id: int) -> BytesIO:
    league = LeagueService(session).require(League, league_id)
    teams = session.scalars(select(Franchise).where(Franchise.league_id == league_id).order_by(Franchise.id)).all()
    team_ids = [t.id for t in teams]
    # Include all past/current affiliated players; unassigned founding players have
    # no league identity yet and are deliberately excluded from league exports.
    players = session.scalars(select(Player).join(RosterMembership).where(RosterMembership.franchise_id.in_(team_ids)).distinct().order_by(Player.id)).all()
    tenure_gm_ids = select(GeneralManagerTenure.gm_id).where(GeneralManagerTenure.franchise_id.in_(team_ids))
    gms = session.scalars(select(GeneralManager).where(or_(GeneralManager.current_franchise_id.in_(team_ids), GeneralManager.id.in_(tenure_gm_ids))).order_by(GeneralManager.id)).all()
    workbook = Workbook()
    workbook.remove(workbook.active)
    directories = [
        ("League Metadata", ["ID", "Name", "Season", "Phase", "Created"], [[league.id, league.name, league.current_season, league.current_phase, league.created_at.isoformat()]]),
        ("Franchise Directory", ["ID", "Name", "Abbreviation", "Conference", "Universe", "Founding season", "Active"], [[t.id, t.name, t.abbreviation, t.conference, t.character_universe, t.founding_season, t.active] for t in teams]),
        ("Player Directory", ["ID", "Name", "Universe", "Position", "OVR", "POT", "Experience", "Status", "Morale", "Consistency", "Injury proneness", "Portrait source", "Portrait license"], [[p.id, p.name, p.character_universe, p.primary_position, p.overall_rating, p.potential_rating, p.league_experience, p.career_status, p.morale, p.consistency, p.injury_proneness, p.portrait_source, p.portrait_license] for p in players]),
        ("General Manager Directory", ["ID", "Name", "Universe", "Franchise ID", "Philosophy", "Experience", "Trading", "Drafting", "Development", "Negotiation", "Analytics", "Leadership", "Risk management"], [[g.id, g.character_name, g.character_universe, g.current_franchise_id, g.archetype, g.executive_experience, *[getattr(g.attributes, k) for k in ("trading", "drafting", "player_development", "negotiation", "analytics", "leadership", "risk_management")]] for g in gms]),
    ]
    seasons = session.scalars(select(LeagueSeason).where(LeagueSeason.league_id == league_id).order_by(LeagueSeason.season)).all()
    season_ids = [season.id for season in seasons]
    season_numbers = {season.id: season.season for season in seasons}
    summaries = event_game_summaries(session, league_id)
    team_rows, skater_rows, goalie_rows = [], [], []
    statistic_keys = ("games", "goals", "assists", "points", "shots", "penalty_minutes", "saves", "goals_allowed", "shots_against", "wins", "save_percentage")
    for season in seasons:
        team_rows.extend([[season.season, row["franchise_id"], *[row[key] for key in ("games", "wins", "losses", "overtime_losses", "points", "goals_for", "goals_against", "goal_difference")]] for row in summary_standings(summaries, season.id)])
        for competition in ("regular", "playoffs"):
            for row in indexed_statistics(session, league_id, competition, season.id):
                target = goalie_rows if row["shots_against"] else skater_rows
                target.append([season.season, competition, row["player_id"], *[row[key] for key in statistic_keys]])
    game_rows = [[game["id"], game["season"], game["competition"], game["game_number"], game["home_id"], game["home_score"], game["away_score"], game["away_id"], game["decision"], game["random_seed"]] for game in summaries]
    memberships = session.scalars(select(RosterMembership).where(RosterMembership.franchise_id.in_(team_ids)).order_by(RosterMembership.id)).all()
    tenures = session.scalars(select(GeneralManagerTenure).where(GeneralManagerTenure.franchise_id.in_(team_ids)).order_by(GeneralManagerTenure.id)).all()
    picks = session.scalars(select(DraftSelection).where(DraftSelection.league_id == league_id).order_by(DraftSelection.season, DraftSelection.selection_number)).all()
    prizes = session.scalars(select(SeasonAward).where(SeasonAward.league_id == league_id).order_by(SeasonAward.season, SeasonAward.id)).all()
    injuries = session.scalars(select(PlayerInjury).where(PlayerInjury.season_id.in_(season_ids)).order_by(PlayerInjury.id)).all()
    series = session.scalars(select(PlayoffSeries).where(PlayoffSeries.season_id.in_(season_ids)).order_by(PlayoffSeries.season_id, PlayoffSeries.round_number, PlayoffSeries.series_number)).all()
    checkpoints = session.scalars(select(SimulationCheckpoint).where(SimulationCheckpoint.league_id == league_id).order_by(SimulationCheckpoint.id)).all()
    rules = session.scalars(select(LeagueRulesVersion).where(LeagueRulesVersion.league_id == league_id).order_by(LeagueRulesVersion.version)).all()
    activity = session.scalars(select(CommissionerActivity).where(CommissionerActivity.league_id == league_id).order_by(CommissionerActivity.id)).all()
    trades = session.scalars(select(TradeNegotiationRecord).where(TradeNegotiationRecord.league_id == league_id).order_by(TradeNegotiationRecord.id)).all()
    jobs = session.scalars(select(WorkflowJob).where(WorkflowJob.league_id == league_id).order_by(WorkflowJob.id)).all()
    stories = session.scalars(select(LeagueStory).where(LeagueStory.league_id == league_id).order_by(LeagueStory.id)).all()
    directories.extend([
        ("Player Attributes", ["Player ID", "Season", "OVR", "POT", "Morale", "Consistency", "Injury proneness", *SKATER_ATTRIBUTES], [[p.id, a.season, a.overall_rating, a.potential_rating, a.morale, a.consistency, a.injury_proneness, *[getattr(a, key) for key in SKATER_ATTRIBUTES]] for p in players for a in sorted(p.attributes, key=lambda row: row.season)]),
        ("Goalie Attributes", ["Player ID", "Season", *GOALIE_ATTRIBUTES], [[p.id, a.season, *[getattr(a, key) for key in GOALIE_ATTRIBUTES]] for p in players for a in sorted(p.goalie_attributes, key=lambda row: row.season)]),
        ("Season Standings", ["Season", "Franchise ID", "GP", "W", "L", "OTL", "PTS", "GF", "GA", "DIFF"], team_rows),
        ("Skater Statistics", ["Season", "Competition", "Player ID", *statistic_keys], skater_rows),
        ("Goalie Statistics", ["Season", "Competition", "Player ID", *statistic_keys], goalie_rows),
        ("Game Results", ["Game ID", "Season", "Competition", "Game no.", "Home ID", "Home goals", "Away goals", "Away ID", "Decision", "Seed"], game_rows),
        ("Playoff History", ["Season", "Round", "Series", "Higher seed ID", "Lower seed ID", "Winner ID"], [[season_numbers[s.season_id], s.round_number, s.series_number, s.home_franchise_id, s.away_franchise_id, s.winner_franchise_id] for s in series]),
        ("Season Metadata", ["Season", "Rules ID", "Seed", "Engine", "Status", "Champion ID"], [[s.season, s.rules_id, s.random_seed, s.engine_version, s.status, s.champion_franchise_id] for s in seasons]),
        ("Roster History", ["ID", "Player ID", "Franchise ID", "Season", "Start", "End", "Status", "Slot"], [[m.id, m.player_id, m.franchise_id, m.season, m.start_date.isoformat(), m.end_date.isoformat() if m.end_date else None, m.roster_status, m.assigned_position] for m in memberships]),
        ("GM Tenures", ["ID", "GM ID", "Franchise ID", "First season", "Last season", "Started", "Ended", "Outcome", "Source"], [[t.id, t.gm_id, t.franchise_id, t.started_season, t.ended_season, t.started_at.isoformat(), t.ended_at.isoformat() if t.ended_at else None, t.end_reason, t.record_source] for t in tenures]),
        ("Draft History", ["Entering season", "Pick", "Franchise ID", "Player ID", "Name at selection", "OVR at selection", "POT at selection"], [[p.season, p.selection_number, p.franchise_id, p.player_id, p.ratings_at_selection["name"], p.ratings_at_selection["overall_rating"], p.ratings_at_selection["potential_rating"]] for p in picks]),
        ("Awards", ["Season", "Competition", "Name", "Player ID", "Franchise ID", "Description"], [[a.season, a.competition, a.name, a.player_id, a.franchise_id, a.description] for a in prizes]),
        ("Career Leaders", ["Competition", "Player ID", *statistic_keys], [[competition, row["player_id"], *[row[key] for key in statistic_keys]] for competition in ("regular", "playoffs") for row in career_leaders(session, league_id, competition)]),
        ("Injury History", ["ID", "Season", "Player ID", "Franchise ID", "Game ID", "Remaining team games", "Description"], [[i.id, season_numbers[i.season_id], i.player_id, i.franchise_id, i.game_id, i.remaining_games, i.description] for i in injuries]),
        ("Simulation Metadata", ["Checkpoint ID", "Season", "Phase", "Created", "Engine", "Seed", "Validation"], [[c.id, c.season, c.phase, c.created_at.isoformat(), c.engine_version, c.random_seed, c.validation_status] for c in checkpoints]),
        ("Rules Versions", ["Version", "Status", "Fingerprint", "Proposal", "Calibration"], [[r.version, r.status, r.fingerprint, json.dumps(r.proposal, ensure_ascii=False), json.dumps(r.calibration_report, ensure_ascii=False)] for r in rules]),
        ("Commissioner Activity", ["ID", "Season", "Event", "Summary", "Created"], [[a.id, a.season, a.event_type, a.summary, a.created_at.isoformat()] for a in activity]),
        ("Trade History", ["ID", "Season", "Offering ID", "Receiving ID", "Offered player IDs", "Requested player IDs", "Parent proposal", "Status", "Public reasoning"], [[t.id, t.season, t.offering_franchise_id, t.receiving_franchise_id, ", ".join(map(str, t.offered_player_ids)), ", ".join(map(str, t.requested_player_ids)), t.parent_id, t.status, t.public_reasoning] for t in trades]),
        ("Workflow Jobs", ["ID", "Season", "Kind", "Status", "Completed stages", "Cancellation requested", "Created", "Updated"], [[job.id, job.season, job.kind, job.status, job.stage_index, job.cancel_requested, job.created_at.isoformat(), job.updated_at.isoformat()] for job in jobs]),
        ("News Archive", ["ID", "Season", "Source receipt ID", "Title", "Body", "Created"], [[story.id, story.season, story.usage_id, story.title, story.body, story.created_at.isoformat()] for story in stories]),
    ])
    for title, headers, rows in directories:
        sheet = workbook.create_sheet(title)
        sheet.append(headers)
        for row in rows:
            sheet.append([literal(value) for value in row])
        for cell in sheet[1]:
            cell.font = Font(color="FFFFFF", bold=True)
            cell.fill = PatternFill("solid", fgColor="173B45")
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for index, column in enumerate(sheet.columns, 1):
            sheet.column_dimensions[get_column_letter(index)].width = min(48, max(14, max(len(str(cell.value or "")) for cell in column) + 2))
    stream = BytesIO()
    workbook.save(stream)
    stream.seek(0)
    return stream
