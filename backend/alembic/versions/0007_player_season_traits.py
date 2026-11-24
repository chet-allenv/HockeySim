"""Public morale, consistency and injury-proneness with seasonal snapshots."""
from alembic import op
import sqlalchemy as sa

revision = "0007_player_season_traits"
down_revision = "0006_player_game_statistics"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("players", "player_attributes"):
        for field in ("morale", "consistency", "injury_proneness"):
            op.add_column(table, sa.Column(field, sa.Integer, sa.CheckConstraint(f"{field} BETWEEN 1 AND 99"), nullable=False, server_default="50"))


def downgrade():
    for table in ("player_attributes", "players"):
        for field in ("injury_proneness", "consistency", "morale"):
            op.drop_column(table, field)
