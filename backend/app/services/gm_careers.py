"""Bounded executive employment and contextual offseason management.

Registered eligible executives are the entire hiring pool. Decisions and their
once-per-offseason marker commit together; no new characters are generated.
"""
from dataclasses import dataclass

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.agents.deterministic import DeterministicGMAgent
from app.models import Franchise, GeneralManager, GeneralManagerPrivateProfile, GeneralManagerTenure, League, LeagueOperation, LeagueSeason, Player, RosterMembership, SeasonGame, utcnow
from app.services.activity import record_activity
from app.services.general_managers import GeneralManagerService
from app.services.league import DomainError, LeagueService, write_transaction
from app.services.seasons import SeasonService
from app.simulation.standings import standings


@dataclass(frozen=True)
class Performance:
    season: int
    games: int
    points_fraction: float


def executive_season_participants(session: Session, season: LeagueSeason) -> set[int]:
    """Credit a season only when the executive's franchise played in its tenure.

    Closed appointments remain eligible. A hire after the last game or an
    appointment entirely between games earns no experience for that season.
    Advancement owns the actual once-only increment in its transaction.
    """
    served = select(SeasonGame.id).where(
        SeasonGame.season_id == season.id,
        SeasonGame.played_at.is_not(None),
        or_(SeasonGame.home_franchise_id == GeneralManagerTenure.franchise_id,
            SeasonGame.away_franchise_id == GeneralManagerTenure.franchise_id),
        SeasonGame.played_at >= GeneralManagerTenure.started_at,
        or_(GeneralManagerTenure.ended_at.is_(None), SeasonGame.played_at < GeneralManagerTenure.ended_at),
    ).correlate(GeneralManagerTenure).exists()
    return set(session.scalars(select(GeneralManagerTenure.gm_id).join(Franchise).where(Franchise.league_id == season.league_id, served)))


def contextual_strategy(philosophy: str, preferences: dict, roster: list[Player], results: list[Performance]) -> tuple[str, str]:
    """Apply public results and roster trajectory without exposing thresholds."""
    base = DeterministicGMAgent(0, 0, '', philosophy, {}, {}, {}, ()).evaluate_team(0).strategy
    current = results[0] if results else None
    upside = sum(max(0, player.potential_rating - player.overall_rating) for player in roster) / max(1, len(roster))
    experience = sum(player.league_experience for player in roster) / max(1, len(roster))
    # Specialist identities remain meaningful; an executive need not abandon
    # defense or loyalty merely because one season went badly.
    if base in ('defense-first', 'offense-first', 'goaltending emphasis', 'loyal', 'risk-averse', 'veteran preference'):
        return base, 'Maintain the executive’s established philosophy while addressing roster needs.'
    if current and current.games >= 20:
        if current.points_fraction >= .6 and base not in ('rebuild', 'prospect accumulation'):
            return 'win-now', 'Recent results support contention with the current core.'
        if current.points_fraction <= .4:
            patience = max(0, min(1, float(preferences.get('patience', .5))))
            if upside >= 6 and experience <= 4 or patience >= .75:
                return 'prospect accumulation', 'Recent results and developmental runway favor building the next core.'
            if experience >= 7:
                return 'rebuild', 'An experienced core and sustained competitive difficulties favor a rebuild.'
            return 'retool', 'Recent results call for targeted changes around the current core.'
    if base in ('rebuild', 'prospect accumulation'):
        if experience >= 5 and upside < 4 and current and current.points_fraction >= .5:
            return 'retool', 'The developing core has matured enough to prioritize targeted improvements.'
        return base, 'Continue the established long-term development philosophy.'
    return base, 'Retain the established philosophy until results justify a change.'


