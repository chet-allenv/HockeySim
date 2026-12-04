from datetime import timedelta
from pathlib import Path

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from app.models import AIUsageRecord, DevelopmentReview, DraftProspect, DraftSelection, Franchise, GeneralManager, GeneralManagerTenure, GoalieAttributes, League, LeagueOperation, LeagueRulesVersion, LeagueSeason, Player, PlayerAttributes, PlayerGameStatistics, PlayerInjury, RosterMembership, SeasonGame
from app.schemas import PlayerCreate
from app.schemas.ai import AIContent
from app.schemas.seasons import RunPhase
from app.schemas.transactions import DevelopmentApproval, DevelopmentBatch, DraftPickRequest, FreeAgentSigning, PlayerRelease, ProspectApproval, ProspectCreate
from app.services.activity import record_activity
from app.services.checkpoints import CheckpointService
from app.services.league import DomainError, LeagueService, identity, write_transaction
from app.services.seasons import SeasonService
from app.simulation.calendar import season_start_date
from app.simulation.development import development_proposal
from app.simulation.policy import GOALIE_ATTRIBUTES, SKATER_ATTRIBUTES, RulesProposal, game_seed
from app.simulation.standings import aggregate_players, standings


class OffseasonService:
    def __init__(self, session: Session):
        self.session = session
        self.leagues = LeagueService(session)

    def league(self, league_id: int) -> League:
        league = self.leagues.require(League, league_id)
        if league.current_phase != "offseason":
            raise DomainError("This operation is only available during the offseason")
        return league

    def operation(self, league: League) -> LeagueOperation:
        operation = self.session.scalar(select(LeagueOperation).where(LeagueOperation.league_id == league.id, LeagueOperation.season == league.current_season, LeagueOperation.action == "offseason"))
        if not operation:
            raise DomainError("Open the offseason before reviewing development or drafting")
        return operation

    def begin(self, league_id: int, request: RunPhase) -> LeagueOperation:
        with write_transaction(self.session):
            league = self.leagues.require(League, league_id)
            existing = self.session.scalar(select(LeagueOperation).where(LeagueOperation.request_key == str(request.request_key)))
            if existing:
                if (existing.league_id, existing.season, existing.action) != (league_id, request.expected_season, "offseason"):
                    raise DomainError("Request key belongs to another operation")
                return existing
            if league.current_season != request.expected_season:
                raise DomainError("League season changed. Refresh before proceeding.")
            previous = self.session.scalar(select(LeagueOperation).where(LeagueOperation.league_id == league.id, LeagueOperation.season == league.current_season, LeagueOperation.action == "offseason"))
            if previous:
                return previous
            season = SeasonService.season(self.session, league_id, league.current_season)
            if season.status != "playoffs_complete":
                raise DomainError("Complete and review the playoffs before opening the offseason")
            replacements = list(self.session.scalars(select(RosterMembership).join(Franchise).where(
                Franchise.league_id == league.id, RosterMembership.end_date.is_(None), RosterMembership.injury_replacement.is_(True),
            )))
            for replacement in replacements:
                replacement.end_date = league.current_date
                replacement.roster_status = "inactive"
                replacement.injury_replacement = False
                for injury in self.session.scalars(select(PlayerInjury).where(PlayerInjury.replacement_player_id == replacement.player_id)):
                    injury.replacement_player_id = None
                player = self.leagues.require(Player, replacement.player_id)
                record_activity(self.session, "injury_replacement_released", f"{player.name} returned to established-player free agency when the offseason opened.", league=league, franchise_id=replacement.franchise_id, player_id=player.id)
            for membership in self.session.scalars(select(RosterMembership).join(Franchise).where(
                Franchise.league_id == league.id, RosterMembership.end_date.is_(None), RosterMembership.injured_reserve.is_(True), RosterMembership.injury_replacement.is_(False),
            )):
                membership.roster_status = "active"
                membership.injured_reserve = False
            for injury in self.session.scalars(select(PlayerInjury).where(PlayerInjury.season_id == season.id, PlayerInjury.remaining_games > 0)):
                injury.remaining_games = 0
            league.current_date += timedelta(days=1)
            league.current_phase = "offseason"
            operation = LeagueOperation(league_id=league.id, season=league.current_season, action="offseason", request_key=str(request.request_key), result={"stage": "rules_review"})
            self.session.add(operation)
            record_activity(self.session, "offseason_opened", f"Season {league.current_season} offseason opened. Review next-season rules before preparing development.", league=league)
        return operation

    def prepare_development(self, league_id: int) -> list[DevelopmentReview]:
        with write_transaction(self.session):
            league = self.league(league_id)
            operation = self.operation(league)
            season = SeasonService.season(self.session, league_id, league.current_season)
            existing = list(self.session.scalars(select(DevelopmentReview).where(DevelopmentReview.season_id == season.id).order_by(DevelopmentReview.id)))
            if operation.result.get("stage") != "rules_review":
                return existing
            rules = self.session.scalar(select(LeagueRulesVersion).where(LeagueRulesVersion.league_id == league.id, LeagueRulesVersion.status == "approved").order_by(LeagueRulesVersion.version.desc()))
            if not rules:
                raise DomainError("Approve next-season rules before preparing development")
            policy = RulesProposal.from_payload(rules.proposal)
            history_ids = select(RosterMembership.player_id).join(Franchise).where(Franchise.league_id == league.id)
            players = list(self.session.scalars(select(Player).where(Player.id.in_(history_ids), Player.career_status == "active").order_by(Player.id)))
            games = SeasonService.completed_games(self.session, season.id) + SeasonService.completed_games(self.session, season.id, "playoffs")
            statistics = {row["player_id"]: row for row in aggregate_players(games)}
            success = {row["franchise_id"]: row["points"] / max(1, 2 * row["games"]) for row in standings(SeasonService.season_team_ids(self.session, season.id), SeasonService.completed_games(self.session, season.id))}
            participation = self.session.execute(select(PlayerGameStatistics.player_id, PlayerGameStatistics.franchise_id, func.count()).join(SeasonGame).where(SeasonGame.season_id == season.id).group_by(PlayerGameStatistics.player_id, PlayerGameStatistics.franchise_id)).all()
            primary_teams = {}
            for player_id, team_id, count in sorted(participation, key=lambda row: (-row[2], row[1])):
                primary_teams.setdefault(player_id, team_id)
            for player in players:
                attributes = next((a for a in player.attributes if a.season == season.season), None)
                goalie = next((a for a in player.goalie_attributes if a.season == season.season), None)
                if not attributes:
                    raise DomainError(f"{player.name} is missing current-season rating history")
                team_id = primary_teams.get(player.id)
                gm = self.session.scalar(select(GeneralManager).where(GeneralManager.current_franchise_id == team_id, GeneralManager.job_status == "active")) if team_id else None
                proposal = development_proposal(player.primary_position, {key: getattr(attributes, key) for key in SKATER_ATTRIBUTES}, {key: getattr(goalie, key) for key in GOALIE_ATTRIBUTES} if goalie else {}, player.overall_rating, player.potential_rating, player.league_experience, int(statistics.get(player.id, {}).get("games", 0)), policy, game_seed(season.random_seed, f"development-{player.id}"), player.morale, player.consistency, player.injury_proneness, success.get(team_id, .5), gm.attributes.player_development if gm else 50)
                proposal |= {"rules_id": rules.id, "rules_fingerprint": rules.fingerprint, "previous_overall": player.overall_rating, "next_season": league.current_season + 1}
                self.session.add(DevelopmentReview(season_id=season.id, player_id=player.id, proposal=proposal))
            operation.result = {"stage": "development_review", "rules_id": rules.id}
            season.status = "offseason_running"
            record_activity(self.session, "development_prepared", f"Prepared {len(players)} reviewable development/retirement proposals for season {league.current_season + 1}.", league=league)
            self.session.flush()
            return list(self.session.scalars(select(DevelopmentReview).where(DevelopmentReview.season_id == season.id).order_by(DevelopmentReview.id)))

    def approve_development(self, league_id: int, review_id: int, request: DevelopmentApproval) -> DevelopmentReview:
        with write_transaction(self.session):
            league = self.league(league_id)
            season = SeasonService.season(self.session, league_id, league.current_season)
            review = self.leagues.require(DevelopmentReview, review_id)
            if review.season_id != season.id:
                raise DomainError("Development review not found in this offseason", 404)
            if review.status == "approved":
                if review.proposal["retire"] != request.retire:
                    raise DomainError("This review was already approved with a different retirement decision")
                return review
            review.proposal = review.proposal | {"retire": request.retire}
            review.status = "approved"
            player = self.leagues.require(Player, review.player_id)
            record_activity(self.session, "development_approved", f"The commissioner approved {player.name}'s next-season development and retirement decision.", league=league, player_id=player.id)
        return review

    def draft_order(self, league: League) -> list[int]:
        season = SeasonService.season(self.session, league.id, league.current_season)
        return [row["franchise_id"] for row in reversed(standings(SeasonService.season_team_ids(self.session, season.id), SeasonService.completed_games(self.session, season.id)))]

    def approve_development_batch(self, league_id: int, request: DevelopmentBatch) -> list[DevelopmentReview]:
        with write_transaction(self.session):
            league = self.league(league_id)
            season = SeasonService.season(self.session, league_id, league.current_season)
            reviews = list(self.session.scalars(select(DevelopmentReview).where(DevelopmentReview.season_id == season.id).order_by(DevelopmentReview.id)))
            requested = {entry.review_id: entry.retire for entry in request.reviews}
            if set(requested) != {review.id for review in reviews}:
                raise DomainError("The development review set changed. Refresh before batch approval.")
            changed = 0
            for review in reviews:
                if review.status == "approved":
                    if review.proposal["retire"] != requested[review.id]:
                        raise DomainError("An already-approved retirement decision cannot be silently changed")
                    continue
                review.proposal = review.proposal | {"retire": requested[review.id]}
                review.status = "approved"
                changed += 1
            if changed:
                record_activity(self.session, "development_approved", f"The commissioner reviewed and approved {changed} next-season development and retirement decisions as a batch.", league=league)
        return reviews

    def create_prospect(self, league_id: int, request: ProspectCreate) -> DraftProspect:
        with write_transaction(self.session):
            league = self.league(league_id)
            if self.operation(league).result.get("stage") == "rules_review":
                raise DomainError("Prepare development to freeze next-season rules before adding prospects")
            team = self.leagues.require(Franchise, request.eligible_franchise_id)
            if team.league_id != league.id or not team.active:
                raise DomainError("Eligible franchise must be active in this league", 422)
            profile = request.profile
            if profile.character_universe.casefold() != team.character_universe.casefold():
                raise DomainError("Draft prospects must come from the selecting franchise's universe", 422)
            if profile.career_status != "active" or profile.league_experience != 0 or profile.franchise_id is not None:
                raise DomainError("A new prospect must be an unassigned rookie character", 422)
            key = identity(profile.name, profile.character_universe)
            if self.session.scalar(select(Player.id).where(Player.identity_key == key)) or self.session.scalar(select(GeneralManager.id).where(GeneralManager.identity_key == key, GeneralManager.job_status == "active")):
                raise DomainError("This character already has a player career or active executive role")
            if " ".join(profile.name.casefold().split()) == "wayne gretzky":
                raise DomainError("The grandfathered Gretzky exception requires imported established history; it cannot enter through a new draft", 422)
            values = profile.model_dump(mode="json")
            values["attributes"]["season"] = league.current_season + 1
            if values.get("goalie_attributes"):
                values["goalie_attributes"]["season"] = league.current_season + 1
            prospect = DraftProspect(league_id=league.id, season=league.current_season + 1, eligible_franchise_id=team.id, identity_key=key, profile=values)
            self.session.add(prospect)
            record_activity(self.session, "prospect_proposed", f"{profile.name} was proposed for {team.name}'s eligible draft pool; commissioner approval is pending.", league=league, franchise_id=team.id)
        return prospect

    def approve_prospect(self, league_id: int, prospect_id: int, request: ProspectApproval) -> DraftProspect:
        with write_transaction(self.session):
            league = self.league(league_id)
            prospect = self.leagues.require(DraftProspect, prospect_id)
            if prospect.league_id != league.id or prospect.season != league.current_season + 1:
                raise DomainError("Prospect not found in the current draft", 404)
            if prospect.status == "proposed":
                prospect.status = "approved"
                prospect.approval_notes = request.notes
                record_activity(self.session, "prospect_approved", f"The commissioner approved {prospect.profile['name']}'s character eligibility and ratings for the draft.", league=league, franchise_id=prospect.eligible_franchise_id)
        return prospect

    def pick(self, league_id: int, request: DraftPickRequest) -> DraftSelection:
        with write_transaction(self.session):
            league = self.league(league_id)
            prospect = self.leagues.require(DraftProspect, request.prospect_id)
            existing = self.session.scalar(select(DraftSelection).where(DraftSelection.prospect_id == prospect.id))
            if existing:
                if existing.league_id == league.id and existing.season == league.current_season + 1 and existing.selection_number == request.expected_selection_number:
                    return existing
                raise DomainError("This prospect was already selected")
            if prospect.league_id != league.id or prospect.season != league.current_season + 1 or prospect.status != "approved":
                raise DomainError("Choose a commissioner-approved prospect in the current draft")
            selections = self.session.scalars(select(DraftSelection).where(DraftSelection.league_id == league.id, DraftSelection.season == league.current_season + 1)).all()
            number = len(selections) + 1
            if number != request.expected_selection_number or number > 16:
                raise DomainError("Draft order changed. Refresh before selecting.")
            team_id = self.draft_order(league)[number - 1]
            if team_id != prospect.eligible_franchise_id:
                raise DomainError("This prospect does not belong to the current selecting franchise's eligible pool")
            if len(self.leagues.repo.roster(team_id)) >= 9:
                raise DomainError("Release an established player to make room before drafting")
            profile = PlayerCreate(**prospect.profile)
            values = profile.model_dump(exclude={"attributes", "goalie_attributes", "franchise_id", "assigned_position"})
            if self.session.scalar(select(Player.id).where(Player.identity_key == prospect.identity_key)):
                raise DomainError("This character already has a canonical player identity")
            player = Player(**values, identity_key=prospect.identity_key)
            self.session.add(player)
            self.session.flush()
            player.attributes.append(PlayerAttributes(**profile.attributes.model_dump(), overall_rating=profile.overall_rating, potential_rating=profile.potential_rating, morale=profile.morale, consistency=profile.consistency, injury_proneness=profile.injury_proneness))
            if profile.goalie_attributes:
                player.goalie_attributes.append(GoalieAttributes(**profile.goalie_attributes.model_dump()))
            self.leagues.validate_roster_position(player, request.assigned_position, league.current_season + 1)
            self.session.add(RosterMembership(player_id=player.id, franchise_id=team_id, season=league.current_season + 1, start_date=league.current_date, assigned_position=request.assigned_position))
            selection = DraftSelection(league_id=league.id, season=league.current_season + 1, selection_number=number, franchise_id=team_id, prospect_id=prospect.id, player_id=player.id, ratings_at_selection=prospect.profile)
            self.session.add(selection)
            prospect.status = "selected"
            record_activity(self.session, "draft_selected", f"{profile.name} was selected at pick {number} for season {league.current_season + 1}.", league=league, franchise_id=team_id, player_id=player.id)
        return selection

    def sign(self, league_id: int, request: FreeAgentSigning) -> Player:
        with write_transaction(self.session):
            league = self.league(league_id)
            team = self.leagues.require(Franchise, request.franchise_id)
            player = self.leagues.require(Player, request.player_id)
            if team.league_id != league.id or not team.active or player.career_status != "active":
                raise DomainError("Signing requires an active franchise and playing career in this league")
            established = self.session.scalar(select(RosterMembership.id).join(Franchise).where(RosterMembership.player_id == player.id, Franchise.league_id == league.id))
            if not established:
                raise DomainError("Free agency is restricted to established league players; new characters must enter through the draft")
            current = self.session.scalar(select(RosterMembership).where(RosterMembership.player_id == player.id, RosterMembership.end_date.is_(None)))
            if current:
                if current.franchise_id == team.id and current.assigned_position == request.assigned_position:
                    return player
                raise DomainError("This player already has a current franchise")
            if len(self.leagues.repo.roster(team.id)) >= 9:
                raise DomainError("The active roster is full")
            rating_season = league.current_season + 1 if any(a.season == league.current_season + 1 for a in player.attributes) else league.current_season
            self.leagues.validate_roster_position(player, request.assigned_position, rating_season)
            self.session.add(RosterMembership(player_id=player.id, franchise_id=team.id, season=rating_season, start_date=league.current_date, assigned_position=request.assigned_position))
            record_activity(self.session, "free_agent_signed", f"{player.name} signed with {team.name} as an established free agent.", league=league, franchise_id=team.id, player_id=player.id)
        return player

    def release(self, league_id: int, request: PlayerRelease) -> Player:
        with write_transaction(self.session):
            league = self.league(league_id)
            player = self.leagues.require(Player, request.player_id)
            membership = self.leagues.require(RosterMembership, request.expected_membership_id)
            team = self.leagues.require(Franchise, membership.franchise_id)
            if membership.player_id != player.id or team.league_id != league.id or membership.end_date is not None:
                raise DomainError("Player affiliation changed. Refresh before releasing.")
            membership.end_date = league.current_date
            membership.roster_status = "inactive"
            record_activity(self.session, "roster_released", f"{player.name} was released by {team.name} into established-player free agency.", league=league, franchise_id=team.id, player_id=player.id)
        return player

    def automate_draft(self, league_id: int, usage_id: int) -> dict:
        """Apply a logged AI draft class and let each deterministic GM make its pick."""
        from app.agents.deterministic import ScoutedPlayer
        from app.services.trades import gm_agent

        with write_transaction(self.session):
            league = self.league(league_id)
            operation = self.operation(league)
            if operation.result.get("automated_draft_complete"):
                return operation.result.get("automation_summary", {})
            usage = self.leagues.require(AIUsageRecord, usage_id)
            if usage.league_id != league.id or usage.status != "complete" or usage.purpose != "draft_classes" or not usage.result:
                raise DomainError("Choose a completed, league-wide AI draft class")
            content = AIContent.model_validate(usage.result)
            teams = SeasonService.teams(self.session, league.id)
            team_map = {team.id: team for team in teams}
            if len(teams) != 16 or len(content.draft_classes) != 16 or {draft.franchise_id for draft in content.draft_classes} != set(team_map):
                raise DomainError("The generated draft class no longer matches all sixteen active franchises")
            if operation.result.get("stage") == "rules_review":
                raise DomainError("Review next-season rules before automating the draft")
            next_season = league.current_season + 1
            self._ensure_active_gms(league, teams, next_season)
            reviews = list(self.session.scalars(select(DevelopmentReview).where(DevelopmentReview.season_id == SeasonService.season(self.session, league.id, league.current_season).id)))
            for review in reviews:
                if review.status != "approved":
                    review.status = "approved"
            if reviews:
                record_activity(self.session, "development_auto_approved", f"The commissioner ran offseason automation; approved {len(reviews)} deterministic development and retirement decisions using their proposed outcomes.", league=league)

            retired_ids = {review.player_id for review in reviews if review.proposal.get("retire")}
            for member in self.session.scalars(select(RosterMembership).join(Franchise).where(Franchise.league_id == league.id, RosterMembership.end_date.is_(None), RosterMembership.player_id.in_(retired_ids))):
                member.end_date = league.current_date
                member.roster_status = "inactive"
                player = self.leagues.require(Player, member.player_id)
                team = self.leagues.require(Franchise, member.franchise_id)
                record_activity(self.session, "retirement_roster_move", f"{player.name} was removed from {team.name}'s next-season roster after the approved development model projected retirement.", league=league, franchise_id=team.id, player_id=player.id)

            prospect_by_team: dict[int, list[DraftProspect]] = {}
            for franchise_class in content.draft_classes:
                team = team_map[franchise_class.franchise_id]
                if any(candidate.character_universe.casefold() != team.character_universe.casefold() for candidate in franchise_class.prospects):
                    raise DomainError(f"{team.name}'s draft class does not match its character theme")
                team_prospects = []
                for candidate in franchise_class.prospects:
                    if " ".join(candidate.name.casefold().split()) == "wayne gretzky":
                        raise DomainError("Wayne Gretzky can only enter as an imported established career")
                    key = identity(candidate.name, candidate.character_universe)
                    if self.session.scalar(select(Player.id).where(Player.identity_key == key)) or self.session.scalar(select(GeneralManager.id).where(GeneralManager.identity_key == key, GeneralManager.job_status == "active")):
                        raise DomainError(f"{candidate.name} already has a player identity or active executive role")
                    profile = PlayerCreate(
                        name=candidate.name, character_universe=candidate.character_universe,
                        primary_position=candidate.primary_position, secondary_positions=[],
                        archetype=candidate.archetype, overall_rating=candidate.overall_rating,
                        potential_rating=candidate.potential_rating, league_experience=0,
                        career_status="active",
                        attributes={"season": next_season, **{item.attribute: item.value for item in candidate.attributes}},
                        goalie_attributes={"season": next_season, **{item.attribute: item.value for item in candidate.goalie_attributes}} if candidate.primary_position == "G" else None,
                    )
                    prospect = DraftProspect(
                        league_id=league.id, season=next_season, eligible_franchise_id=team.id,
                        identity_key=key, profile=profile.model_dump(mode="json"), status="approved",
                        approval_notes=f"Automatically generated and eligibility-validated by AI draft class usage {usage.id}; selecting GM decides the pick.",
                    )
                    self.session.add(prospect)
                    self.session.flush()
                    team_prospects.append(prospect)
                    record_activity(self.session, "prospect_auto_approved", f"{candidate.name} entered {team.name}'s eligible draft class from AI usage {usage.id}; the GM will choose among candidates.", league=league, franchise_id=team.id)
                prospect_by_team[team.id] = team_prospects

            recovery_signings = self._draft_approved_players(league, teams, prospect_by_team)
            summary = {"draft_usage_id": usage.id, "draft_prospects": 48, "draft_selections": 16, "development_decisions": len(reviews), "draft_recovery_signings": recovery_signings}
            operation.result = operation.result | {"automated_draft_complete": True, "automation_summary": summary, "automation_stage": "draft_complete"}
            record_activity(self.session, "offseason_draft_automated", f"Automated offseason generated 48 eligible prospects and had each GM make its pick (AI usage {usage.id}).", league=league)
        return summary

    def _ensure_active_gms(self, league: League, teams: list[Franchise], next_season: int) -> None:
        for team in teams:
            active_gm = self.session.scalar(select(GeneralManager).where(GeneralManager.current_franchise_id == team.id, GeneralManager.job_status == "active"))
            if active_gm:
                continue
            candidates = list(self.session.scalars(select(GeneralManager).where(GeneralManager.job_status == "unassigned", GeneralManager.current_franchise_id.is_(None), GeneralManager.character_universe == team.character_universe).order_by(GeneralManager.id)))
            candidates = [candidate for candidate in candidates if not self.session.scalar(select(Player.id).where(Player.identity_key == candidate.identity_key, Player.career_status == "active"))]
            if not candidates:
                raise DomainError(f"{team.name} has no eligible unassigned GM; appoint one before automating the offseason")
            candidate = max(candidates, key=lambda item: (item.attributes.leadership, item.executive_experience, -item.id))
            candidate.current_franchise_id = team.id
            candidate.job_status = "active"
            self.session.add(GeneralManagerTenure(gm_id=candidate.id, franchise_id=team.id, started_season=next_season))
            record_activity(self.session, "gm_appointed", f"{candidate.character_name} was appointed to fill {team.name}'s GM vacancy during automated offseason management.", league=league, franchise_id=team.id, gm_id=candidate.id)

    def _draft_approved_players(self, league: League, teams: list[Franchise], prospect_by_team: dict[int, list[DraftProspect]]) -> int:
        """Plan the incoming player, cut and complete legal lineup before writing.

        Called inside the enclosing draft transaction. Existing selections are
        immutable, including commissioner picks made before automation.
        """
        from app.agents.deterministic import DeterministicGMAgent, ScoutedPlayer
        from app.agents.interfaces import RosterDecision
        from app.services.trades import gm_agent

        order = self.draft_order(league)
        if len(order) != 16 or set(order) != {team.id for team in teams}:
            raise DomainError("The engine could not derive a complete draft order from recorded standings")
        next_season = league.current_season + 1
        history_ids = select(RosterMembership.player_id).join(Franchise).where(Franchise.league_id == league.id)
        current_ids = select(RosterMembership.player_id).where(RosterMembership.end_date.is_(None))
        retiring_ids = {review.player_id for review in self.session.scalars(select(DevelopmentReview).join(LeagueSeason).where(LeagueSeason.league_id == league.id, LeagueSeason.season == league.current_season)) if review.proposal.get('retire')}
        available_free = set(self.session.scalars(select(Player.id).where(Player.id.in_(history_ids), Player.id.not_in(current_ids), Player.career_status == 'active', Player.id.not_in(retiring_ids))))
        goalie_eligible = set(self.session.scalars(select(GoalieAttributes.player_id).where(GoalieAttributes.season.in_((league.current_season, next_season)))))
        recovery_signings = 0

        def complete_roster(agent, projected):
            """Find a matching with a hard budget for established free agents."""
            ordered = sorted(projected, key=lambda player_id: (-agent.value_player(player_id).internal_value, player_id))
            free = sorted(available_free, key=lambda player_id: (-agent.value_player(player_id).internal_value, player_id))
            candidates = {position: [player_id for player_id in (*ordered, *free) if position in (agent.players[player_id].position, *agent.players[player_id].secondary_positions) and (position != 'G' or player_id in goalie_eligible)] for position in ('C', 'LW', 'RW', 'LD', 'RD', 'G')}
            slots = sorted(candidates, key=lambda slot: (len(candidates[slot]), slot))
            budget = 9 - len(projected)

            def choose(index, assigned, used, additions):
                if index == len(slots):
                    return assigned.copy()
                slot = slots[index]
                for player_id in candidates[slot]:
                    added = int(player_id in available_free)
                    if player_id in used or additions + added > budget:
                        continue
                    assigned[slot] = player_id
                    result = choose(index + 1, assigned, used | {player_id}, additions + added)
                    if result is not None:
                        return result
                assigned.pop(slot, None)
                return None

            matched = choose(0, {}, set(), 0)
            if matched is None:
                return None, ()
            additions = tuple(sorted(set(matched.values()) & available_free))
            complete = ordered + [player_id for player_id in additions if player_id not in ordered]
            assignments = [(player_id, slot) for slot, player_id in matched.items()]
            assignments += [(player_id, f'B{index}') for index, player_id in enumerate((item for item in complete if item not in matched.values()), 1)]
            return RosterDecision(tuple(assignments), 'Complete roster planned with eligible established free-agent depth.'), additions

        for number, team_id in enumerate(order, start=1):
            if self.session.scalar(select(DraftSelection).where(DraftSelection.league_id == league.id, DraftSelection.season == next_season, DraftSelection.franchise_id == team_id)):
                continue
            agent = gm_agent(self.session, team_id)
            roster = self.leagues.repo.roster(team_id)
            if len(roster) > 9:
                raise DomainError("Resolve the roster capacity violation before the annual draft")
            plans = []
            for prospect in prospect_by_team.get(team_id, []):
                profile = PlayerCreate(**prospect.profile)
                team = self.leagues.require(Franchise, team_id)
                if prospect.status != "approved" or prospect.eligible_franchise_id != team_id or profile.character_universe.casefold() != team.character_universe.casefold() or profile.league_experience != 0 or profile.career_status != "active":
                    raise DomainError("The draft pool contains an ineligible prospect")
                if identity(profile.name, profile.character_universe) != prospect.identity_key or " ".join(profile.name.casefold().split()) == "wayne gretzky":
                    raise DomainError("A prospect has an invalid or restricted character identity")
                if self.session.scalar(select(Player.id).where(Player.identity_key == prospect.identity_key)) or self.session.scalar(select(GeneralManager.id).where(GeneralManager.identity_key == prospect.identity_key, GeneralManager.job_status == "active")):
                    raise DomainError("A draft character already has a player career or active GM role")
                fake_id = -prospect.id
                if profile.goalie_attributes:
                    goalie_eligible.add(fake_id)
                agent.players[fake_id] = ScoutedPlayer(fake_id, profile.primary_position, tuple(profile.secondary_positions), profile.overall_rating, profile.potential_rating, 0, profile.character_universe, profile.archetype, profile.consistency, profile.injury_proneness)
                # At capacity, consider every cut with the incoming player in
                # place. A versatile rookie may legally replace a starter.
                cuts = agent.roster_ids if len(roster) == 9 else (None, *agent.roster_ids)
                for outgoing in cuts:
                    projected = tuple(player_id for player_id in agent.roster_ids if player_id != outgoing) + (fake_id,)
                    projected_agent = DeterministicGMAgent(agent.gm_id, team_id, agent.universe, agent.philosophy, agent.public, agent.private, agent.players, projected, agent.ownership)
                    decision, additions = complete_roster(projected_agent, projected)
                    if decision is None:
                        continue
                    score = agent.value_player(fake_id).internal_value - (agent.value_player(outgoing).internal_value if outgoing else 0)
                    plans.append((score, -prospect.id, -(outgoing or 0), prospect, profile, outgoing, decision, additions))
            if not plans:
                team = self.leagues.require(Franchise, team_id)
                raise DomainError(f"{team.name} needs approved eligible prospects that permit a complete nine-player-or-smaller lineup; no player was released")
            _, _, _, selected, profile, outgoing, decision, additions = max(plans, key=lambda plan: plan[:3])
            player = Player(**profile.model_dump(exclude={"attributes", "goalie_attributes", "franchise_id", "assigned_position"}), identity_key=selected.identity_key)
            self.session.add(player)
            self.session.flush()
            player.attributes.append(PlayerAttributes(**profile.attributes.model_dump(), overall_rating=profile.overall_rating, potential_rating=profile.potential_rating, morale=profile.morale, consistency=profile.consistency, injury_proneness=profile.injury_proneness))
            if profile.goalie_attributes:
                player.goalie_attributes.append(GoalieAttributes(**profile.goalie_attributes.model_dump()))
            for member in roster:
                member.end_date = league.current_date
                member.roster_status = "inactive"
            self.session.flush()
            for player_id, slot in decision.assignments:
                actual_id = player.id if player_id == -selected.id else player_id
                assigned = player if actual_id == player.id else self.leagues.require(Player, actual_id)
                rating_season = next_season if any(attribute.season == next_season for attribute in assigned.attributes) else league.current_season
                self.leagues.validate_roster_position(assigned, slot, rating_season)
                self.session.add(RosterMembership(player_id=actual_id, franchise_id=team_id, season=rating_season, start_date=league.current_date, assigned_position=slot))
            for signed_id in additions:
                available_free.remove(signed_id)
                recovery_signings += 1
                signed = self.leagues.require(Player, signed_id)
                record_activity(self.session, 'free_agent_signed', f'{signed.name} signed as established-player depth in the GM’s complete draft roster recovery plan.', league=league, franchise_id=team_id, player_id=signed_id, gm_id=agent.gm_id)
            if outgoing:
                available_free.add(outgoing)
                released = self.leagues.require(Player, outgoing)
                record_activity(self.session, "roster_released", f"{released.name} entered established-player free agency after the GM evaluated the incoming prospect and a complete legal roster.", league=league, franchise_id=team_id, player_id=outgoing)
            self.session.add(DraftSelection(league_id=league.id, season=next_season, selection_number=number, franchise_id=team_id, prospect_id=selected.id, player_id=player.id, ratings_at_selection=selected.profile))
            selected.status = "selected"
            record_activity(self.session, "draft_selected", f"The GM selected {profile.name} at pick {number} after evaluating the complete roster transaction.", league=league, franchise_id=team_id, player_id=player.id, gm_id=agent.gm_id)
            self.session.flush()
        return recovery_signings

    def automate_reviewed_draft(self, league_id: int) -> dict:
        """Run ordinary management using already approved prospects, without AI."""
        with write_transaction(self.session):
            league = self.league(league_id)
            operation = self.operation(league)
            if operation.result.get("automated_draft_complete"):
                return operation.result.get("automation_summary", {})
            if operation.result.get("stage") == "rules_review":
                raise DomainError("Prepare development under approved next-season rules before drafting")
            teams = SeasonService.teams(self.session, league.id)
            if len(teams) != 16:
                raise DomainError("The annual draft requires sixteen active franchises")
            self._ensure_active_gms(league, teams, league.current_season + 1)
            season = SeasonService.season(self.session, league.id, league.current_season)
            reviews = list(self.session.scalars(select(DevelopmentReview).where(DevelopmentReview.season_id == season.id)))
            for review in reviews:
                review.status = "approved"
            retired_ids = {review.player_id for review in reviews if review.proposal.get("retire")}
            for member in self.session.scalars(select(RosterMembership).join(Franchise).where(Franchise.league_id == league.id, RosterMembership.end_date.is_(None), RosterMembership.player_id.in_(retired_ids))):
                member.end_date = league.current_date
                member.roster_status = "inactive"
                record_activity(self.session, "retirement_roster_move", "An approved retirement closed the player's next-season roster assignment.", league=league, franchise_id=member.franchise_id, player_id=member.player_id)
            self.session.flush()
            prospects = list(self.session.scalars(select(DraftProspect).where(DraftProspect.league_id == league.id, DraftProspect.season == league.current_season + 1, DraftProspect.status == "approved").order_by(DraftProspect.id)))
            pools = {team.id: [prospect for prospect in prospects if prospect.eligible_franchise_id == team.id] for team in teams}
            recovery_signings = self._draft_approved_players(league, teams, pools)
            summary = {"draft_prospects": len(prospects), "draft_selections": 16, "development_decisions": len(reviews), "draft_recovery_signings": recovery_signings}
            operation.result = operation.result | {"automated_draft_complete": True, "automation_summary": summary, "automation_stage": "draft_complete"}
            record_activity(self.session, "offseason_draft_automated", "GMs completed the annual draft using commissioner-approved prospects and legal roster transactions.", league=league)
        return summary

    def automate_lineups_and_free_agency(self, league_id: int) -> dict:
        from app.services.trades import gm_agent

        with write_transaction(self.session):
            league = self.league(league_id)
            operation = self.operation(league)
            if operation.result.get("automation_stage") in ("lineups_complete", "complete"):
                return operation.result.get("automation_summary", {})
            if not operation.result.get("automated_draft_complete"):
                raise DomainError("Generate the AI draft class and have GMs pick before filling free agency and lineups")
            teams = SeasonService.teams(self.session, league.id)
            reviews = self.session.scalars(select(DevelopmentReview).join(LeagueSeason).where(LeagueSeason.league_id == league.id, LeagueSeason.season == league.current_season)).all()
            retiring = {review.player_id for review in reviews if review.proposal.get("retire")}
            historical = select(RosterMembership.player_id).join(Franchise).where(Franchise.league_id == league.id)
            current = select(RosterMembership.player_id).where(RosterMembership.end_date.is_(None))
            free_agents = list(self.session.scalars(select(Player).where(Player.id.in_(historical), Player.id.not_in(current), Player.career_status == "active", Player.id.not_in(retiring)).order_by(Player.id)))
            signed = 0
            next_season = league.current_season + 1
            for team in teams:
                while len(self.leagues.repo.roster(team.id)) < 9 and free_agents:
                    agent = gm_agent(self.session, team.id)
                    roster = self.leagues.repo.roster(team.id)
                    missing = [position for position in ("C", "LW", "RW", "LD", "RD", "G") if not any(item.assigned_position == position for item in roster)]
                    candidates = [player for player in free_agents if player.career_status == "active" and (not missing or any(position in (player.primary_position, *player.secondary_positions) for position in missing))]
                    if not candidates:
                        break
                    player = max(candidates, key=lambda item: (agent.value_player(item.id).internal_value, -item.id))
                    eligible = [position for position in missing if position in (player.primary_position, *player.secondary_positions)]
                    slot = eligible[0] if eligible else next((position for position in ("B1", "B2", "B3") if position not in {item.assigned_position for item in roster}), None)
                    if not slot:
                        break
                    rating_season = next_season if any(attribute.season == next_season for attribute in player.attributes) else league.current_season
                    self.leagues.validate_roster_position(player, slot, rating_season)
                    self.session.add(RosterMembership(player_id=player.id, franchise_id=team.id, season=next_season, start_date=league.current_date, assigned_position=slot))
                    self.session.flush()
                    free_agents.remove(player)
                    signed += 1
                    record_activity(self.session, "free_agent_signed", f"{team.name}'s GM signed established free agent {player.name} at {slot} to meet a next-season roster need.", league=league, franchise_id=team.id, player_id=player.id, gm_id=agent.gm_id)
                roster = self.leagues.repo.roster(team.id)
                agent = gm_agent(self.session, team.id)
                decision = agent.choose_roster(agent.evaluate_team(team.id))
                if not decision.assignments:
                    raise DomainError(f"{team.name} needs commissioner help to form an eligible next-season starting lineup")
                for member in roster:
                    member.end_date = league.current_date
                    member.roster_status = "inactive"
                self.session.flush()
                for player_id, slot in decision.assignments:
                    self.session.add(RosterMembership(player_id=player_id, franchise_id=team.id, season=next_season, start_date=league.current_date, assigned_position=slot))
                record_activity(self.session, "gm_lineup_applied", f"{team.name}'s GM set the next-season lineup and bench from the eligible roster.", league=league, franchise_id=team.id, gm_id=agent.gm_id)
            summary = operation.result.get("automation_summary", {}) | {"established_free_agents_signed": signed + operation.result.get("automation_summary", {}).get("draft_recovery_signings", 0), "automated_lineups": len(teams)}
            operation.result = operation.result | {"automation_summary": summary, "automation_stage": "lineups_complete"}
            record_activity(self.session, "offseason_management_automated", f"GMs filled established-player vacancies and set next-season lineups for {len(teams)} franchises.", league=league)
        return summary

    def advance(self, league_id: int, request: RunPhase) -> LeagueOperation:
        with write_transaction(self.session):
            existing = self.session.scalar(select(LeagueOperation).where(LeagueOperation.request_key == str(request.request_key)))
            if existing:
                if (existing.league_id, existing.season, existing.action) != (league_id, request.expected_season, "advance"):
                    raise DomainError("Request key belongs to another operation")
                return existing
            league = self.league(league_id)
            if league.current_season != request.expected_season:
                raise DomainError("League season changed. Refresh before advancing.")
            season = SeasonService.season(self.session, league.id, league.current_season)
            offseason = self.operation(league)
            if offseason.result.get("stage") == "rules_review":
                raise DomainError("Prepare and approve development before advancing")
            reviews = list(self.session.scalars(select(DevelopmentReview).where(DevelopmentReview.season_id == season.id)))
            if any(review.status != "approved" for review in reviews):
                raise DomainError("Approve every development/retirement proposal before advancing")
            picks = list(self.session.scalars(select(DraftSelection).where(DraftSelection.league_id == league.id, DraftSelection.season == league.current_season + 1)))
            if len(picks) != 16:
                raise DomainError("Every franchise must select its one new character before advancing")
            teams = SeasonService.teams(self.session, league.id)
            conferences = {team.conference for team in teams if team.conference}
            if len(teams) != 16 or any(not team.conference for team in teams) or len(conferences) != 2 or any(sum(team.conference == conference for team in teams) != 8 for conference in conferences):
                raise DomainError("The next season requires sixteen active franchises in two conferences of eight")
            next_season = league.current_season + 1
            for review in reviews:
                player = self.leagues.require(Player, review.player_id)
                if player.career_status == "retired":
                    continue
                proposal = review.proposal
                player.league_experience = proposal["league_experience"]
                if proposal["retire"]:
                    player.career_status = "retired"
                    for membership in self.session.scalars(select(RosterMembership).where(RosterMembership.player_id == player.id, RosterMembership.end_date.is_(None))):
                        membership.end_date = league.current_date
                        membership.roster_status = "inactive"
                    record_activity(self.session, "player_retired", f"{player.name}'s permanent retirement took effect after commissioner review.", league=league, player_id=player.id)
                    continue
                player.overall_rating = proposal["overall_rating"]
                player.potential_rating = proposal["potential_rating"]
                context = proposal.get("season_context", {"morale": player.morale, "consistency": player.consistency, "injury_proneness": player.injury_proneness})
                for key, value in context.items():
                    setattr(player, key, value)
                player.attributes.append(PlayerAttributes(season=next_season, overall_rating=player.overall_rating, potential_rating=player.potential_rating, **proposal["attributes"], **context))
                if proposal["goalie_attributes"]:
                    player.goalie_attributes.append(GoalieAttributes(season=next_season, **proposal["goalie_attributes"]))
            injury_replacements = list(self.session.scalars(select(RosterMembership).join(Franchise).where(
                Franchise.league_id == league.id, RosterMembership.end_date.is_(None), RosterMembership.injury_replacement.is_(True),
            )))
            for replacement in injury_replacements:
                replacement.end_date = league.current_date
                replacement.roster_status = "inactive"
                replacement.injury_replacement = False
                for injury in self.session.scalars(select(PlayerInjury).where(PlayerInjury.replacement_player_id == replacement.player_id)):
                    injury.replacement_player_id = None
                player = self.leagues.require(Player, replacement.player_id)
                record_activity(self.session, "injury_replacement_released", f"{player.name} returned to established-player free agency at offseason roster reset.", league=league, franchise_id=replacement.franchise_id, player_id=player.id)
            for injured_member in self.session.scalars(select(RosterMembership).join(Franchise).where(
                Franchise.league_id == league.id, RosterMembership.end_date.is_(None), RosterMembership.injured_reserve.is_(True), RosterMembership.injury_replacement.is_(False),
            )):
                injured_member.roster_status = "active"
                injured_member.injured_reserve = False
            memberships = list(self.session.scalars(select(RosterMembership).join(Franchise).where(Franchise.league_id == league.id, RosterMembership.end_date.is_(None))))
            for membership in memberships:
                if membership.season < next_season:
                    membership.end_date = league.current_date
                    membership.roster_status = "inactive"
            self.session.flush()
            for membership in memberships:
                if membership.season < next_season:
                    player = self.leagues.require(Player, membership.player_id)
                    if player.career_status == "active":
                        self.session.add(RosterMembership(player_id=player.id, franchise_id=membership.franchise_id, season=next_season, start_date=season_start_date(next_season), assigned_position=membership.assigned_position))
            for injury in self.session.scalars(select(PlayerInjury).where(PlayerInjury.season_id == season.id, PlayerInjury.remaining_games > 0)):
                injury.remaining_games = 0
            from app.services.gm_careers import executive_season_participants
            for gm_id in executive_season_participants(self.session, season):
                self.session.get(GeneralManager, gm_id).executive_experience += 1
            self.session.flush()
            # Require complete next-season lineups and GMs before committing any
            # historical change; all review applications roll back on failure.
            for team in SeasonService.teams(self.session, league.id):
                roster = self.leagues.repo.roster(team.id)
                if len(roster) > 9 or set(("C", "LW", "RW", "LD", "RD", "G")) - {member.assigned_position for member in roster}:
                    raise DomainError(f"Complete {team.name}'s next-season starting lineup before advancing")
                if not self.session.scalar(select(GeneralManager.id).where(GeneralManager.current_franchise_id == team.id, GeneralManager.job_status == "active")):
                    raise DomainError(f"{team.name} requires an active GM")
            operation = LeagueOperation(league_id=league.id, season=league.current_season, action="advance", request_key=str(request.request_key), status="complete", result={"next_season": next_season})
            self.session.add(operation)
            offseason.status = "complete"
            offseason.result = offseason.result | {"stage": "complete"}
            season.status = "offseason_complete"
            league.current_season = next_season
            league.current_date = season_start_date(next_season)
            record_activity(self.session, "season_advanced", f"Offseason review and draft completed. Season {next_season} is ready; no games were simulated automatically.", league=league)
        return operation
