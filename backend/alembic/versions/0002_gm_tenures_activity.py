"""GM tenure intervals and append-only public commissioner activity."""
from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa

revision = "0002_gm_tenures_activity"
down_revision = "0001_foundation"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "gm_tenures",
        sa.Column("id", sa.Integer, primary_key=True, nullable=False),
        sa.Column("gm_id", sa.Integer, sa.ForeignKey("general_managers.id"), nullable=False),
        sa.Column("franchise_id", sa.Integer, sa.ForeignKey("franchises.id"), nullable=False),
        sa.Column("started_season", sa.Integer, nullable=False),
        sa.Column("ended_season", sa.Integer),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("end_reason", sa.String(20)),
        sa.Column("record_source", sa.String(24), nullable=False),
        sa.CheckConstraint("started_season >= 1"),
        sa.CheckConstraint("ended_season IS NULL OR ended_season >= started_season"),
        sa.CheckConstraint("ended_at IS NULL OR ended_at >= started_at"),
        sa.CheckConstraint("record_source IN ('commissioner','migration_snapshot')"),
        sa.CheckConstraint("(ended_at IS NULL AND ended_season IS NULL AND end_reason IS NULL) OR (ended_at IS NOT NULL AND ended_season IS NOT NULL AND end_reason IS NOT NULL AND end_reason IN ('dismissed','replaced'))"),
    )
    for field in ("gm_id", "franchise_id"):
        op.create_index(f"ix_gm_tenures_{field}", "gm_tenures", [field])
    op.create_index("uq_open_tenure_gm", "gm_tenures", ["gm_id"], unique=True, sqlite_where=sa.text("ended_at IS NULL"))
    op.create_index("uq_open_tenure_franchise", "gm_tenures", ["franchise_id"], unique=True, sqlite_where=sa.text("ended_at IS NULL"))
    op.create_table(
        "commissioner_activity",
        sa.Column("id", sa.Integer, primary_key=True, nullable=False),
        sa.Column("league_id", sa.Integer, sa.ForeignKey("leagues.id")),
        sa.Column("franchise_id", sa.Integer, sa.ForeignKey("franchises.id")),
        sa.Column("player_id", sa.Integer, sa.ForeignKey("players.id")),
        sa.Column("gm_id", sa.Integer, sa.ForeignKey("general_managers.id")),
        sa.Column("season", sa.Integer),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("summary", sa.String(600), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("season IS NULL OR season >= 1"),
    )
    for field in ("league_id", "franchise_id"):
        op.create_index(f"ix_commissioner_activity_{field}", "commissioner_activity", [field])
    # Prior versions know only the current appointment, not its historical start.
    # Snapshot this observation without fabricating past tenures or activity.
    connection = op.get_bind()
    tenures = sa.table("gm_tenures", sa.column("gm_id", sa.Integer), sa.column("franchise_id", sa.Integer), sa.column("started_season", sa.Integer), sa.column("started_at", sa.DateTime(timezone=True)), sa.column("record_source", sa.String))
    gms = sa.table("general_managers", sa.column("id"), sa.column("current_franchise_id"), sa.column("job_status"))
    teams = sa.table("franchises", sa.column("id"), sa.column("league_id"))
    leagues = sa.table("leagues", sa.column("id"), sa.column("current_season"))
    observed = sa.select(gms.c.id, gms.c.current_franchise_id, leagues.c.current_season, sa.literal(datetime.now(timezone.utc), type_=sa.DateTime(timezone=True)), sa.literal("migration_snapshot")).select_from(gms.join(teams, gms.c.current_franchise_id == teams.c.id).join(leagues, teams.c.league_id == leagues.c.id)).where(gms.c.job_status == "active")
    connection.execute(tenures.insert().from_select(["gm_id", "franchise_id", "started_season", "started_at", "record_source"], observed))
    op.execute("CREATE TRIGGER activity_no_update BEFORE UPDATE ON commissioner_activity BEGIN SELECT RAISE(ABORT, 'Commissioner activity is append-only'); END")
    op.execute("CREATE TRIGGER activity_no_delete BEFORE DELETE ON commissioner_activity BEGIN SELECT RAISE(ABORT, 'Commissioner activity is append-only'); END")


def downgrade():
    op.execute("DROP TRIGGER activity_no_delete")
    op.execute("DROP TRIGGER activity_no_update")
    op.drop_table("commissioner_activity")
    op.drop_table("gm_tenures")
