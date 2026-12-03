"""Build recap tables from committed game and league records."""
from collections import Counter, defaultdict

from sqlalchemy import select

from app.models import (
    CommissionerActivity, DevelopmentReview, DraftSelection, Franchise, GeneralManager, GeneralManagerTenure, LeagueSeason,
    Player, PlayerGameStatistics, PlayerInjury, PlayoffSeries, RosterMembership, SeasonAward, SeasonGame,
    TradeNegotiationRecord,
)
from app.services.analytics import indexed_statistics
from app.services.seasons import SeasonService
from app.simulation.game import PlayedGame
from app.simulation.standings import standings


def table(title, columns, rows):
    return {"title": title, "columns": columns, "rows": list(rows)}


def recap_context(session, league_id, season, phase):
    clubs = {club.id: club for club in session.scalars(select(Franchise).where(Franchise.league_id == league_id))}

    def club(club_id):
        return clubs[club_id].name if club_id in clubs else f"Franchise {club_id}"

    def player(player_id):
        value = session.get(Player, player_id) if player_id else None
        return value.name if value else f"Player {player_id}"

    def gm(gm_id):
        value = session.get(GeneralManager, gm_id) if gm_id else None
        return value.character_name if value else None

    history = list(session.scalars(select(LeagueSeason).where(
        LeagueSeason.league_id == league_id, LeagueSeason.season <= season.season,
        LeagueSeason.champion_franchise_id.is_not(None),
    ).order_by(LeagueSeason.season.desc())))
    titles = Counter(row.champion_franchise_id for row in history)
    tables = [table("Championship history", ["Season", "Champion"],
                    ((row.season, club(row.champion_franchise_id)) for row in history))]
    facts = []
    competition = "regular" if phase == "regular" else "playoffs"

    if phase == "regular":
        ranked = standings(SeasonService.season_team_ids(session, season.id), SeasonService.completed_games(session, season.id))
        conferences = defaultdict(list)
        for row in ranked:
            team = clubs.get(row["franchise_id"])
            conferences[team.conference if team else None].append(row)
        preview = []
        for conference, rows in sorted(conferences.items(), key=lambda item: item[0] or ""):
            columns = ["Team", "GP", "W", "L", "OTL", "PTS", "GF", "GA", "DIFF", "Qualified"]
            keys = ("games", "wins", "losses", "overtime_losses", "points", "goals_for", "goals_against", "goal_difference")
            tables.append(table(f"{conference or 'Conference'} standings", columns, (
                (club(row["franchise_id"]), *(row[key] for key in keys), "Yes" if rank < 4 else "No")
                for rank, row in enumerate(rows)
            )))
            if len(rows) >= 4:
                preview.extend((conference, club(rows[high]["franchise_id"]), club(rows[low]["franchise_id"]))
                               for high, low in ((0, 3), (1, 2)))
        if ranked:
            leader = ranked[0]
            facts.append(f'{club(leader["franchise_id"])} finished first in the regular season with {leader["points"]} points.')
        tables.append(table("First-round matchups", ["Conference", "Higher seed", "Lower seed"], preview))

    if phase == "playoffs":
        clincher = None
        series = session.scalars(select(PlayoffSeries).where(PlayoffSeries.season_id == season.id)
                                 .order_by(PlayoffSeries.round_number, PlayoffSeries.series_number))
        for group in series:
            games = list(session.scalars(select(SeasonGame).where(SeasonGame.series_id == group.id, SeasonGame.played_at.is_not(None))
                                         .order_by(SeasonGame.game_number)))
            rows = []
            wins = Counter()
            for number, game in enumerate(games, 1):
                played = PlayedGame.from_payload(game.payload)
                home, away = played.score()
                wins[game.home_franchise_id if home > away else game.away_franchise_id] += 1
                scoring = [event for event in played.events if event.kind == "goal" and event.franchise_id == played.winner_id]
                losing_score = min(home, away)
                decisive_goal = scoring[losing_score] if len(scoring) > losing_score else None
                scorer = player(decisive_goal.player_id) if decisive_goal else None
                rows.append((number, club(game.home_franchise_id), home, away, club(game.away_franchise_id), played.decision, scorer, game.id))
                if group.round_number == 3 and group.winner_franchise_id == played.winner_id and wins[played.winner_id] == 4:
                    clincher = game
                    facts.append(f"Championship clincher: {club(played.winner_id)} won {max(home, away)}–{losing_score} ({played.decision})."
                                 + (f" {scorer} scored the game-winning goal." if scorer else ""))
            heading = {1: "First round", 2: "Conference final", 3: "Championship final"}[group.round_number]
            tables.append(table(f"{heading}: {club(group.home_franchise_id)} vs. {club(group.away_franchise_id)}",
                                ["Game", "Home", "H", "A", "Away", "Decision", "Winning goal", "Game ID"], rows))
            if group.winner_franchise_id:
                runner_up = next(team for team in (group.home_franchise_id, group.away_franchise_id) if team != group.winner_franchise_id)
                facts.append(f'{heading}: {club(group.winner_franchise_id)} defeated {club(runner_up)} {wins[group.winner_franchise_id]}–{wins[runner_up]}.')
        if season.champion_franchise_id:
            champion = season.champion_franchise_id
            facts.insert(0, f"{club(champion)} won the Season {season.season} championship, the franchise's title number {titles[champion]}.")
            if clincher is not None:
                tenure = session.scalar(select(GeneralManagerTenure).where(
                    GeneralManagerTenure.franchise_id == champion, GeneralManagerTenure.started_season <= season.season,
                    GeneralManagerTenure.started_at <= clincher.played_at,
                    (GeneralManagerTenure.ended_at.is_(None) | (GeneralManagerTenure.ended_at > clincher.played_at)),
                ).order_by(GeneralManagerTenure.started_at.desc()).limit(1))
                if tenure:
                    facts.append(f"{gm(tenure.gm_id)} was the recorded general manager at the championship clincher.")
            contributions = defaultdict(Counter)
            for row in session.scalars(select(PlayerGameStatistics).join(SeasonGame).where(
                SeasonGame.season_id == season.id, SeasonGame.competition == "playoffs",
                PlayerGameStatistics.franchise_id == champion,
            )):
                contributions[row.player_id].update({"games": 1, "points": row.data.get("points", 0), "wins": row.data.get("wins", 0)})
            tables.append(table(f"{club(champion)} championship contributors", ["Player", "GP", "PTS", "Goalie wins"], (
                (player(player_id), totals["games"], totals["points"], totals["wins"])
                for player_id, totals in sorted(contributions.items(), key=lambda item: (-item[1]["points"], -item[1]["wins"], item[0]))
            )))
        injuries = session.scalars(select(PlayerInjury).where(PlayerInjury.season_id == season.id,
            PlayerInjury.game_id.in_(select(SeasonGame.id).where(SeasonGame.season_id == season.id, SeasonGame.competition == "playoffs")))
            .order_by(PlayerInjury.game_id, PlayerInjury.id))
        tables.append(table("Recorded playoff injuries", ["Player", "Team", "Game ID", "Report"],
                            ((player(row.player_id), club(row.franchise_id), row.game_id, row.description) for row in injuries)))

    if phase in ("regular", "playoffs"):
        affiliations = defaultdict(set)
        goalies = set()
        for player_id, franchise_id, is_goalie in session.execute(select(
            PlayerGameStatistics.player_id, PlayerGameStatistics.franchise_id, PlayerGameStatistics.is_goalie,
        ).join(SeasonGame).where(SeasonGame.season_id == season.id, SeasonGame.competition == competition).distinct()):
            affiliations[player_id].add(club(franchise_id))
            if is_goalie:
                goalies.add(player_id)
        stats = indexed_statistics(session, league_id, competition, season.id)
        skaters = [row for row in stats if row["player_id"] not in goalies]
        tables.append(table("Scoring leaders", ["Player", "Team", "GP", "G", "A", "PTS"], (
            (player(row["player_id"]), " / ".join(sorted(affiliations[row["player_id"]])),
             row["games"], row["goals"], row["assists"], row["points"]) for row in skaters[:10]
        )))
        minimum_shots = 200 if phase == "regular" else 75
        qualifying = sorted((row for row in stats if row["player_id"] in goalies and row["shots_against"] >= minimum_shots),
                            key=lambda row: (-row["save_percentage"], -row["wins"], row["player_id"]))
        shutouts = Counter(session.scalars(select(PlayerGameStatistics.player_id).join(SeasonGame).where(
            SeasonGame.season_id == season.id, SeasonGame.competition == competition, PlayerGameStatistics.is_goalie.is_(True),
            PlayerGameStatistics.data["goals_allowed"].as_integer() == 0,
        )))
        tables.append(table(f"Goaltending leaders ({minimum_shots}+ shots faced)", ["Player", "Team", "GP", "Wins", "SV%", "GA", "SO"], (
            (player(row["player_id"]), " / ".join(sorted(affiliations[row["player_id"]])), row["games"], row["wins"],
             round(100 * row["save_percentage"], 2), row["goals_allowed"], shutouts[row["player_id"]]) for row in qualifying[:10]
        )))
        awards = session.scalars(select(SeasonAward).where(
            SeasonAward.league_id == league_id, SeasonAward.season == season.season, SeasonAward.competition == competition,
        ).order_by(SeasonAward.id))
        tables.append(table("Official awards", ["Award", "Winner", "Award citation"],
                            ((row.name, player(row.player_id) if row.player_id else club(row.franchise_id), row.description) for row in awards)))

    if phase == "offseason":
        picks = session.scalars(select(DraftSelection).where(DraftSelection.league_id == league_id,
            DraftSelection.season == season.season + 1).order_by(DraftSelection.selection_number))
        tables.append(table("Annual draft", ["Pick", "Team", "Player", "Pos", "OVR", "POT", "Archetype"], (
            (pick.selection_number, club(pick.franchise_id), pick.ratings_at_selection.get("name") or player(pick.player_id),
             *(pick.ratings_at_selection.get(key) for key in ("primary_position", "overall_rating", "potential_rating", "archetype")))
            for pick in picks
        )))
        trades = session.scalars(select(TradeNegotiationRecord).where(TradeNegotiationRecord.league_id == league_id,
            TradeNegotiationRecord.season == season.season, TradeNegotiationRecord.status == "completed").order_by(TradeNegotiationRecord.id))
        tables.append(table("Completed trades", ["Team", "Sends", "Other team", "Sends", "Recorded reasoning"], (
            (club(row.offering_franchise_id), ", ".join(map(player, row.offered_player_ids)), club(row.receiving_franchise_id),
             ", ".join(map(player, row.requested_player_ids)), row.public_reasoning) for row in trades
        )))
        development = session.scalars(select(DevelopmentReview).where(DevelopmentReview.season_id == season.id,
            DevelopmentReview.status == "approved").order_by(DevelopmentReview.player_id))
        tables.append(table("Player development and retirements", ["Player", "Prior OVR", "Next OVR", "Retired", "Seasons"], (
            (player(row.player_id), row.proposal.get("previous_overall"), row.proposal.get("overall_rating"),
             "Yes" if row.proposal.get("retire") else "No", row.proposal.get("league_experience")) for row in development
        )))
        moves = session.scalars(select(CommissionerActivity).where(CommissionerActivity.league_id == league_id,
            CommissionerActivity.season.in_((season.season, season.season + 1)),
            CommissionerActivity.event_type.in_(("gm_dismissed", "gm_appointed", "gm_contract_renewed", "roster_released",
                "free_agent_signed", "player_retired"))).order_by(CommissionerActivity.id))
        tables.append(table("Front-office and roster moves", ["Team", "Event", "Public record"],
                            ((club(row.franchise_id) if row.franchise_id else None, row.event_type, row.summary) for row in moves)))
        gms = {row.current_franchise_id: row.id for row in session.scalars(select(GeneralManager).where(
            GeneralManager.current_franchise_id.in_(clubs), GeneralManager.job_status == "active"))}
        memberships = session.execute(select(RosterMembership, Player).join(Player).where(
            RosterMembership.franchise_id.in_(clubs), RosterMembership.end_date.is_(None),
            RosterMembership.roster_status == "active",
        ).order_by(RosterMembership.franchise_id, RosterMembership.assigned_position))
        rosters = defaultdict(list)
        for membership, profile in memberships:
            rosters[membership.franchise_id].append((membership.assigned_position, profile.name, profile.primary_position,
                                                      profile.overall_rating, profile.potential_rating))
        for team_id, roster in rosters.items():
            tables.append(table(f"{club(team_id)} roster · GM: {gm(gms.get(team_id)) or 'Vacant'}", ["Slot", "Player", "Pos", "OVR", "POT"], roster))
        recent = {row["franchise_id"]: row for row in standings(
            SeasonService.season_team_ids(session, season.id), SeasonService.completed_games(session, season.id))}
        forecast = []
        for franchise_id, roster in rosters.items():
            lineup = {row[0]: row[3] for row in roster}
            starters = [lineup[slot] for slot in ("C", "LW", "RW", "LD", "RD", "G") if slot in lineup]
            mean = sum(starters) / len(starters) if starters else 0
            weakest = min(starters) if starters else 0
            goalie = lineup.get("G", 0)
            record = recent.get(franchise_id)
            points_share = (50 * record["points"] / record["games"]) if record and record["games"] else 50
            rating = .50 * mean + .20 * weakest + .15 * goalie + .15 * points_share - 8 * (6 - len(starters))
            forecast.append((rating, franchise_id, mean, weakest, goalie, points_share))
        forecast.sort(key=lambda row: (-row[0], row[1]))
        tables.append(table("Preseason power ranking (editorial prediction)",
            ["Rank", "Team", "Score", "Starting OVR", "Weakest starter", "Goalie OVR", "Prior points %"], (
            (rank, club(franchise_id), round(score, 1), round(mean, 1), weakest, goalie, round(points, 1))
            for rank, (score, franchise_id, mean, weakest, goalie, points) in enumerate(forecast, 1)
        )))
        if forecast:
            facts.append("The editorial preseason ranking weights mean starting OVR 50%, weakest starter 20%, goalie OVR 15%, and previous points percentage 15%. It subtracts eight points per missing starting slot and uses a neutral 50% when no prior games exist.")
        facts.append(f"The offseason prepared the league for Season {season.season + 1}.")

    return facts[:10], [item for item in tables if item["rows"]]
