"""Resumable, idempotent phase execution; a regular season never runs playoffs."""
from collections import Counter
from dataclasses import asdict
from datetime import timedelta
from pathlib import Path
from collections.abc import Callable

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.models import Franchise, GeneralManager, League, LeagueOperation, LeagueRulesVersion, LeagueSeason, Player, PlayerGameStatistics, PlayerInjury, PlayoffSeries, RosterMembership, SeasonGame, utcnow
from app.repositories.directory import DirectoryRepository
from app.schemas.seasons import CalendarAdvance, RulesApproval, RunPhase
from app.services.activity import record_activity
from app.services.league import DomainError, LeagueService, write_transaction
from app.simulation.game import ENGINE_VERSION, SUPPORTED_ENGINE_VERSIONS, PlayedGame, RatedPlayer, TeamLineup, player_statistics, simulate_game
from app.simulation.policy import GOALIE_ATTRIBUTES, POSITIONS, SKATER_ATTRIBUTES, RulesProposal, game_seed
from app.simulation.schedule import schedule_games
from app.simulation.standings import aggregate_players, standings, validate_season
from app.simulation.calibration import calibration_report
from app.simulation.calendar import regular_season_end_date, schedule_round_date, season_start_date
from app.agents.deterministic import match_lineup


class RulesService:
    def __init__(self, session: Session):
        self.session = session
        self.leagues = LeagueService(session)

    def ensure_unfrozen(self, league: League) -> None:
        if league.current_phase == "offseason":
            operation = self.session.scalar(select(LeagueOperation).where(LeagueOperation.league_id == league.id, LeagueOperation.season == league.current_season, LeagueOperation.action == "offseason"))
            if operation is None or operation.result.get("stage") != "rules_review":
                raise DomainError("Rules are frozen after development preparation. Review a new version in the next offseason.")

    def submit(self, league_id: int, payload: dict) -> LeagueRulesVersion:
        try:
            proposal = RulesProposal.from_payload(payload)
        except (ValueError, TypeError, KeyError, AttributeError) as error:
            raise DomainError(f"Invalid rules proposal: {error}", 422) from None
        with write_transaction(self.session):
            league = self.leagues.require(League, league_id)
            if league.current_phase not in ("setup", "offseason"):
                raise DomainError("Rules may only be proposed during setup or offseason")
            self.ensure_unfrozen(league)
            version = (self.session.scalar(select(func.max(LeagueRulesVersion.version)).where(LeagueRulesVersion.league_id == league.id)) or 0) + 1
            record = LeagueRulesVersion(league_id=league.id, version=version, proposal=proposal.payload(), fingerprint=proposal.fingerprint())
            self.session.add(record)
            record_activity(self.session, "rules_proposed", f"Rule proposal version {version} is ready for commissioner review.", league=league)
        return record

    def approve(self, league_id: int, rules_id: int, approval: RulesApproval) -> LeagueRulesVersion:
        with write_transaction(self.session):
            league = self.leagues.require(League, league_id)
            record = self.leagues.require(LeagueRulesVersion, rules_id)
            if record.league_id != league.id:
                raise DomainError("Rules do not belong to this league", 404)
            if league.current_phase not in ("setup", "offseason"):
                raise DomainError("Rules cannot change during an active competition")
            self.ensure_unfrozen(league)
            if approval.fingerprint != record.fingerprint:
                raise DomainError("Rules changed since review. Reload the proposal.")
            if not record.calibration_report or not record.calibration_report.get("valid") or record.calibration_report.get("rules_fingerprint") != record.fingerprint or record.calibration_report.get("engine_version") != ENGINE_VERSION:
                raise DomainError("Run and review a successful engine calibration for this proposal before approval")
            if record.status != "approved":
                record.status = "approved"
                record.approved_at = utcnow()
                record_activity(self.session, "rules_approved", f"The commissioner approved rules version {record.version}, founding identities/ratings, and the test-season review.", league=league)
        return record

    def calibrate(self, league_id: int, rules_id: int) -> LeagueRulesVersion:
        with write_transaction(self.session):
            league = self.leagues.require(League, league_id)
            record = self.leagues.require(LeagueRulesVersion, rules_id)
            if record.league_id != league.id:
                raise DomainError("Rules do not belong to this league", 404)
            if record.status == "approved":
                return record
            record.calibration_report = calibration_report(RulesProposal.from_payload(record.proposal))
            games = 16 * proposal.regular_games // 2
            record_activity(self.session, "rules_calibrated", f"Rules version {record.version} completed a synthetic {games}-game engine calibration for commissioner review.", league=league)
        return record


