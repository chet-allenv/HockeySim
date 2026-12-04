"""Persist injury reserve moves and their temporary roster replacements."""
from alembic import op
import sqlalchemy as sa


revision = "0012_injury_reserve"
down_revision = "0011_season_calendar"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("roster_memberships", sa.Column("injured_reserve", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("roster_memberships", sa.Column("injury_replacement", sa.Boolean(), nullable=False, server_default=sa.false()))
    with op.batch_alter_table("player_injuries", table_args=(sa.CheckConstraint("remaining_games >= 0"),)) as batch:
        batch.add_column(sa.Column("replacement_player_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_player_injuries_replacement_player_id_players", "players", ["replacement_player_id"], ["id"])


def downgrade():
    with op.batch_alter_table("player_injuries", table_args=(sa.CheckConstraint("remaining_games >= 0"),)) as batch:
        batch.drop_constraint("fk_player_injuries_replacement_player_id_players", type_="foreignkey")
        batch.drop_column("replacement_player_id")
    op.drop_column("roster_memberships", "injury_replacement")
    op.drop_column("roster_memberships", "injured_reserve")
