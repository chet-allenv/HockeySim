from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Franchise, GeneralManager, GeneralManagerTenure, League, Player, RosterMembership, utcnow
from app.schemas import GMAppointment, GMAppointmentResult, GMTenureOut
from app.services.activity import record_activity
from app.services.league import DomainError, LeagueService, write_transaction


class GeneralManagerService:
    def __init__(self, session: Session):
        self.session = session
        self.leagues = LeagueService(session)

    def appoint(self, franchise_id: int, data: GMAppointment) -> GMAppointmentResult:
        with write_transaction(self.session):
            team = self.leagues.require(Franchise, franchise_id)
            league = self.leagues.require(League, team.league_id)
            if not team.active:
                raise DomainError("GM appointments require an active franchise")
            current = self.session.scalar(select(GeneralManagerTenure).where(
                GeneralManagerTenure.franchise_id == team.id,
                GeneralManagerTenure.ended_at.is_(None),
            ))
            projection = self.session.scalar(select(GeneralManager).where(
                GeneralManager.current_franchise_id == team.id,
                GeneralManager.job_status == "active",
            ))
            if (current.gm_id if current else None) != (projection.id if projection else None):
                raise DomainError("GM appointment history is inconsistent. Run migrations and review the data.")
            if (current.id if current else None) != data.expected_tenure_id:
                raise DomainError("GM appointment changed since it was loaded. Refresh before saving.")
            if (current.gm_id if current else None) == data.gm_id:
                return GMAppointmentResult(tenure=GMTenureOut.model_validate(current) if current else None, changed=False)
            candidate = self.leagues.require(GeneralManager, data.gm_id) if data.gm_id else None
            if candidate is None and current and league.current_phase not in ("setup", "offseason"):
                raise DomainError("An operational franchise must keep a GM. Replace the incumbent rather than leaving a vacancy.")
            if candidate:
                self.validate_candidate(candidate, team)
            if current:
                current.ended_at = utcnow()
                current.ended_season = league.current_season
                current.end_reason = "replaced" if candidate else "dismissed"
                projection.current_franchise_id = None
                projection.job_status = "unassigned"
                record_activity(self.session, "gm_dismissed", f"{projection.character_name}'s appointment at {team.name} ended ({current.end_reason}).", league=league, franchise_id=team.id, gm_id=projection.id)
                self.session.flush()
            tenure = None
            if candidate:
                candidate.current_franchise_id = team.id
                candidate.job_status = "active"
                tenure = GeneralManagerTenure(gm_id=candidate.id, franchise_id=team.id, started_season=league.current_season)
                self.session.add(tenure)
                record_activity(self.session, "gm_appointed", f"{candidate.character_name} was appointed general manager of {team.name}.", league=league, franchise_id=team.id, gm_id=candidate.id)
                self.session.flush()
            result = GMAppointmentResult(tenure=GMTenureOut.model_validate(tenure) if tenure else None, changed=True)
        return result

    def validate_candidate(self, gm: GeneralManager, team: Franchise) -> None:
        if gm.job_status != "unassigned" or gm.current_franchise_id is not None:
            raise DomainError("Choose an unassigned GM; dismiss an existing appointment before moving them")
        if self.session.scalar(select(GeneralManagerTenure.id).where(GeneralManagerTenure.gm_id == gm.id, GeneralManagerTenure.ended_at.is_(None))):
            raise DomainError("This GM already has an open appointment")
        player = self.session.scalar(select(Player).where(Player.identity_key == gm.identity_key))
        if player and player.career_status == "active":
            raise DomainError("Active players cannot serve as general managers")
        former = self.leagues.require(Player, gm.former_player_id) if gm.former_player_id else None
        if former and (former.career_status != "retired" or former.identity_key != gm.identity_key):
            raise DomainError("Former player must be the same retired character", 422)
        associated = former and self.session.scalar(select(RosterMembership.id).where(
            RosterMembership.player_id == former.id, RosterMembership.franchise_id == team.id,
        ))
        if gm.character_universe.casefold() != team.character_universe.casefold() and not associated:
            raise DomainError("GM must share the franchise universe or be an associated retired player", 422)
