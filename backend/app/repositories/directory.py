from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CommissionerActivity, Franchise, GeneralManager, GeneralManagerTenure, Player, RosterMembership
from app.schemas import FranchiseOut, PlayerOut


class DirectoryRepository:
    def __init__(self, session: Session):
        self.session = session

    def get(self, model, entity_id: int):
        return self.session.get(model, entity_id)

    def list(self, model, offset: int = 0, limit: int = 50, **filters):
        statement = select(model)
        for key, value in filters.items():
            if value is not None:
                statement = statement.where(getattr(model, key) == value)
        return self.session.scalars(statement.order_by(model.id).offset(offset).limit(limit)).all()

    def roster(self, franchise_id: int):
        franchise = self.session.get(Franchise, franchise_id)
        if franchise is None:
            return []
        # Older databases can contain an open membership for the same player
        # in multiple seasons. Treat the newest open assignment in the league
        # as authoritative so rosters and roster counts show each player once.
        memberships = self.session.scalars(
            select(RosterMembership)
            .join(Franchise, Franchise.id == RosterMembership.franchise_id)
            .where(
                Franchise.league_id == franchise.league_id,
                RosterMembership.end_date.is_(None),
                RosterMembership.roster_status == "active",
            )
            .order_by(RosterMembership.season.desc(), RosterMembership.id.desc())
        ).all()
        latest_by_player = {}
        for membership in memberships:
            latest_by_player.setdefault(membership.player_id, membership)
        return sorted(
            (membership for membership in latest_by_player.values() if membership.franchise_id == franchise_id),
            key=lambda membership: (membership.id),
        )

    def roster_history(self, *, franchise_id: int | None = None, player_id: int | None = None, offset: int = 0, limit: int = 50):
        statement = select(RosterMembership)
        if franchise_id is not None:
            statement = statement.where(RosterMembership.franchise_id == franchise_id)
        if player_id is not None:
            statement = statement.where(RosterMembership.player_id == player_id)
        return self.session.scalars(statement.order_by(RosterMembership.id).offset(offset).limit(limit)).all()

    def gm_tenures(self, *, franchise_id: int | None = None, gm_id: int | None = None, offset: int = 0, limit: int = 50):
        statement = select(GeneralManagerTenure)
        if franchise_id is not None:
            statement = statement.where(GeneralManagerTenure.franchise_id == franchise_id)
        if gm_id is not None:
            statement = statement.where(GeneralManagerTenure.gm_id == gm_id)
        return self.session.scalars(statement.order_by(GeneralManagerTenure.id.desc()).offset(offset).limit(limit)).all()

    def activity(self, *, league_id: int | None = None, franchise_id: int | None = None, offset: int = 0, limit: int = 50):
        statement = select(CommissionerActivity)
        if league_id is not None:
            statement = statement.where(CommissionerActivity.league_id == league_id)
        if franchise_id is not None:
            statement = statement.where(CommissionerActivity.franchise_id == franchise_id)
        return self.session.scalars(statement.order_by(CommissionerActivity.id.desc()).offset(offset).limit(limit)).all()

    def franchise_out(self, franchise: Franchise) -> FranchiseOut:
        gm = self.session.scalar(select(GeneralManager).where(GeneralManager.current_franchise_id == franchise.id, GeneralManager.job_status == "active"))
        values = {key: getattr(franchise, key) for key in Franchise.__table__.columns.keys()}
        return FranchiseOut(**values, roster_count=len(self.roster(franchise.id)), general_manager_id=gm.id if gm else None, general_manager_name=gm.character_name if gm else None)

    def player_out(self, player: Player) -> PlayerOut:
        team = self.session.scalar(select(Franchise).join(RosterMembership, RosterMembership.franchise_id == Franchise.id).where(RosterMembership.player_id == player.id, RosterMembership.end_date.is_(None)))
        values = {key: getattr(player, key) for key in Player.__table__.columns.keys() if key != "identity_key"}
        return PlayerOut(**values, attributes=player.attributes, goalie_attributes=player.goalie_attributes, current_franchise_id=team.id if team else None, current_franchise_name=team.name if team else None)

    def players(self, offset=0, limit=50, search=None, position=None, status=None, franchise_id=None):
        statement = select(Player)
        if search:
            term = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            statement = statement.where(Player.name.ilike(f"%{term}%", escape="\\"))
        if position:
            statement = statement.where(Player.primary_position == position)
        if status:
            statement = statement.where(Player.career_status == status)
        if franchise_id:
            statement = statement.join(RosterMembership).where(RosterMembership.franchise_id == franchise_id, RosterMembership.end_date.is_(None))
        return self.session.scalars(statement.order_by(Player.id).offset(offset).limit(limit)).all()
