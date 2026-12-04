"""All setup writes run inside a serialized SQLite write transaction.

BEGIN IMMEDIATE takes the write lock before cross-row checks, preventing races
between two commissioner tabs. No simulation or phase changes are exposed yet.
"""
from contextlib import contextmanager
import json
import unicodedata

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Franchise, GeneralManager, GeneralManagerAttributes, GeneralManagerPrivateProfile, GeneralManagerTenure, GoalieAttributes, League, LeagueRulesVersion, Player, PlayerAttributes, RosterMembership
from app.db.session import Base
from app.repositories.directory import DirectoryRepository
from app.schemas import FranchiseCreate, GMCreate, LeagueCreate, PlayerCreate, ValidationIssue, ValidationReport
from app.services.activity import record_activity
from app.simulation.calendar import season_start_date
from app.agents.preferences import initial_preferences


class DomainError(Exception):
    def __init__(self, message: str, status: int = 409):
        self.message = message
        self.status = status


def identity(name: str, universe: str) -> str:
    return json.dumps([" ".join(unicodedata.normalize("NFKC", value).casefold().split()) for value in (name, universe)], ensure_ascii=False)


@contextmanager
def write_transaction(session: Session):
    try:
        session.execute(text("BEGIN IMMEDIATE"))
        yield
        session.commit()
    except IntegrityError:
        session.rollback()
        raise DomainError("This operation conflicts with an existing identity, assignment, or database constraint") from None
    except Exception:
        session.rollback()
        raise


