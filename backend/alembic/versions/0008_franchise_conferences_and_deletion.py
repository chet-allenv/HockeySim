"""Allow delayed conference assignment and safe removal of unused franchises."""
from alembic import op
import sqlalchemy as sa

revision = "0008_franchise_conferences_and_deletion"
down_revision = "0007_player_season_traits"
branch_labels = None
depends_on = None


def _create_activity_triggers():
    op.execute("""
        CREATE TRIGGER activity_no_update BEFORE UPDATE ON commissioner_activity
        WHEN NOT (
            OLD.franchise_id IS NOT NULL AND NEW.franchise_id IS NULL
            AND OLD.id IS NEW.id AND OLD.league_id IS NEW.league_id
            AND OLD.player_id IS NEW.player_id AND OLD.gm_id IS NEW.gm_id
            AND OLD.season IS NEW.season AND OLD.event_type IS NEW.event_type
            AND OLD.summary IS NEW.summary AND OLD.created_at IS NEW.created_at
        )
        BEGIN SELECT RAISE(ABORT, 'Commissioner activity is append-only'); END
    """)
    op.execute("CREATE TRIGGER activity_no_delete BEFORE DELETE ON commissioner_activity BEGIN SELECT RAISE(ABORT, 'Commissioner activity is append-only'); END")


def upgrade():
    op.execute("DROP TRIGGER activity_no_update")
    op.execute("DROP TRIGGER activity_no_delete")
    op.create_table(
        "commissioner_activity_new",
        sa.Column("id", sa.Integer, primary_key=True, nullable=False),
        sa.Column("league_id", sa.Integer, sa.ForeignKey("leagues.id"), nullable=True),
        sa.Column("franchise_id", sa.Integer, sa.ForeignKey("franchises.id", ondelete="SET NULL"), nullable=True),
        sa.Column("player_id", sa.Integer, sa.ForeignKey("players.id"), nullable=True),
        sa.Column("gm_id", sa.Integer, sa.ForeignKey("general_managers.id"), nullable=True),
        sa.Column("season", sa.Integer, nullable=True),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("summary", sa.String(600), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("season IS NULL OR season >= 1"),
    )
    op.execute("""
        INSERT INTO commissioner_activity_new
        (id, league_id, franchise_id, player_id, gm_id, season, event_type, summary, created_at)
        SELECT id, league_id, franchise_id, player_id, gm_id, season, event_type, summary, created_at
        FROM commissioner_activity
    """)
    op.drop_table("commissioner_activity")
    op.rename_table("commissioner_activity_new", "commissioner_activity")
    for field in ("league_id", "franchise_id"):
        op.create_index(f"ix_commissioner_activity_{field}", "commissioner_activity", [field])
    _create_activity_triggers()


def downgrade():
    op.execute("DROP TRIGGER activity_no_update")
    op.execute("DROP TRIGGER activity_no_delete")
    op.create_table(
        "commissioner_activity_old",
        sa.Column("id", sa.Integer, primary_key=True, nullable=False),
        sa.Column("league_id", sa.Integer, sa.ForeignKey("leagues.id"), nullable=True),
        sa.Column("franchise_id", sa.Integer, sa.ForeignKey("franchises.id"), nullable=True),
        sa.Column("player_id", sa.Integer, sa.ForeignKey("players.id"), nullable=True),
        sa.Column("gm_id", sa.Integer, sa.ForeignKey("general_managers.id"), nullable=True),
        sa.Column("season", sa.Integer, nullable=True),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("summary", sa.String(600), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("season IS NULL OR season >= 1"),
    )
    op.execute("""
        INSERT INTO commissioner_activity_old
        (id, league_id, franchise_id, player_id, gm_id, season, event_type, summary, created_at)
        SELECT id, league_id, franchise_id, player_id, gm_id, season, event_type, summary, created_at
        FROM commissioner_activity
    """)
    op.drop_table("commissioner_activity")
    op.rename_table("commissioner_activity_old", "commissioner_activity")
    for field in ("league_id", "franchise_id"):
        op.create_index(f"ix_commissioner_activity_{field}", "commissioner_activity", [field])
    _create_activity_triggers()
