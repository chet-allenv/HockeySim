"""Add an explicit scheduled date to regular season games."""
from alembic import op
import sqlalchemy as sa


revision = "0011_season_calendar"
down_revision = "0010_gm_contracts"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("season_games", sa.Column("scheduled_date", sa.Date(), nullable=True))
    op.create_index("ix_season_games_scheduled_date", "season_games", ["scheduled_date"])
    op.execute("""UPDATE season_games SET scheduled_date = (
        SELECT date(printf('%04d-10-01', 2025 + league_seasons.season),
                    printf('+%d days', (season_games.schedule_round - 1) * 4))
        FROM league_seasons WHERE league_seasons.id = season_games.season_id
    ) WHERE competition = 'regular'""")


def downgrade():
    op.drop_index("ix_season_games_scheduled_date", table_name="season_games")
    op.drop_column("season_games", "scheduled_date")
