"""Commissioner-reviewed historical awards with stable winner identities."""
from alembic import op

revision = "0005_historical_awards"
down_revision = "0004_draft_trade_ai"
branch_labels = None
depends_on = None

DDL = (
    """CREATE TABLE season_awards (
        id INTEGER NOT NULL PRIMARY KEY, league_id INTEGER NOT NULL REFERENCES leagues(id), season INTEGER NOT NULL CHECK(season >= 1),
        competition VARCHAR(16) NOT NULL CHECK(competition IN ('regular','playoffs')), name VARCHAR(120) NOT NULL,
        player_id INTEGER REFERENCES players(id), franchise_id INTEGER REFERENCES franchises(id),
        description TEXT NOT NULL, created_at DATETIME NOT NULL,
        CHECK((player_id IS NOT NULL AND franchise_id IS NULL) OR (player_id IS NULL AND franchise_id IS NOT NULL)),
        UNIQUE(league_id, season, competition, name))""",
    "CREATE INDEX ix_season_awards_league_id ON season_awards(league_id)",
)


def upgrade():
    for statement in DDL:
        op.execute(statement)


def downgrade():
    op.drop_table("season_awards")