class SeasonService:
    def __init__(self, factory: sessionmaker[Session], data_dir: Path | None = None):
        self.factory = factory
        self.data_dir = data_dir

    @staticmethod
    def season(session: Session, league_id: int, number: int) -> LeagueSeason:
        season = session.scalar(select(LeagueSeason).where(LeagueSeason.league_id == league_id, LeagueSeason.season == number))
        if not season:
            raise DomainError("Season not found", 404)
        return season

    @staticmethod
    def completed_games(session: Session, season_id: int, competition: str = "regular") -> list[PlayedGame]:
        payloads = session.scalars(select(SeasonGame.payload).where(SeasonGame.season_id == season_id, SeasonGame.competition == competition, SeasonGame.played_at.is_not(None)).order_by(SeasonGame.game_number)).all()
        return [PlayedGame.from_payload(payload) for payload in payloads]

    @staticmethod
    def teams(session: Session, league_id: int) -> list[Franchise]:
        return list(session.scalars(select(Franchise).where(Franchise.league_id == league_id, Franchise.active.is_(True)).order_by(Franchise.id)))

    @staticmethod
    def season_team_ids(session: Session, season_id: int) -> list[int]:
        home = select(SeasonGame.home_franchise_id).where(SeasonGame.season_id == season_id, SeasonGame.competition == "regular")
        away = select(SeasonGame.away_franchise_id).where(SeasonGame.season_id == season_id, SeasonGame.competition == "regular")
        return sorted(session.scalars(home.union(away)).all())

    def start(self, league_id: int, action: str, request: RunPhase) -> int:
        with self.factory() as session, write_transaction(session):
            leagues = LeagueService(session)
            league = leagues.require(League, league_id)
            by_key = session.scalar(select(LeagueOperation).where(LeagueOperation.request_key == str(request.request_key)))
            if by_key:
                if (by_key.league_id, by_key.season, by_key.action) != (league_id, request.expected_season, action):
                    raise DomainError("This request key belongs to another operation")
                return by_key.id
            if league.current_season != request.expected_season:
                raise DomainError("League season changed. Refresh before advancing.")
            existing = session.scalar(select(LeagueOperation).where(LeagueOperation.league_id == league_id, LeagueOperation.season == league.current_season, LeagueOperation.action == action))
            if existing:
                return existing.id
            if action == "regular":
                if league.current_phase not in ("setup", "offseason"):
                    raise DomainError("Regular-season simulation is not available in this phase")
                report = leagues.validation(league_id)
                if report.issues:
                    raise DomainError("League setup is incomplete: " + "; ".join(issue.message for issue in report.issues[:5]))
                approved = session.scalar(select(LeagueRulesVersion).where(LeagueRulesVersion.league_id == league_id, LeagueRulesVersion.status == "approved").order_by(LeagueRulesVersion.version.desc()))
                if not approved:
                    raise DomainError("Approve a reviewed rules proposal before simulation")
                season = LeagueSeason(league_id=league_id, season=league.current_season, rules_id=approved.id, random_seed=request.seed, engine_version=approved.calibration_report["engine_version"], status="regular_running")
                session.add(season)
                session.flush()
                policy = RulesProposal.from_payload(approved.proposal)
                league.current_date = season_start_date(league.current_season)
                schedule = schedule_games([team.id for team in self.teams(session, league_id)], request.seed, policy.regular_games)
                round_count = max(game.sequence for game in schedule)
                for number, game in enumerate(schedule, 1):
                    session.add(SeasonGame(season_id=season.id, competition="regular", game_number=number, schedule_round=game.sequence, scheduled_date=schedule_round_date(league.current_season, game.sequence, round_count), home_franchise_id=game.home_franchise_id, away_franchise_id=game.away_franchise_id, random_seed=game_seed(request.seed, game.game_id)))
                league.current_phase = "regular_season"
            elif action == "playoffs":
                season = self.season(session, league_id, league.current_season)
                if season.status != "regular_complete":
                    raise DomainError("Complete and review the regular season before starting playoffs")
                season.status = "playoffs_running"
                league.current_phase = "playoffs"
                team_ids = self.season_team_ids(session, season.id)
                ranked = standings(team_ids, self.completed_games(session, season.id))
                teams = {team_id: session.get(Franchise, team_id) for team_id in team_ids}
                conferences = sorted({team.conference for team in teams.values()})
                pairs = []
                for conference in conferences:
                    qualifiers = [row["franchise_id"] for row in ranked if teams[row["franchise_id"]].conference == conference][:4]
                    pairs += [(qualifiers[0], qualifiers[3]), (qualifiers[1], qualifiers[2])]
                for number, (home, away) in enumerate(pairs, 1):
                    session.add(PlayoffSeries(season_id=season.id, round_number=1, series_number=number, home_franchise_id=home, away_franchise_id=away))
            else:
                raise DomainError("Unsupported simulation action", 422)
            operation = LeagueOperation(league_id=league_id, season=league.current_season, action=action, request_key=str(request.request_key))
            session.add(operation)
            session.flush()
            record_activity(session, "phase_started", f"Season {league.current_season} {action} simulation started with seed {request.seed}.", league=league)
            return operation.id

    @staticmethod
    def _move_injured_to_reserve(session: Session, team: Franchise, season: LeagueSeason) -> None:
        injured_ids = set(session.scalars(select(PlayerInjury.player_id).where(
            PlayerInjury.season_id == season.id, PlayerInjury.franchise_id == team.id, PlayerInjury.remaining_games > 0,
        )))
        if not injured_ids:
            return
        memberships = session.scalars(select(RosterMembership).where(
            RosterMembership.franchise_id == team.id, RosterMembership.player_id.in_(injured_ids),
            RosterMembership.end_date.is_(None), RosterMembership.roster_status == "active",
        )).all()
        for member in memberships:
            member.roster_status = "inactive"
            member.injured_reserve = True
            player = session.get(Player, member.player_id)
            record_activity(session, "player_injured_reserve", f"{player.name} moved to injured reserve for {team.name}, opening an active roster place.", league=session.get(League, team.league_id), franchise_id=team.id, player_id=player.id)

    @staticmethod
    def _call_up_injury_replacement(session: Session, team: Franchise, season: LeagueSeason, position: str) -> bool:
        roster = DirectoryRepository(session).roster(team.id)
        if len(roster) >= 9:
            return False
        ir_members = session.scalars(select(RosterMembership).where(
            RosterMembership.franchise_id == team.id, RosterMembership.end_date.is_(None),
            RosterMembership.injured_reserve.is_(True), RosterMembership.assigned_position == position,
        )).all()
        if not ir_members:
            return False
        ir_player_ids = [member.player_id for member in ir_members]
        injury = session.scalar(select(PlayerInjury).where(
            PlayerInjury.season_id == season.id, PlayerInjury.franchise_id == team.id,
            PlayerInjury.player_id.in_(ir_player_ids), PlayerInjury.remaining_games > 0,
            PlayerInjury.replacement_player_id.is_(None),
        ).order_by(PlayerInjury.id.desc()))
        if not injury:
            return False
        history_ids = select(RosterMembership.player_id).join(Franchise).where(Franchise.league_id == team.league_id)
        current_ids = select(RosterMembership.player_id).where(RosterMembership.end_date.is_(None))
        injured_ids = select(PlayerInjury.player_id).join(LeagueSeason).where(
            LeagueSeason.league_id == team.league_id, LeagueSeason.season == season.season,
            PlayerInjury.remaining_games > 0,
        )
        candidates = list(session.scalars(select(Player).where(
            Player.id.in_(history_ids), Player.id.not_in(current_ids), Player.id.not_in(injured_ids), Player.career_status == "active",
        )))
        candidates = [player for player in candidates
            if position in (player.primary_position, *player.secondary_positions)
            and any(attribute.season == season.season for attribute in player.attributes)
            and (position != "G" or any(attribute.season == season.season for attribute in player.goalie_attributes))]
        if not candidates:
            return False
        from app.services.trades import gm_agent
        agent = gm_agent(session, team.id)
        player = max(candidates, key=lambda candidate: (agent.value_player(candidate.id).internal_value, -candidate.id))
        LeagueService(session).validate_roster_position(player, position, season.season)
        league = session.get(League, team.league_id)
        membership = RosterMembership(
            player_id=player.id, franchise_id=team.id, season=season.season,
            start_date=league.current_date, assigned_position=position,
            roster_status="active", injury_replacement=True,
        )
        session.add(membership)
        injury.replacement_player_id = player.id
        record_activity(session, "injury_replacement_signed", f"{team.name}'s GM called up established free agent {player.name} at {position} while a roster player recovers.", league=league, franchise_id=team.id, player_id=player.id, gm_id=agent.gm_id)
        session.flush()
        return True

    @staticmethod
    def _restore_injured_player(session: Session, league: League, injury: PlayerInjury) -> None:
        membership = session.scalar(select(RosterMembership).where(
            RosterMembership.player_id == injury.player_id, RosterMembership.franchise_id == injury.franchise_id,
            RosterMembership.end_date.is_(None), RosterMembership.injured_reserve.is_(True),
        ).order_by(RosterMembership.id.desc()))
        if membership is None:
            return
        if membership.injury_replacement:
            membership.end_date = league.current_date
            membership.roster_status = "inactive"
            membership.injured_reserve = False
            for prior in session.scalars(select(PlayerInjury).where(PlayerInjury.replacement_player_id == membership.player_id)):
                prior.replacement_player_id = None
            player = session.get(Player, membership.player_id)
            record_activity(session, "injury_replacement_released", f"{player.name} returned to established-player free agency after recovering from an emergency call-up injury.", league=league, franchise_id=injury.franchise_id, player_id=player.id)
            return
        replacement = session.scalar(select(RosterMembership).where(
            RosterMembership.franchise_id == injury.franchise_id, RosterMembership.end_date.is_(None),
            RosterMembership.injury_replacement.is_(True), RosterMembership.assigned_position == membership.assigned_position,
        ).order_by(RosterMembership.id.desc()))
        if replacement is not None:
            replacement.end_date = league.current_date
            replacement.roster_status = "inactive"
            player = session.get(Player, replacement.player_id)
            record_activity(session, "injury_replacement_released", f"{player.name} returned to established-player free agency when the injured starter recovered.", league=league, franchise_id=injury.franchise_id, player_id=player.id)
        membership.roster_status = "active"
        membership.injured_reserve = False
        player = session.get(Player, membership.player_id)
        record_activity(session, "injury_recovered", f"{player.name} returned to the active roster after recovery.", league=league, franchise_id=injury.franchise_id, player_id=player.id)

    @staticmethod
    def lineup(session: Session, team: Franchise, season: LeagueSeason) -> TeamLineup:
        SeasonService._move_injured_to_reserve(session, team, season)
        roster = DirectoryRepository(session).roster(team.id)
        memberships = {member.player_id: member for member in roster}
        injured = set(session.scalars(select(PlayerInjury.player_id).where(PlayerInjury.season_id == season.id, PlayerInjury.remaining_games > 0)))
        players = list(session.scalars(select(Player).where(Player.id.in_(memberships))))
        available = {player.id: player for player in players if player.career_status == "active" and player.id not in injured}
        candidates = {}
        for position in POSITIONS:
            eligible = [p for p in available.values() if position in (p.primary_position, *p.secondary_positions) and (position != "G" or any(a.season == season.season for a in p.goalie_attributes))]
            incumbent = next((p for p in eligible if memberships[p.id].assigned_position == position), None)
            alternatives = [p for p in eligible if incumbent is None or p.id != incumbent.id]
            candidates[position] = ([incumbent.id] if incumbent else []) + [p.id for p in sorted(alternatives, key=lambda p: (-p.overall_rating, p.id))]
        matching = match_lineup(candidates)
        if matching is None:
            for position in POSITIONS:
                if not candidates[position] and SeasonService._call_up_injury_replacement(session, team, season, position):
                    refreshed = DirectoryRepository(session).roster(team.id)
                    memberships = {member.player_id: member for member in refreshed}
                    players = list(session.scalars(select(Player).where(Player.id.in_(memberships))))
                    available = {player.id: player for player in players if player.career_status == "active"}
                    candidates = {}
                    for slot in POSITIONS:
                        eligible = [player for player in available.values() if slot in (player.primary_position, *player.secondary_positions) and (slot != "G" or any(attribute.season == season.season for attribute in player.goalie_attributes))]
                        incumbent = next((player for player in eligible if memberships[player.id].assigned_position == slot), None)
                        alternatives = [player for player in eligible if incumbent is None or player.id != incumbent.id]
                        candidates[slot] = ([incumbent.id] if incumbent else []) + [player.id for player in sorted(alternatives, key=lambda player: (-player.overall_rating, player.id))]
                    matching = match_lineup(candidates)
                    if matching is not None:
                        break
        if matching is None:
            # The GM first exhausts natural/secondary-position options. If
            # those cannot produce six skaters, use a healthy bench skater in
            # an emergency out-of-position role. Goalie is never filled by a
            # skater; a healthy rated goalie remains mandatory.
            emergency_bench = [
                player for player in available.values()
                if memberships[player.id].assigned_position in ("B1", "B2", "B3")
                and player.primary_position != "G"
            ]
            emergency_bench.sort(key=lambda player: (-player.overall_rating, player.id))
            for position in POSITIONS:
                if position == "G":
                    continue
                eligible_ids = set(candidates[position])
                candidates[position].extend(
                    player.id for player in emergency_bench if player.id not in eligible_ids
                )
            matching = match_lineup(candidates)
        if matching is None:
            missing = ", ".join(position for position, options in candidates.items() if not options) or "a complete set of distinct eligible starters"
            raise DomainError(f"{team.name} needs healthy starters at {missing}. Review its lineup and injuries. No eligible or emergency bench substitution is available; play is paused without changing the roster or injury duration.")
        chosen = {position: available[player_id] for position, player_id in matching.items()}
        used = set(matching.values())
        def rated(player):
            attributes = next((a for a in player.attributes if a.season == season.season), None)
            goalie = next((a for a in player.goalie_attributes if a.season == season.season), None)
            if not attributes:
                raise DomainError(f"{player.name} needs season {season.season} ratings")
            return RatedPlayer(player.id, player.primary_position, {key: getattr(attributes, key) for key in SKATER_ATTRIBUTES}, {key: getattr(goalie, key) for key in GOALIE_ATTRIBUTES} if goalie else {}, player.archetype, player.morale, player.consistency, player.injury_proneness)
        lineup = TeamLineup(team.id, {slot: rated(player) for slot, player in chosen.items()}, tuple(rated(p) for p in available.values() if p.id not in used))
        if not lineup.starters["G"].goalie_attributes:
            raise DomainError(f"{team.name}'s starting goalie needs current goalie ratings")
        return lineup

    def play(self, session: Session, league: League, season: LeagueSeason, game: SeasonGame) -> None:
        if game.played_at is not None:
            return
        if season.engine_version not in SUPPORTED_ENGINE_VERSIONS:
            raise DomainError("This season requires a different engine version; do not silently change replay rules")
        home = session.get(Franchise, game.home_franchise_id)
        away = session.get(Franchise, game.away_franchise_id)
        if game.scheduled_date is not None and game.scheduled_date > league.current_date:
            league.current_date = game.scheduled_date
        home_lineup, away_lineup = self.lineup(session, home, season), self.lineup(session, away, season)
        rule = session.get(LeagueRulesVersion, season.rules_id)
        policy = RulesProposal.from_payload(rule.proposal)
        result = simulate_game(home_lineup, away_lineup, game.random_seed, policy, game.competition == "playoffs", engine_version=season.engine_version)
        game.payload = result.payload() | {"inputs": {"home": asdict(home_lineup), "away": asdict(away_lineup)}, "rules_fingerprint": rule.fingerprint, "engine_version": season.engine_version}
        game.played_at = utcnow()
        statistics = player_statistics(result)
        for player_id, team_id, goalie in result.participants:
            session.add(PlayerGameStatistics(game_id=game.id, player_id=player_id, franchise_id=team_id, is_goalie=goalie, data=statistics[player_id]))
        for injury in session.scalars(select(PlayerInjury).where(PlayerInjury.season_id == season.id, PlayerInjury.franchise_id.in_([home.id, away.id]), PlayerInjury.remaining_games > 0)):
            injury.remaining_games -= 1
            if injury.remaining_games == 0:
                self._restore_injured_player(session, league, injury)
        for event in result.events:
            if event.kind == "injury":
                session.add(PlayerInjury(player_id=event.player_id, game_id=game.id, franchise_id=event.franchise_id, season_id=season.id, remaining_games=event.duration))
                membership = session.scalar(select(RosterMembership).where(
                    RosterMembership.player_id == event.player_id, RosterMembership.franchise_id == event.franchise_id,
                    RosterMembership.end_date.is_(None), RosterMembership.roster_status == "active",
                ).order_by(RosterMembership.id.desc()))
                if membership:
                    membership.roster_status = "inactive"
                    membership.injured_reserve = True
                player = session.get(Player, event.player_id)
                record_activity(session, "player_injured", f"{player.name} will miss {event.duration} team games and was placed on injured reserve.", league=league, franchise_id=event.franchise_id, player_id=player.id)
        home_score, away_score = result.score()
        record_activity(session, "game_played", f"{home.name} {home_score}–{away_score} {away.name} ({result.decision}).", league=league)

    def next_playoff_game(self, session: Session, season: LeagueSeason) -> SeasonGame | None:
        series = list(session.scalars(select(PlayoffSeries).where(PlayoffSeries.season_id == season.id).order_by(PlayoffSeries.round_number, PlayoffSeries.series_number)))
        current = next((s for s in series if s.winner_franchise_id is None), None)
        if current is None:
            previous_round = max(s.round_number for s in series)
            if previous_round == 3:
                season.champion_franchise_id = series[-1].winner_franchise_id
                return None
            winners = [s.winner_franchise_id for s in series if s.round_number == previous_round]
            ranked = [row["franchise_id"] for row in standings(self.season_team_ids(session, season.id), self.completed_games(session, season.id))]
            for number in range(0, len(winners), 2):
                home, away = sorted(winners[number:number + 2], key=ranked.index)
                session.add(PlayoffSeries(season_id=season.id, round_number=previous_round + 1, series_number=number // 2 + 1, home_franchise_id=home, away_franchise_id=away))
            session.flush()
            return self.next_playoff_game(session, season)
        previous = list(session.scalars(select(SeasonGame).where(SeasonGame.series_id == current.id).order_by(SeasonGame.game_number)))
        wins = Counter(PlayedGame.from_payload(g.payload).winner_id for g in previous if g.payload)
        winner = next((team_id for team_id, count in wins.items() if count >= 4), None)
        if winner is not None:
            current.winner_franchise_id = winner
            session.flush()
            return self.next_playoff_game(session, season)
        pending = next((g for g in previous if g.payload is None), None)
        if pending:
            return pending
        home, away = current.home_franchise_id, current.away_franchise_id
        if len(previous) not in (0, 1, 4, 6):
            home, away = away, home
        number = (session.scalar(select(func.max(SeasonGame.game_number)).where(SeasonGame.season_id == season.id, SeasonGame.competition == "playoffs")) or 0) + 1
        league = session.get(League, season.league_id)
        scheduled_date = league.current_date + timedelta(days=2)
        game = SeasonGame(season_id=season.id, competition="playoffs", game_number=number, schedule_round=current.round_number, scheduled_date=scheduled_date, series_id=current.id, home_franchise_id=home, away_franchise_id=away, random_seed=game_seed(season.random_seed, f"playoffs-{current.round_number}-{current.series_number}-{len(previous)}"))
        session.add(game)
        session.flush()
        return game

    def run(self, league_id: int, action: str, request: RunPhase, should_cancel: Callable[[], bool] | None = None) -> LeagueOperation:
        checkpoint = None
        if self.data_dir is not None:
            from app.services.checkpoints import CheckpointService
            checkpoint = CheckpointService(self.factory, self.data_dir)
            with self.factory() as session:
                league = LeagueService(session).require(League, league_id)
                current = league.current_season == request.expected_season
                season = session.scalar(select(LeagueSeason).where(LeagueSeason.league_id == league_id, LeagueSeason.season == request.expected_season))
                before_playoffs = current and action == "playoffs" and season is not None and season.status == "regular_complete"
                before_regular = current and action == "regular" and season is None and league.current_season > 1
                previous = session.scalar(select(LeagueSeason).where(LeagueSeason.league_id == league_id, LeagueSeason.season == request.expected_season - 1)) if before_regular else None
            if before_playoffs:
                checkpoint.create(league_id, request.expected_season, "end_regular", request.seed)
            if previous is not None:
                checkpoint.create(league_id, request.expected_season - 1, "end_offseason", request.seed)
        operation_id = self.start(league_id, action, request)
        if checkpoint is not None and action == "regular":
            with self.factory() as session:
                league = session.get(League, league_id)
                phase = "founding" if request.expected_season == 1 else "season_start"
                available = checkpoint.boundary_available(session, league, request.expected_season, phase)
            if available:
                checkpoint.create(league_id, request.expected_season, phase, request.seed)
        result = self.execute(league_id, action, operation_id, should_cancel=should_cancel)
        if checkpoint is not None and result.status == "complete":
            phase = "end_regular" if action == "regular" else "end_playoffs"
            with self.factory() as session:
                available = checkpoint.boundary_available(session, session.get(League, league_id), result.season, phase)
            if available:
                checkpoint.create(league_id, result.season, phase, request.seed)
        return result

    def execute(self, league_id: int, action: str, operation_id: int, should_cancel: Callable[[], bool] | None = None) -> LeagueOperation:
        while True:
            try:
                if should_cancel is not None and should_cancel():
                    raise DomainError("Simulation cancelled at a completed-game boundary; completed games are preserved. Resume this phase to continue.")
                with self.factory() as session, write_transaction(session):
                    operation = session.get(LeagueOperation, operation_id)
                    if operation.status == "complete":
                        return operation
                    league = session.get(League, league_id)
                    season = self.season(session, league_id, operation.season)
                    if action == "regular":
                        game = session.scalar(select(SeasonGame).where(SeasonGame.season_id == season.id, SeasonGame.competition == "regular", SeasonGame.played_at.is_(None)).order_by(SeasonGame.game_number))
                    else:
                        game = self.next_playoff_game(session, season)
                    if game is not None:
                        self.play(session, league, season, game)
                        operation.status = "running"
                        operation.result = {"last_game_id": game.id}
                    else:
                        games = self.completed_games(session, season.id, action)
                        rule = session.get(LeagueRulesVersion, season.rules_id)
                        policy = RulesProposal.from_payload(rule.proposal)
                        issues = validate_season(self.season_team_ids(session, season.id), games, policy.regular_games) if action == "regular" else []
                        if issues:
                            raise DomainError("; ".join(issues))
                        season.status = "regular_complete" if action == "regular" else "playoffs_complete"
                        operation.status = "complete"
                        operation.result = {"games_completed": len(games), "season_id": season.id, "champion_franchise_id": season.champion_franchise_id}
                        record_activity(session, "phase_complete", f"Season {season.season} {action} completed and is ready for review.", league=league)
                        return operation
            except DomainError as error:
                with self.factory() as session, write_transaction(session):
                    operation = session.get(LeagueOperation, operation_id)
                    if operation.status == "complete":
                        return operation
                    operation.status = "blocked"
                    operation.result = {"message": error.message}
                    return operation

    def advance_calendar(self, league_id: int, request: CalendarAdvance) -> LeagueOperation:
        """Play regular-season dates through the requested calendar date."""
        operation_id = self.start(league_id, "regular", RunPhase(expected_season=request.expected_season, request_key=request.request_key, seed=request.seed))
        first_date = True
        while True:
            try:
                with self.factory() as session, write_transaction(session):
                    operation = session.get(LeagueOperation, operation_id)
                    if operation.status == "complete":
                        return operation
                    league = session.get(League, league_id)
                    season = self.season(session, league_id, request.expected_season)
                    if request.through_date < league.current_date:
                        raise DomainError("The requested date is before the current in-game date.")
                    if request.through_date > regular_season_end_date(season.season):
                        raise DomainError("The regular-season calendar ends on March 31; choose an earlier date.")
                    rule = session.get(LeagueRulesVersion, season.rules_id)
                    policy = RulesProposal.from_payload(rule.proposal)
                    pending = session.scalars(select(SeasonGame).where(SeasonGame.season_id == season.id, SeasonGame.competition == "regular", SeasonGame.played_at.is_(None), SeasonGame.scheduled_date.is_not(None)).order_by(SeasonGame.scheduled_date, SeasonGame.schedule_round, SeasonGame.game_number)).all()
                    if first_date and pending and request.expected_schedule_round is not None and pending[0].schedule_round != request.expected_schedule_round:
                        raise DomainError("The calendar moved since it was opened. Refresh the calendar before advancing again.")
                    date_games = [game for game in pending if game.scheduled_date <= request.through_date]
                    if date_games:
                        game_date = date_games[0].scheduled_date
                        round_number = date_games[0].schedule_round
                        date_games = [game for game in date_games if game.scheduled_date == game_date]
                        for game in date_games:
                            self.play(session, league, season, game)
                        operation.status = "running"
                        operation.result = {"calendar_date": game_date.isoformat(), "games_on_date": len(date_games), "games_completed": len(self.completed_games(session, season.id)), "current_schedule_round": round_number}
                        first_date = False
                        continue
                    if pending:
                        if request.through_date > league.current_date:
                            league.current_date = request.through_date
                        operation.status = "running"
                        return operation
                    if request.through_date > league.current_date:
                        league.current_date = request.through_date
                    games = self.completed_games(session, season.id)
                    issues = validate_season(self.season_team_ids(session, season.id), games, policy.regular_games)
                    if issues:
                        raise DomainError("; ".join(issues))
                    season.status = "regular_complete"
                    operation.status = "complete"
                    operation.result = {"games_completed": len(games), "season_id": season.id, "calendar_date": request.through_date.isoformat()}
                    record_activity(session, "phase_complete", f"Season {season.season} regular season completed on the calendar.", league=league)
                    return operation
            except DomainError as error:
                if error.message.startswith(("The calendar moved", "The requested date", "The regular-season calendar")):
                    raise
                with self.factory() as session, write_transaction(session):
                    operation = session.get(LeagueOperation, operation_id)
                    if operation.status == "complete":
                        return operation
                    operation.status = "blocked"
                    operation.result = {"message": error.message}
                    return operation
