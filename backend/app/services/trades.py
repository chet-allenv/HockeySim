from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.deterministic import DeterministicGMAgent, ScoutedPlayer
from app.agents.interfaces import TradeProposal
from app.models import Franchise, GeneralManager, GeneralManagerPrivateProfile, League, LeagueOperation, Player, RosterMembership, TradeNegotiationRecord, utcnow
from app.schemas.transactions import TradeCreate
from app.services.activity import record_activity
from app.services.league import DomainError, LeagueService, write_transaction

PUBLIC_GM_ATTRIBUTES = ("trading", "drafting", "player_development", "negotiation", "analytics", "leadership", "risk_management")


def gm_agent(session: Session, franchise_id: int, roster_ids: tuple[int, ...] | None = None) -> DeterministicGMAgent:
    team = session.get(Franchise, franchise_id)
    gm = session.scalar(select(GeneralManager).where(GeneralManager.current_franchise_id == franchise_id, GeneralManager.job_status == "active"))
    if not team or not gm:
        raise DomainError("Every participating franchise needs an active GM")
    players = {player.id: ScoutedPlayer(player.id, player.primary_position, tuple(player.secondary_positions), player.overall_rating, player.potential_rating, player.league_experience, player.character_universe, player.archetype, player.consistency, player.injury_proneness) for player in session.scalars(select(Player).where(Player.career_status == "active"))}
    membership_rows = session.scalars(select(RosterMembership).where(RosterMembership.end_date.is_(None), RosterMembership.roster_status == "active")).all()
    ownership = {member.player_id: member.franchise_id for member in membership_rows}
    private = session.get(GeneralManagerPrivateProfile, gm.id)
    philosophy = gm.archetype
    league = session.get(League, team.league_id)
    context = private.preferences.get("contextual_strategy", {}) if private else {}
    if league.current_phase == "offseason" and context.get("season") == league.current_season and context.get("franchise_id") == team.id:
        philosophy = context["strategy"]
    return DeterministicGMAgent(gm.id, team.id, team.character_universe, philosophy, {key: getattr(gm.attributes, key) for key in PUBLIC_GM_ATTRIBUTES}, private.preferences if private else {}, players, roster_ids if roster_ids is not None else tuple(sorted(player_id for player_id, owner in ownership.items() if owner == team.id)), ownership)