class LeagueService:
    def __init__(self, session: Session):
        self.session = session
        self.repo = DirectoryRepository(session)

    def require(self, model, entity_id):
        value = self.repo.get(model, entity_id)
        if value is None:
            raise DomainError("Record not found", 404)
        return value

    def setup_only(self, league: League):
        if league.current_phase != "setup":
            raise DomainError("Founding records can only be created during league setup")

    def create_league(self, data: LeagueCreate):
        with write_transaction(self.session):
            league = League(**data.model_dump())
            self.session.add(league)
            self.session.flush()
            record_activity(self.session, "league_created", f"{league.name} was established.", league=league)
        return league

    def create_franchise(self, data: FranchiseCreate):
        with write_transaction(self.session):
            league = self.require(League, data.league_id)
            self.setup_only(league)
            teams = self.repo.list(Franchise, limit=100, league_id=league.id, active=True)
            if data.active and len(teams) >= 16:
                raise DomainError("The league already has sixteen active franchises")
            if data.founding_season > league.current_season:
                raise DomainError("Founding season cannot be in the future", 422)
            self.check_conference(teams, data.conference, data.active)
            values = data.model_dump()
            values["conference"] = values["conference"] or ""
            franchise = Franchise(**values)
            self.session.add(franchise)
            self.session.flush()
            record_activity(self.session, "franchise_created", f"{franchise.name} joined {league.name}.", league=league, franchise_id=franchise.id)
        return franchise

    def delete_franchise(self, entity_id: int):
        with write_transaction(self.session):
            team = self.require(Franchise, entity_id)
            league = self.require(League, team.league_id)
            if league.current_phase not in ("setup", "offseason"):
                raise DomainError("Franchises can only be removed during setup or the offseason")
            for table in Base.metadata.tables.values():
                if table.name == "commissioner_activity":
                    continue
                for column in table.columns:
                    if any(foreign_key.column.table.name == "franchises" and foreign_key.column.name == "id" for foreign_key in column.foreign_keys):
                        if self.session.execute(select(column).where(column == team.id).limit(1)).first():
                            raise DomainError("This franchise has roster, career, transaction, or competition history and cannot be deleted")
            name = team.name
            self.session.delete(team)
            self.session.flush()
            record_activity(self.session, "franchise_deleted", f"{name} was removed from {league.name}; it had no attached league history.", league=league)
        return {"deleted": True, "id": entity_id}

    @staticmethod
    def check_conference(teams, conference, active):
        if not active or not conference:
            return
        conferences = {team.conference for team in teams if team.conference}
        if conference not in conferences and len(conferences) >= 2:
            raise DomainError("A league has two conferences; use an existing conference name")
        if sum(team.conference == conference for team in teams) >= 8:
            raise DomainError("A conference can have at most eight active franchises")

    def assign_default_conferences(self, league_id: int) -> dict:
        with write_transaction(self.session):
            league = self.require(League, league_id)
            if league.current_phase not in ("setup", "offseason"):
                raise DomainError("Conference alignment can only change during setup or the offseason")
            teams = self.session.scalars(select(Franchise).where(Franchise.league_id == league.id, Franchise.active.is_(True)).order_by(Franchise.name, Franchise.id)).all()
            if len(teams) != 16:
                raise DomainError("Create sixteen active franchises before applying balanced conference defaults")
            names = list(dict.fromkeys(team.conference for team in teams if team.conference))
            if len(names) > 2:
                raise DomainError("There are more than two existing conference names; correct them manually first")
            if not names:
                names = ["East", "West"]
            elif len(names) == 1:
                names.append("West" if names[0].casefold() != "west" else "East")
            counts = {name: sum(team.conference == name for team in teams) for name in names}
            if any(count > 8 for count in counts.values()):
                raise DomainError("An existing conference exceeds eight teams; correct alignment manually first")
            changed = 0
            for team in teams:
                if team.conference:
                    continue
                target = next((name for name in names if counts[name] < 8), None)
                if not target:
                    raise DomainError("The existing conference assignments cannot be balanced automatically")
                team.conference = target
                counts[target] += 1
                changed += 1
            record_activity(self.session, "conference_defaults_applied", f"Balanced conference defaults assigned across sixteen franchises ({names[0]} and {names[1]}).", league=league)
        return {"assigned": changed, "conferences": names, "counts": counts}

    def patch_franchise(self, entity_id, data):
        with write_transaction(self.session):
            team = self.require(Franchise, entity_id)
            league = self.require(League, team.league_id)
            changes = data.model_dump(exclude_unset=True)
            if any(value is None for key, value in changes.items() if key not in ("logo_path", "conference")):
                raise DomainError("Required fields cannot be null", 422)
            if "conference" in changes:
                if league.current_phase not in ("setup", "offseason"):
                    raise DomainError("Conference alignment can only change during setup or the offseason")
                teams = [entry for entry in self.repo.list(Franchise, limit=100, league_id=league.id, active=True) if entry.id != team.id]
                self.check_conference(teams, changes["conference"], team.active)
                changes["conference"] = changes["conference"] or ""
            if "active" in changes and changes["active"] != team.active:
                self.setup_only(league)
            if changes.get("active") is True and not team.active:
                self.setup_only(league)
                teams = self.repo.list(Franchise, limit=100, league_id=league.id, active=True)
                if len(teams) >= 16:
                    raise DomainError("The league already has sixteen active franchises")
                self.check_conference(teams, team.conference, True)
            if changes.get("active") is False and team.active:
                if self.repo.roster(team.id) or self.session.scalar(select(GeneralManager).where(GeneralManager.current_franchise_id == team.id)):
                    raise DomainError("A franchise with current players or a GM cannot be deactivated")
            changed = any(getattr(team, key) != value for key, value in changes.items())
            for key, value in changes.items():
                setattr(team, key, value)
            if changed:
                record_activity(self.session, "franchise_updated", f"{team.name}'s franchise information was updated.", league=league, franchise_id=team.id)
        return team

    def assign_roster(self, player: Player, franchise_id: int, slot: str, season: int):
        team = self.require(Franchise, franchise_id)
        league = self.require(League, team.league_id)
        self.setup_only(league)
        if not team.active or player.career_status != "active":
            raise DomainError("Only active players and active franchises can receive roster assignments")
        if season != league.current_season:
            raise DomainError("Roster ratings must match the current league season", 422)
        if player.character_universe.casefold() != team.character_universe.casefold():
            raise DomainError("Founding players must belong to their franchise's character universe", 422)
        if len(self.repo.roster(team.id)) >= 9:
            raise DomainError("The active roster is full (nine players)")
        self.validate_roster_position(player, slot, season)
        self.session.add(RosterMembership(player_id=player.id, franchise_id=team.id, season=season, start_date=league.current_date or season_start_date(season), assigned_position=slot))

    @staticmethod
    def validate_roster_position(player: Player, slot: str, season: int) -> None:
        if player.career_status != "active":
            raise DomainError("Retired players cannot receive roster assignments")
        if not any(attributes.season == season for attributes in player.attributes):
            raise DomainError("Player needs ratings for the current league season", 422)
        if slot not in ("B1", "B2", "B3") and slot not in [player.primary_position, *player.secondary_positions]:
            raise DomainError("Player is not eligible for the assigned position", 422)
        if slot == "G" and not any(attributes.season == season for attributes in player.goalie_attributes):
            raise DomainError("Starting goalies require goalie ratings", 422)

    def create_player(self, data: PlayerCreate):
        with write_transaction(self.session):
            key = identity(data.name, data.character_universe)
            if self.session.scalar(select(GeneralManager).where(GeneralManager.identity_key == key, GeneralManager.job_status == "active")) and data.career_status == "active":
                raise DomainError("An active GM cannot simultaneously play")
            values = data.model_dump(exclude={"attributes", "goalie_attributes", "franchise_id", "assigned_position"})
            player = Player(**values, identity_key=key)
            self.session.add(player)
            self.session.flush()
            player.attributes.append(PlayerAttributes(**data.attributes.model_dump(), overall_rating=data.overall_rating, potential_rating=data.potential_rating, morale=data.morale, consistency=data.consistency, injury_proneness=data.injury_proneness))
            if data.goalie_attributes:
                player.goalie_attributes.append(GoalieAttributes(**data.goalie_attributes.model_dump()))
            if data.franchise_id:
                self.assign_roster(player, data.franchise_id, data.assigned_position, data.attributes.season)
                team = self.require(Franchise, data.franchise_id)
                league = self.require(League, team.league_id)
                record_activity(self.session, "roster_assigned", f"{player.name} joined {team.name} at {data.assigned_position}.", league=league, franchise_id=team.id, player_id=player.id)
            else:
                record_activity(self.session, "player_created", f"{player.name} was registered as an unassigned player.", player_id=player.id)
        return player

    def patch_player(self, entity_id, data):
        with write_transaction(self.session):
            player = self.require(Player, entity_id)
            changes = data.model_dump(exclude_unset=True)
            if any(changes.get(key, "missing") is None for key in ("career_status", "archetype")):
                raise DomainError("Required fields cannot be null", 422)
            if player.career_status == "retired" and changes.get("career_status") == "active":
                raise DomainError("Retirement permanently ends a playing career")
            # Validate the merged portrait, including clearing required attribution.
            from app.schemas import ImageFields
            merged = {key: changes.get(key, getattr(player, key)) for key in ("portrait_path", "portrait_source", "portrait_license")}
            ImageFields(**merged)
            presentation_changed = any(getattr(player, key) != value for key, value in changes.items() if key != "career_status")
            if presentation_changed:
                league_ids = set(self.session.scalars(select(Franchise.league_id).join(RosterMembership).where(RosterMembership.player_id == player.id)))
                if league_ids:
                    for league_id in sorted(league_ids):
                        record_activity(self.session, "player_updated", f"{player.name}'s portrait or public player profile was updated.", league=self.require(League, league_id), player_id=player.id)
                else:
                    record_activity(self.session, "player_updated", f"{player.name}'s portrait or public player profile was updated.", player_id=player.id)
            if changes.get("career_status") == "retired" and player.career_status != "retired":
                memberships = self.session.scalars(select(RosterMembership).where(RosterMembership.player_id == player.id)).all()
                team_ids = {membership.franchise_id for membership in memberships}
                teams = self.session.scalars(select(Franchise).where(Franchise.id.in_(team_ids))).all()
                league_ids = {team.league_id for team in teams}
                for league_id in sorted(league_ids):
                    league = self.require(League, league_id)
                    active_ids = {membership.franchise_id for membership in memberships if membership.end_date is None}
                    active_team = next((team for team in teams if team.league_id == league_id and team.id in active_ids), None)
                    record_activity(self.session, "player_retired", f"{player.name} retired from their playing career.", league=league, franchise_id=active_team.id if active_team else None, player_id=player.id)
                if not league_ids:
                    record_activity(self.session, "player_retired", f"{player.name} retired from their playing career.", player_id=player.id)
                for membership in self.session.scalars(select(RosterMembership).where(RosterMembership.player_id == player.id, RosterMembership.end_date.is_(None))):
                    franchise = self.require(Franchise, membership.franchise_id)
                    membership.end_date = self.require(League, franchise.league_id).current_date
                    membership.roster_status = "inactive"
            for key, value in changes.items():
                setattr(player, key, value)
        return player

    def create_gm(self, data: GMCreate):
        with write_transaction(self.session):
            key = identity(data.character_name, data.character_universe)
            player = self.session.scalar(select(Player).where(Player.identity_key == key))
            if player and player.career_status == "active":
                raise DomainError("Active players cannot serve as general managers")
            former = self.require(Player, data.former_player_id) if data.former_player_id else player
            if former and (former.career_status != "retired" or former.identity_key != key):
                raise DomainError("Former player must be the same retired character", 422)
            if data.current_franchise_id:
                team = self.require(Franchise, data.current_franchise_id)
                if self.require(League, team.league_id).current_phase not in ("setup", "offseason"):
                    raise DomainError("Register an unassigned GM, then use the replacement workflow for an operational franchise")
                associated = former and self.session.scalar(select(RosterMembership.id).where(RosterMembership.player_id == former.id, RosterMembership.franchise_id == team.id))
                if not team.active:
                    raise DomainError("An inactive franchise cannot appoint a GM")
                if data.character_universe.casefold() != team.character_universe.casefold() and not associated:
                    raise DomainError("GM must share the franchise universe or be an associated retired player", 422)
            gm = GeneralManager(**data.model_dump(exclude={"attributes", "former_player_id"}), former_player_id=former.id if former else None, identity_key=key, job_status="active" if data.current_franchise_id else "unassigned")
            self.session.add(gm)
            self.session.flush()
            gm.attributes = GeneralManagerAttributes(gm_id=gm.id, **data.attributes.model_dump())
            self.session.add(GeneralManagerPrivateProfile(gm_id=gm.id, preferences=initial_preferences(gm.identity_key, gm.archetype)))
            if data.current_franchise_id:
                league = self.require(League, team.league_id)
                self.session.add(GeneralManagerTenure(gm_id=gm.id, franchise_id=team.id, started_season=league.current_season))
                record_activity(self.session, "gm_appointed", f"{gm.character_name} was appointed general manager of {team.name}.", league=league, franchise_id=team.id, gm_id=gm.id)
            else:
                record_activity(self.session, "gm_created", f"{gm.character_name} was registered as an unassigned general manager.", gm_id=gm.id)
        return gm

    def validation(self, league_id):
        league = self.require(League, league_id)
        teams = self.repo.list(Franchise, limit=100, league_id=league.id, active=True)
        issues = []
        def issue(code, message, franchise_id=None):
            issues.append(ValidationIssue(code=code, message=message, franchise_id=franchise_id))
        if len(teams) != 16:
            issue("franchise_count", f"Add {16 - len(teams)} active franchises to reach sixteen.")
        conferences = {team.conference for team in teams if team.conference}
        if any(not team.conference for team in teams) or len(conferences) != 2 or any(sum(t.conference == c for t in teams) != 8 for c in conferences):
            issue("conference_alignment", "Configure two conferences of eight active franchises.")
        for team in teams:
            gm_id = self.session.scalar(select(GeneralManager.id).where(GeneralManager.current_franchise_id == team.id, GeneralManager.job_status == "active"))
            tenure = self.session.scalar(select(GeneralManagerTenure).where(GeneralManagerTenure.franchise_id == team.id, GeneralManagerTenure.ended_at.is_(None)))
            if not gm_id:
                issue("missing_gm", f"{team.name} needs an active general manager.", team.id)
            if (tenure.gm_id if tenure else None) != gm_id:
                issue("gm_history", f"{team.name}'s current GM and open tenure do not match.", team.id)
            roster = self.repo.roster(team.id)
            missing = {"C", "LW", "RW", "LD", "RD", "G"} - {r.assigned_position for r in roster}
            if missing:
                issue("starting_lineup", f"{team.name} needs starters at {', '.join(sorted(missing))}.", team.id)
            if len(roster) > 9:
                issue("roster_capacity", f"{team.name} exceeds nine players.", team.id)
            for member in roster:
                player = self.require(Player, member.player_id)
                if member.season != league.current_season or player.career_status != "active":
                    issue("roster_eligibility", f"{player.name} has an invalid current roster assignment.", team.id)
                if member.assigned_position == "G" and not any(a.season == league.current_season for a in player.goalie_attributes):
                    issue("goalie_ratings", f"{player.name} needs current goalie attributes.", team.id)
        from app.simulation.game import SUPPORTED_ENGINE_VERSIONS
        approved = self.session.scalar(select(LeagueRulesVersion).where(LeagueRulesVersion.league_id == league.id, LeagueRulesVersion.status == "approved").order_by(LeagueRulesVersion.version.desc()))
        if not approved or not approved.calibration_report or not approved.calibration_report.get("valid") or approved.calibration_report.get("engine_version") not in SUPPORTED_ENGINE_VERSIONS or approved.calibration_report.get("rules_fingerprint") != approved.fingerprint:
            issue("rules_review", "Review and approve a versioned rules proposal, founding identities/ratings, and a successful test-season report before simulation.")
        return ValidationReport(league_id=league.id, ready=not issues, issues=issues)
