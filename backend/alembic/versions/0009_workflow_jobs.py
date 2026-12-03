"""Persist resumable local workflows without altering historical domain rows."""
from alembic import op
import sqlalchemy as sa

revision = "0009_workflow_jobs"
down_revision = "0008_franchise_conferences_and_deletion"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "workflow_jobs",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("league_id", sa.Integer, sa.ForeignKey("leagues.id"), nullable=False),
        sa.Column("season", sa.Integer, nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("request_key", sa.String(36), nullable=False, unique=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("stage_index", sa.Integer, nullable=False),
        sa.Column("payload", sa.JSON, nullable=False),
        sa.Column("result", sa.JSON, nullable=False),
        sa.Column("error", sa.String(600)),
        sa.Column("cancel_requested", sa.Boolean, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("league_id", "season", "kind"),
        sa.CheckConstraint("status IN ('queued','running','blocked','cancelled','complete')"),
        sa.CheckConstraint("stage_index >= 0"),
    )
    op.create_index("ix_workflow_jobs_league_id", "workflow_jobs", ["league_id"])


def downgrade():
    op.drop_table("workflow_jobs")
