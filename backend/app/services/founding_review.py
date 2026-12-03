"""Commissioner corrections create new draft receipts, preserving provider output."""
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import select

from app.models import AIUsageRecord, Franchise, GeneralManager, League, Player
from app.schemas.ai import AIContent, FoundingFranchisePackage
from app.services.activity import record_activity
from app.services.league import DomainError, LeagueService, identity, write_transaction


class FoundingCorrection(BaseModel):
    request_key: UUID
    package: FoundingFranchisePackage
    notes: str = Field(min_length=1, max_length=500)


def correct_founding_package(session, league_id: int, usage_id: int, request: FoundingCorrection):
    with write_transaction(session):
        leagues = LeagueService(session)
        league = leagues.require(League, league_id)
        source = leagues.require(AIUsageRecord, usage_id)
        if league.current_phase != "setup" or source.league_id != league_id or source.purpose != "founding_rosters" or source.status != "complete" or not source.result or source.result.get("founding_approved"):
            raise DomainError("Choose an unapproved completed founding proposal during setup")
        content = AIContent.model_validate(source.result)
        existing = session.scalar(select(AIUsageRecord).where(AIUsageRecord.request_key == str(request.request_key)))
        if existing:
            if existing.league_id != league_id or existing.model != f"commissioner-review:{usage_id}" or existing.result.get("founding_rosters") != [request.package.model_dump(mode="json") if item.franchise_id == request.package.franchise_id else item.model_dump(mode="json") for item in content.founding_rosters]:
                raise DomainError("Request key belongs to a different review correction")
            return existing
        teams = {team.id: team for team in session.scalars(select(Franchise).where(Franchise.league_id == league_id, Franchise.active.is_(True)))}
        if len(teams) != 16 or {item.franchise_id for item in content.founding_rosters} != set(teams) or request.package.franchise_id not in teams:
            raise DomainError("The proposal must match all sixteen active franchises")
        packages = [request.package if package.franchise_id == request.package.franchise_id else package for package in content.founding_rosters]
        keys = set()
        for package in packages:
            for member in [*package.players, package.general_manager]:
                if member.character_universe.casefold() != teams[package.franchise_id].character_universe.casefold():
                    raise DomainError("Every corrected character must match its franchise universe", 422)
                name = member.name if hasattr(member, "name") else member.character_name
                key = identity(name, member.character_universe)
                if key in keys or session.scalar(select(Player.id).where(Player.identity_key == key)) or session.scalar(select(GeneralManager.id).where(GeneralManager.identity_key == key)):
                    raise DomainError("The corrected founding proposal repeats an existing character identity", 422)
                keys.add(key)
        corrected = content.model_copy(update={"founding_rosters": packages})
        record = AIUsageRecord(league_id=league_id, season=league.current_season, purpose="founding_rosters", model=f"commissioner-review:{usage_id}", status="complete", request_key=str(request.request_key), reserved_tokens=0, result=corrected.model_dump(mode="json"))
        session.add(record)
        session.flush()
        record_activity(session, "founding_draft_corrected", f"Founding proposal {usage_id} corrected as review {record.id}, franchise {request.package.franchise_id}: {request.notes}", league=league, franchise_id=request.package.franchise_id)
        return record