class GMCareerService:
    def __init__(self, session: Session):
        self.session = session
        self.leagues = LeagueService(session)
        self.appointments = GeneralManagerService(session)

    def performance_history(self, league: League, teams: list[Franchise]) -> dict[int, list[Performance]]:
        history = {team.id: [] for team in teams}
        seasons = self.session.scalars(select(LeagueSeason).where(LeagueSeason.league_id == league.id, LeagueSeason.season <= league.current_season).order_by(LeagueSeason.season.desc()).limit(3)).all()
        for season in seasons:
            team_ids = SeasonService.season_team_ids(self.session, season.id)
            for row in standings(team_ids, SeasonService.completed_games(self.session, season.id)):
                if row['franchise_id'] in history:
                    history[row['franchise_id']].append(Performance(season.season, row['games'], row['points'] / max(1, 2 * row['games'])))
        return history

    def eligible_candidates(self, team: Franchise) -> list[GeneralManager]:
        candidates = []
        for candidate in self.session.scalars(select(GeneralManager).where(GeneralManager.job_status == 'unassigned', GeneralManager.current_franchise_id.is_(None)).order_by(GeneralManager.id)):
            try:
                self.appointments.validate_candidate(candidate, team)
            except DomainError:
                continue
            candidates.append(candidate)
        return sorted(candidates, key=lambda gm: (-(gm.attributes.leadership + gm.attributes.analytics + gm.attributes.player_development), -gm.executive_experience, gm.id))

    def replace(self, league: League, team: Franchise, candidate: GeneralManager, expected_tenure_id: int | None) -> None:
        current = self.session.scalar(select(GeneralManagerTenure).where(GeneralManagerTenure.franchise_id == team.id, GeneralManagerTenure.ended_at.is_(None)))
        incumbent = self.session.scalar(select(GeneralManager).where(GeneralManager.current_franchise_id == team.id, GeneralManager.job_status == 'active'))
        if (current.id if current else None) != expected_tenure_id or (current.gm_id if current else None) != (incumbent.id if incumbent else None):
            raise DomainError('The expected executive appointment changed; refresh before retrying management')
        self.appointments.validate_candidate(candidate, team)
        if current:
            current.ended_at = utcnow()
            current.ended_season = league.current_season
            current.end_reason = 'replaced'
            incumbent.current_franchise_id = None
            incumbent.job_status = 'unassigned'
            record_activity(self.session, 'gm_dismissed', f'{incumbent.character_name} was replaced at {team.name} after sustained results under the same appointment.', league=league, franchise_id=team.id, gm_id=incumbent.id)
            self.session.flush()
        candidate.current_franchise_id = team.id
        candidate.job_status = 'active'
        self.session.add(GeneralManagerTenure(gm_id=candidate.id, franchise_id=team.id, started_season=league.current_season + 1))
        record_activity(self.session, 'gm_appointed', f'{candidate.character_name} was appointed to lead {team.name} into the next season from the registered eligible executive pool.', league=league, franchise_id=team.id, gm_id=candidate.id)
        self.session.flush()

    def run(self, league_id: int) -> dict:
        with write_transaction(self.session):
            league = self.leagues.require(League, league_id)
            if league.current_phase != 'offseason':
                raise DomainError('Executive offseason management requires an open offseason')
            operation = self.session.scalar(select(LeagueOperation).where(LeagueOperation.league_id == league.id, LeagueOperation.season == league.current_season, LeagueOperation.action == 'offseason'))
            if not operation:
                raise DomainError('Open the offseason before executive management')
            if operation.result.get('gm_careers_complete'):
                return operation.result['gm_careers_summary']
            teams = list(self.session.scalars(select(Franchise).where(Franchise.league_id == league.id, Franchise.active.is_(True)).order_by(Franchise.id)))
            history = self.performance_history(league, teams)
            replacements, vacancies, strategies = 0, 0, []
            employed_at_start = set(self.session.scalars(select(GeneralManager.id).where(GeneralManager.job_status == 'active', GeneralManager.current_franchise_id.in_([team.id for team in teams]))))
            for team in teams:
                current = self.session.scalar(select(GeneralManagerTenure).where(GeneralManagerTenure.franchise_id == team.id, GeneralManagerTenure.ended_at.is_(None)))
                gm = self.session.scalar(select(GeneralManager).where(GeneralManager.current_franchise_id == team.id, GeneralManager.job_status == 'active'))
                if (current.gm_id if current else None) != (gm.id if gm else None):
                    raise DomainError(f'{team.name} has inconsistent executive appointment history')
                results = history[team.id]
                profile = self.session.get(GeneralManagerPrivateProfile, gm.id) if gm else None
                preferences = profile.preferences if profile else {}
                patience = max(0, min(1, float(preferences.get('patience', .5))))
                minimum_tenure = 3 + int(patience >= .75)
                poor = bool(current and league.current_season - current.started_season + 1 >= minimum_tenure and len(results) == 3 and [item.season for item in results] == list(range(league.current_season, league.current_season - 3, -1)) and all(item.games in (40, 80) and item.season >= current.started_season and item.points_fraction < .35 for item in results))
                if gm is None or poor and replacements < 2:
                    # A dismissed executive cannot bounce straight into another
                    # franchise's job during the same offseason run.
                    candidates = [candidate for candidate in self.eligible_candidates(team) if candidate.id not in employed_at_start]
                    if not candidates and gm is None:
                        raise DomainError(f'{team.name} needs a registered eligible unassigned GM; no new executive character was invented')
                    if candidates:
                        self.replace(league, team, candidates[0], current.id if current else None)
                        replacements += int(gm is not None)
                        vacancies += int(gm is None)
                        gm = candidates[0]
                        profile = self.session.get(GeneralManagerPrivateProfile, gm.id)
                        preferences = profile.preferences if profile else {}
                if current and gm and gm.id == current.gm_id and (
                    current.contracted_through_season is None
                    or current.contracted_through_season <= league.current_season
                ):
                    current.contracted_through_season = league.current_season + 3
                    record_activity(
                        self.session, 'gm_contract_renewed',
                        f'{team.name} retained {gm.character_name} through Season {current.contracted_through_season}.',
                        league=league, franchise_id=team.id, gm_id=gm.id,
                    )
                roster = list(self.session.scalars(select(Player).join(RosterMembership).where(RosterMembership.franchise_id == team.id, RosterMembership.end_date.is_(None), RosterMembership.roster_status == 'active', Player.career_status == 'active')))
                strategy, reason = contextual_strategy(gm.archetype, preferences, roster, results)
                if profile is None:
                    profile = GeneralManagerPrivateProfile(gm_id=gm.id, preferences={})
                    self.session.add(profile)
                profile.preferences = profile.preferences | {'contextual_strategy': {'season': league.current_season, 'franchise_id': team.id, 'strategy': strategy}}
                record_activity(self.session, 'gm_strategy_selected', f'{gm.character_name} chose {strategy} for {team.name}. {reason}', league=league, franchise_id=team.id, gm_id=gm.id)
                strategies.append({'franchise_id': team.id, 'gm_id': gm.id, 'strategy': strategy, 'reason': reason, 'source': 'deterministic_results_and_roster'})
            summary = {'replacements': replacements, 'vacancies_filled': vacancies, 'strategies': strategies}
            operation.result = operation.result | {'gm_careers_complete': True, 'gm_careers_summary': summary}
        return summary
