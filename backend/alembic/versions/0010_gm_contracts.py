"""Store the season through which each GM is contracted."""
from alembic import op
import sqlalchemy as sa

revision = "0010_gm_contracts"
down_revision = "0009_workflow_jobs"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("gm_tenures", sa.Column("contracted_through_season", sa.Integer(), nullable=True))


def downgrade():
    op.drop_column("gm_tenures", "contracted_through_season")