class TradeService:
    def __init__(self, session: Session):
        self.session = session
        self.leagues = LeagueService(session)

    def league(self, league_id: int) -> League:
        league = self.leagues.require(League, league_id)
        if league.current_phase != "offseason":
            raise DomainError("The reviewed trade window is the offseason")
        return league

    @staticmethod
    def proposal(record: TradeNegotiationRecord) -> TradeProposal:
        return TradeProposal(record.offering_franchise_id, record.receiving_franchise_id, tuple(record.offered_player_ids), tuple(record.requested_player_ids))

    def memberships(self, request: TradeCreate | TradeNegotiationRecord) -> dict[int, RosterMembership]:
        result = {}
        for team_id, player_ids in ((request.offering_franchise_id, request.offered_player_ids), (request.receiving_franchise_id, request.requested_player_ids)):
            for player_id in player_ids:
                player = self.leagues.require(Player, player_id)
                membership = self.session.scalar(select(RosterMembership).where(RosterMembership.player_id == player_id, RosterMembership.franchise_id == team_id, RosterMembership.end_date.is_(None), RosterMembership.roster_status == "active"))
                if player.career_status != "active" or not membership:
                    raise DomainError("A proposed player is retired or no longer owned by the expected franchise")
                result[player_id] = membership
        return result

    def create_record(self, league: League, request: TradeCreate) -> TradeNegotiationRecord:
        existing = self.session.scalar(select(TradeNegotiationRecord).where(TradeNegotiationRecord.request_key == str(request.request_key)))
        if existing:
            if (existing.league_id, existing.offering_franchise_id, existing.receiving_franchise_id, existing.offered_player_ids, existing.requested_player_ids) != (league.id, request.offering_franchise_id, request.receiving_franchise_id, request.offered_player_ids, request.requested_player_ids):
                raise DomainError("This request key belongs to a different trade")
            return existing
        teams = [self.leagues.require(Franchise, team_id) for team_id in (request.offering_franchise_id, request.receiving_franchise_id)]
        if any(team.league_id != league.id or not team.active for team in teams):
            raise DomainError("Trade partners must be active franchises in the same league")
        members = self.memberships(request)
        agents = [gm_agent(self.session, team.id) for team in teams]
        if any(len(agent.roster_ids) - len(giving) + len(receiving) > 9 for agent, giving, receiving in ((agents[0], request.offered_player_ids, request.requested_player_ids), (agents[1], request.requested_player_ids, request.offered_player_ids))):
            raise DomainError("The proposed exchange would exceed roster capacity")
        if request.parent_id:
            parent = self.leagues.require(TradeNegotiationRecord, request.parent_id)
            if parent.league_id != league.id or parent.season != league.current_season or {parent.offering_franchise_id, parent.receiving_franchise_id} != {team.id for team in teams} or parent.status in ("completed", "countered"):
                raise DomainError("Counteroffers must extend an unresolved current-season negotiation with the same partners")
            parent.status = "countered"
            parent.public_reasoning = "A counteroffer was proposed to improve the exchange."
        record = TradeNegotiationRecord(league_id=league.id, season=league.current_season, offering_franchise_id=teams[0].id, receiving_franchise_id=teams[1].id, offered_player_ids=request.offered_player_ids, requested_player_ids=request.requested_player_ids, expected_memberships={"players": {str(player_id): member.id for player_id, member in members.items()}, "gms": {str(agent.franchise_id): agent.gm_id for agent in agents}}, parent_id=request.parent_id, request_key=str(request.request_key))
        self.session.add(record)
        self.session.flush()
        record_activity(self.session, "trade_proposed", f"Trade proposal #{record.id} opened between {teams[0].name} and {teams[1].name}.", league=league)
        return record

    def create(self, league_id: int, request: TradeCreate) -> TradeNegotiationRecord:
        with write_transaction(self.session):
            return self.create_record(self.league(league_id), request)

    def validate_current(self, league: League, record: TradeNegotiationRecord) -> list[DeterministicGMAgent]:
        if record.league_id != league.id or record.season != league.current_season:
            raise DomainError("Negotiation does not belong to this league's current season")
        members = self.memberships(record)
        if {str(player_id): member.id for player_id, member in members.items()} != record.expected_memberships["players"]:
            raise DomainError("Player affiliations changed since this offer. Create a new proposal.")
        agents = [gm_agent(self.session, team_id) for team_id in (record.offering_franchise_id, record.receiving_franchise_id)]
        if {str(agent.franchise_id): agent.gm_id for agent in agents} != record.expected_memberships["gms"]:
            raise DomainError("A participating GM changed. Create a new proposal for the new executive.")
        return agents

    def _reject_stale_market_offer(self, league: League, record: TradeNegotiationRecord, *, require_acceptance: bool) -> bool:
        """Retire a stale market offer under the caller's serialized transaction.

        Missing executives, records and malformed history remain actionable
        errors. Only explicit ownership, appointment and roster drift turns an
        otherwise valid negotiation into a public rejection.
        """
        if record.league_id != league.id or record.season != league.current_season:
            raise DomainError("Negotiation does not belong to this league's current season")
        agents = [gm_agent(self.session, team_id) for team_id in (record.offering_franchise_id, record.receiving_franchise_id)]
        reason = None
        if {str(agent.franchise_id): agent.gm_id for agent in agents} != record.expected_memberships['gms']:
            reason = 'An executive appointment changed after this offer was recorded.'
        actual = {}
        for team_id, player_ids in ((record.offering_franchise_id, record.offered_player_ids), (record.receiving_franchise_id, record.requested_player_ids)):
            for player_id in player_ids:
                player = self.leagues.require(Player, player_id)
                member = self.session.scalar(select(RosterMembership).where(RosterMembership.player_id == player_id, RosterMembership.franchise_id == team_id, RosterMembership.end_date.is_(None), RosterMembership.roster_status == 'active'))
                if player.career_status != 'active' or member is None:
                    reason = 'A proposed player is no longer eligible or owned by the expected franchise.'
                else:
                    actual[str(player_id)] = member.id
        if actual != record.expected_memberships['players']:
            reason = reason or 'Player affiliations changed after this offer was recorded.'
        if reason is None:
            for agent, giving, receiving in ((agents[0], record.offered_player_ids, record.requested_player_ids), (agents[1], record.requested_player_ids, record.offered_player_ids)):
                projected_ids = tuple(sorted((set(agent.roster_ids) - set(giving)) | set(receiving)))
                projected = DeterministicGMAgent(agent.gm_id, agent.franchise_id, agent.universe, agent.philosophy, agent.public, agent.private, agent.players, projected_ids, agent.ownership)
                decision = projected.choose_roster(projected.evaluate_team(agent.franchise_id))
                if not decision.assignments or len(decision.assignments) > 9:
                    reason = 'The current rosters no longer permit a complete legal exchange.'
                    break
                try:
                    for player_id, slot in decision.assignments:
                        player = self.leagues.require(Player, player_id)
                        season = league.current_season + 1 if any(attributes.season == league.current_season + 1 for attributes in player.attributes) else league.current_season
                        self.leagues.validate_roster_position(player, slot, season)
                except DomainError as error:
                    if error.status == 404:
                        raise
                    reason = 'The current roster ratings or positions no longer support a legal exchange.'
                    break
            if reason is None and require_acceptance and any(agent.consider_trade(self.proposal(record)).status != 'accepted' for agent in agents):
                reason = 'Current independent roster evaluations no longer support the accepted offer.'
        if reason is None:
            return False
        record.status = 'rejected'
        record.public_reasoning = f'{reason} No players moved; the autonomous market continued.'
        record_activity(self.session, 'trade_rejected_stale', f'Trade proposal #{record.id} was rejected. {reason} No players moved.', league=league)
        return True

    def negotiate(self, league_id: int, trade_id: int, _market: bool = False) -> TradeNegotiationRecord:
        with write_transaction(self.session):
            league = self.league(league_id)
            record = self.leagues.require(TradeNegotiationRecord, trade_id)
            if _market and record.status in ('proposed', 'accepted') and self._reject_stale_market_offer(league, record, require_acceptance=record.status == 'accepted'):
                return record
            if record.status in ("accepted", "completed", "countered", "rejected"):
                if record.league_id != league.id:
                    raise DomainError("Trade not found in this league", 404)
                return record
            agents = self.validate_current(league, record)
            results = [agent.consider_trade(self.proposal(record)) for agent in agents]
            if all(result.status == "accepted" for result in results):
                record.status = "accepted"
                record.public_reasoning = "Both general managers accepted the exchange based on their independent roster evaluations."
            else:
                depth, parent = 0, record
                while parent.parent_id:
                    depth += 1
                    parent = self.leagues.require(TradeNegotiationRecord, parent.parent_id)
                counter = next((result.counterproposal for result in reversed(results) if result.counterproposal), None)
                if counter and depth < 4:
                    child = self.create_record(league, TradeCreate(offering_franchise_id=counter.offering_franchise_id, receiving_franchise_id=counter.receiving_franchise_id, offered_player_ids=list(counter.offered_player_ids), requested_player_ids=list(counter.requested_player_ids), request_key=uuid4(), parent_id=record.id))
                    child.public_reasoning = "A GM proposed this counteroffer to improve roster fit."
                    return child
                record.status = "rejected"
                record.public_reasoning = "The exchange did not meet both franchises' roster strategies. No players moved."
            record_activity(self.session, "trade_evaluated", f"Trade proposal #{record.id} was {record.status} after independent GM review.", league=league)
        return record

    def execute(self, league_id: int, trade_id: int, _market: bool = False) -> TradeNegotiationRecord:
        with write_transaction(self.session):
            league = self.league(league_id)
            record = self.leagues.require(TradeNegotiationRecord, trade_id)
            if record.league_id != league.id:
                raise DomainError("Trade not found in this league", 404)
            if record.status == "completed":
                return record
            if record.status != "accepted":
                raise DomainError("Both GMs must accept the trade before execution")
            if _market and self._reject_stale_market_offer(league, record, require_acceptance=True):
                return record
            agents = self.validate_current(league, record)
            if any(agent.consider_trade(self.proposal(record)).status != "accepted" for agent in agents):
                raise DomainError("Current roster evaluations no longer support this trade")
            projected = [tuple(sorted((set(agents[0].roster_ids) - set(record.offered_player_ids)) | set(record.requested_player_ids))), tuple(sorted((set(agents[1].roster_ids) - set(record.requested_player_ids)) | set(record.offered_player_ids)))]
            projected_agents = [gm_agent(self.session, agent.franchise_id, player_ids) for agent, player_ids in zip(agents, projected)]
            decisions = [agent.choose_roster(agent.evaluate_team(agent.franchise_id)) for agent in projected_agents]
            if any(not decision.assignments or len(decision.assignments) > 9 for decision in decisions):
                raise DomainError("Both projected franchises need valid complete lineups within capacity")
            originals = list(self.session.scalars(select(RosterMembership).where(RosterMembership.franchise_id.in_([agent.franchise_id for agent in agents]), RosterMembership.end_date.is_(None))))
            for member in originals:
                member.end_date = league.current_date
                member.roster_status = "inactive"
            self.session.flush()
            for agent, decision in zip(agents, decisions):
                for player_id, position in decision.assignments:
                    player = self.leagues.require(Player, player_id)
                    rating_season = league.current_season + 1 if any(a.season == league.current_season + 1 for a in player.attributes) else league.current_season
                    self.leagues.validate_roster_position(player, position, rating_season)
                    self.session.add(RosterMembership(player_id=player_id, franchise_id=agent.franchise_id, season=rating_season, start_date=league.current_date, assigned_position=position))
                record_activity(self.session, "trade_completed", f"Trade #{record.id} completed: {len(record.offered_player_ids)} players exchanged for {len(record.requested_player_ids)}. Prior affiliations were preserved.", league=league, franchise_id=agent.franchise_id)
            record.status = "completed"
            record.completed_at = utcnow()
            record.public_reasoning = "The agreed exchange completed atomically and both franchises have eligible lineups."
        return record

    def autonomous_proposals(self, league_id: int, limit: int = 4, *, persist_market: bool = False) -> list[TradeNegotiationRecord]:
        if not 1 <= limit <= 8:
            raise DomainError("The autonomous market allows between one and eight exchanges")
        with write_transaction(self.session):
            league = self.league(league_id)
            operation = None
            if persist_market:
                operation = self.session.scalar(select(LeagueOperation).where(LeagueOperation.league_id == league.id, LeagueOperation.season == league.current_season, LeagueOperation.action == "offseason"))
                if not operation:
                    raise DomainError("Open the offseason before running its autonomous trade market")
                if "market_trade_ids" in operation.result:
                    return [self.leagues.require(TradeNegotiationRecord, trade_id) for trade_id in operation.result["market_trade_ids"]]
            teams = list(self.session.scalars(select(Franchise).where(Franchise.league_id == league.id, Franchise.active.is_(True)).order_by(Franchise.id)))
            agents = [gm_agent(self.session, team.id) for team in teams]
            existing = {(tuple(record.offered_player_ids), tuple(record.requested_player_ids)) for record in self.session.scalars(select(TradeNegotiationRecord).where(TradeNegotiationRecord.league_id == league.id, TradeNegotiationRecord.season == league.current_season))}
            proposed = []
            participating = set()
            for index, offering in enumerate(agents):
                if offering.franchise_id in participating:
                    continue
                for receiving in agents[index + 1:]:
                    if receiving.franchise_id in participating:
                        continue
                    accepted = None
                    for outgoing in sorted(offering.roster_ids, key=lambda player_id: offering.value_player(player_id).internal_value):
                        for incoming in sorted(receiving.roster_ids, key=lambda player_id: receiving.value_player(player_id).internal_value):
                            if ((outgoing,), (incoming,)) in existing or ((incoming,), (outgoing,)) in existing:
                                continue
                            candidate = TradeProposal(offering.franchise_id, receiving.franchise_id, (outgoing,), (incoming,))
                            # Avoid gratuitous equal-value churn, even for permissive GMs.
                            improves = all(agent.value_player(new).internal_value > agent.value_player(old).internal_value for agent, old, new in ((offering, outgoing, incoming), (receiving, incoming, outgoing)))
                            if improves and offering.consider_trade(candidate).status == receiving.consider_trade(candidate).status == "accepted":
                                accepted = candidate
                                break
                        if accepted:
                            break
                    if accepted:
                        record = self.create_record(league, TradeCreate(offering_franchise_id=accepted.offering_franchise_id, receiving_franchise_id=accepted.receiving_franchise_id, offered_player_ids=list(accepted.offered_player_ids), requested_player_ids=list(accepted.requested_player_ids), request_key=uuid4()))
                        record.public_reasoning = "An autonomous GM proposed this exchange to improve both franchises' roster fit."
                        proposed.append(record)
                        participating.update((offering.franchise_id, receiving.franchise_id))
                        if len(proposed) >= limit:
                            break
                        break
                if len(proposed) >= limit:
                    break
            if not proposed:
                record_activity(self.session, "gm_review_complete", "Independent GMs reviewed available exchanges and found no new mutually acceptable proposals.", league=league)
            if operation:
                operation.result = operation.result | {"market_trade_ids": [record.id for record in proposed]}
            return proposed

    def _market_leaf(self, league_id: int, trade_id: int) -> TradeNegotiationRecord:
        """Resume the existing bounded counteroffer lineage without replaying it."""
        with write_transaction(self.session):
            league = self.league(league_id)
            current = self.leagues.require(TradeNegotiationRecord, trade_id)
            seen = set()
            while True:
                if current.id in seen or len(seen) > 4 or current.league_id != league.id or current.season != league.current_season:
                    raise DomainError('The autonomous negotiation lineage needs review before resuming')
                seen.add(current.id)
                if current.status != 'countered':
                    return current
                children = list(self.session.scalars(select(TradeNegotiationRecord).where(TradeNegotiationRecord.parent_id == current.id)))
                if len(children) != 1:
                    raise DomainError('A countered market offer must have exactly one recorded successor')
                current = children[0]

    def run_autonomous_market(self, league_id: int, limit: int = 4) -> dict:
        """Persist a bounded plan, then resume each independently atomic exchange.

        The plan commits before execution. A restart reuses the same negotiations;
        completed trades are idempotent and disjoint teams prevent circular loops.
        """
        records = self.autonomous_proposals(league_id, limit, persist_market=True)
        completed = 0
        for record in records:
            current = self._market_leaf(league_id, record.id)
            for _ in range(5):
                if current.status == 'proposed':
                    current = self.negotiate(league_id, current.id, True)
                else:
                    break
            if current.status == "accepted":
                current = self.execute(league_id, current.id, True)
            completed += int(current.status == 'completed')
        with write_transaction(self.session):
            league = self.league(league_id)
            operation = self.session.scalar(select(LeagueOperation).where(LeagueOperation.league_id == league.id, LeagueOperation.season == league.current_season, LeagueOperation.action == "offseason"))
            summary = {"proposals": len(records), "completed": completed}
            operation.result = operation.result | {"market_complete": True, "market_summary": summary}
        return summary
