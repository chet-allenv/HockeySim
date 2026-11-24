"""Approved draft prospects, selections, trade negotiations and bounded AI usage."""
from alembic import op

revision = "0004_draft_trade_ai"
down_revision = "0003_season_engine"
branch_labels = None
depends_on = None

DDL = (
    """CREATE TABLE draft_prospects (
        id INTEGER NOT NULL PRIMARY KEY, league_id INTEGER NOT NULL REFERENCES leagues(id), season INTEGER NOT NULL CHECK(season >= 1),
        eligible_franchise_id INTEGER NOT NULL REFERENCES franchises(id), identity_key VARCHAR(300) NOT NULL,
        profile JSON NOT NULL, status VARCHAR(16) NOT NULL CHECK(status IN ('proposed','approved','selected')),
        approval_notes VARCHAR(1000), created_at DATETIME NOT NULL, UNIQUE(league_id, season, identity_key))""",
    "CREATE INDEX ix_draft_prospects_league_id ON draft_prospects(league_id)",
    """CREATE TABLE draft_selections (
        id INTEGER NOT NULL PRIMARY KEY, league_id INTEGER NOT NULL REFERENCES leagues(id), season INTEGER NOT NULL,
        selection_number INTEGER NOT NULL, franchise_id INTEGER NOT NULL REFERENCES franchises(id),
        prospect_id INTEGER NOT NULL UNIQUE REFERENCES draft_prospects(id), player_id INTEGER NOT NULL UNIQUE REFERENCES players(id),
        ratings_at_selection JSON NOT NULL, created_at DATETIME NOT NULL,
        UNIQUE(league_id, season, franchise_id), UNIQUE(league_id, season, selection_number))""",
    "CREATE INDEX ix_draft_selections_league_id ON draft_selections(league_id)",
    """CREATE TABLE trade_negotiations (
        id INTEGER NOT NULL PRIMARY KEY, league_id INTEGER NOT NULL REFERENCES leagues(id), season INTEGER NOT NULL,
        offering_franchise_id INTEGER NOT NULL REFERENCES franchises(id), receiving_franchise_id INTEGER NOT NULL REFERENCES franchises(id),
        offered_player_ids JSON NOT NULL, requested_player_ids JSON NOT NULL, expected_memberships JSON NOT NULL,
        parent_id INTEGER REFERENCES trade_negotiations(id), status VARCHAR(16) NOT NULL CHECK(status IN ('proposed','accepted','rejected','completed','countered')),
        public_reasoning VARCHAR(1000) NOT NULL, request_key VARCHAR(36) NOT NULL,
        created_at DATETIME NOT NULL, completed_at DATETIME, CHECK(offering_franchise_id != receiving_franchise_id), UNIQUE(request_key))""",
    "CREATE INDEX ix_trade_negotiations_league_id ON trade_negotiations(league_id)",
    """CREATE TABLE ai_usage (
        id INTEGER NOT NULL PRIMARY KEY, league_id INTEGER NOT NULL REFERENCES leagues(id), season INTEGER NOT NULL, purpose VARCHAR(40) NOT NULL,
        model VARCHAR(80) NOT NULL, input_tokens INTEGER NOT NULL, output_tokens INTEGER NOT NULL,
        status VARCHAR(16) NOT NULL, request_key VARCHAR(36) NOT NULL,
        reserved_tokens INTEGER NOT NULL CHECK(reserved_tokens >= 0), result JSON, created_at DATETIME NOT NULL, UNIQUE(request_key))""",
    "CREATE INDEX ix_ai_usage_league_id ON ai_usage(league_id)",
    "CREATE INDEX ix_ai_usage_day ON ai_usage(league_id, created_at)",
    """CREATE TABLE league_stories (
        id INTEGER NOT NULL PRIMARY KEY, league_id INTEGER NOT NULL REFERENCES leagues(id), season INTEGER NOT NULL,
        usage_id INTEGER NOT NULL UNIQUE REFERENCES ai_usage(id), title VARCHAR(200) NOT NULL,
        body TEXT NOT NULL, created_at DATETIME NOT NULL)""",
    "CREATE INDEX ix_league_stories_league_id ON league_stories(league_id)",
)


def upgrade():
    for statement in DDL:
        op.execute(statement)


def downgrade():
    for table in ("league_stories", "ai_usage", "trade_negotiations", "draft_selections", "draft_prospects"):
        op.drop_table(table)
