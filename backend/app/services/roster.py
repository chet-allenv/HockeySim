"""Commissioner founding-roster corrections, serialized and history-preserving."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Franchise, League, Player, RosterMembership
from app.repositories.directory import DirectoryRepository
from app.schemas import AssignmentResult, LineupUpdate, RosterAssignment, RosterOut
from app.services.league import DomainError, LeagueService, write_transaction
from app.services.activity import record_activity


class RosterService:
    def __init__(self, session: Session):
        self.session = session
        self.leagues = LeagueService(session)
        self.repo = DirectoryRepository(session)

    def require_setup_team(self, franchise_id: int) -> tuple[Franchise, League]:
        team = self.leagues.require(Franchise, franchise_id)
        league = self.leagues.require(League, team.league_id)
        self.leagues.setup_only(league)
        if not team.active:
            raise DomainError("Roster changes require an active franchise")
        return team, league

    @staticmethod
    def close(membership: RosterMembership, league: League) -> None:
        membership.end_date = league.current_date
        membership.roster_status = "inactive"

    def assign(self, player_id: int, data: RosterAssignment) -> AssignmentResult:
        with write_transaction(self.session):
            player = self.leagues.require(Player, player_id)
            if player.career_status != "active":
                raise DomainError("Retired players cannot receive roster assignments")
            current = self.session.scalar(select(RosterMembership).where(
                RosterMembership.player_id == player_id,
                RosterMembership.end_date.is_(None),
            ))
            if (current.id if current else None) != data.expected_membership_id:
                raise DomainError("Roster changed since it was loaded. Refresh before saving.")
            if current:
                self.require_setup_team(current.franchise_id)
            if data.franchise_id is None:
                if current:
                    source, league = self.require_setup_team(current.franchise_id)
                    self.close(current, league)
                    record_activity(self.session, "roster_released", f"{player.name} was released from {source.name}.", league=league, franchise_id=source.id, player_id=player.id)
                return AssignmentResult(membership=None, changed=current is not None)
            team, league = self.require_setup_team(data.franchise_id)
            historical_leagues = self.session.scalars(
                select(Franchise.league_id).join(RosterMembership)
                .where(RosterMembership.player_id == player_id).distinct()
            ).all()
            if any(league_id != league.id for league_id in historical_leagues):
                raise DomainError("Moving player careers between leagues is not supported")
            if current and current.franchise_id == team.id and current.assigned_position == data.assigned_position:
                return AssignmentResult(membership=RosterOut.model_validate(current), changed=False)
            if current:
                source = self.leagues.require(Franchise, current.franchise_id)
                self.close(current, league)
                # Free the old partial-index slot before inserting its successor.
                self.session.flush()
            self.leagues.assign_roster(player, team.id, data.assigned_position, league.current_season)
            self.session.flush()
            membership = self.session.scalar(select(RosterMembership).where(
                RosterMembership.player_id == player_id,
                RosterMembership.end_date.is_(None),
            ))
            result = AssignmentResult(membership=RosterOut.model_validate(membership), changed=True)
            if current and current.franchise_id == team.id:
                record_activity(self.session, "lineup_changed", f"{player.name} moved from {current.assigned_position} to {membership.assigned_position} in {team.name}'s lineup.", league=league, franchise_id=team.id, player_id=player.id)
            else:
                if current:
                    record_activity(self.session, "roster_released", f"{player.name} left {source.name} during founding-roster reassignment.", league=league, franchise_id=source.id, player_id=player.id)
                record_activity(self.session, "roster_assigned", f"{player.name} joined {team.name} at {membership.assigned_position}.", league=league, franchise_id=team.id, player_id=player.id)
        return result

    def update_lineup(self, franchise_id: int, data: LineupUpdate) -> list[RosterMembership]:
        with write_transaction(self.session):
            team = self.leagues.require(Franchise, franchise_id)
            league = self.leagues.require(League, team.league_id)
            if not team.active:
                raise DomainError("Lineup changes require an active franchise")
            roster = self.repo.roster(team.id)
            current = {member.player_id: member for member in roster}
            expected = {entry.player_id: entry.membership_id for entry in data.assignments}
            if expected != {player_id: member.id for player_id, member in current.items()}:
                raise DomainError("Roster changed since it was loaded. Refresh before saving.")
            changed = []
            for entry in data.assignments:
                player = self.leagues.require(Player, entry.player_id)
                rating_season = league.current_season + 1 if league.current_phase == "offseason" and any(a.season == league.current_season + 1 for a in player.attributes) else league.current_season
                self.leagues.validate_roster_position(player, entry.assigned_position, rating_season)
                if current[entry.player_id].assigned_position != entry.assigned_position:
                    changed.append(entry)
            # Close every changed row first, allowing atomic starting/bench swaps.
            for entry in changed:
                self.close(current[entry.player_id], league)
            self.session.flush()
            for entry in changed:
                self.session.add(RosterMembership(
                    player_id=entry.player_id, franchise_id=team.id,
                    season=current[entry.player_id].season, start_date=league.current_date,
                    assigned_position=entry.assigned_position,
                ))
            if changed:
                record_activity(self.session, "lineup_changed", f"{team.name}'s lineup was updated ({len(changed)} players changed slots).", league=league, franchise_id=team.id)
        return self.repo.roster(franchise_id)
