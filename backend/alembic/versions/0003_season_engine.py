"""Reviewed rules, event-derived seasons, playoffs, injuries and development."""
from alembic import op

revision = "0003_season_engine"
down_revision = "0002_gm_tenures_activity"
branch_labels = None
depends_on = None

DDL = (
    """CREATE TABLE league_rules_versions (
        id INTEGER NOT NULL PRIMARY KEY, league_id INTEGER NOT NULL REFERENCES leagues(id),
        version INTEGER NOT NULL CHECK(version >= 1), proposal JSON NOT NULL,
        fingerprint VARCHAR(64) NOT NULL, status VARCHAR(16) NOT NULL CHECK(status IN ('proposed','approved')), calibration_report JSON,
        created_at DATETIME NOT NULL, approved_at DATETIME,
        UNIQUE(league_id, version))""",
    "CREATE INDEX ix_league_rules_versions_league_id ON league_rules_versions(league_id)",
    """CREATE TABLE league_seasons (
        id INTEGER NOT NULL PRIMARY KEY, league_id INTEGER NOT NULL REFERENCES leagues(id),
        season INTEGER NOT NULL CHECK(season >= 1), rules_id INTEGER NOT NULL REFERENCES league_rules_versions(id),
        random_seed INTEGER NOT NULL, engine_version VARCHAR(40) NOT NULL,
        status VARCHAR(24) NOT NULL CHECK(status IN ('regular_running','regular_complete','playoffs_running','playoffs_complete','offseason_running','offseason_complete')),
        champion_franchise_id INTEGER REFERENCES franchises(id), created_at DATETIME NOT NULL,
        UNIQUE(league_id, season))""",
    "CREATE INDEX ix_league_seasons_league_id ON league_seasons(league_id)",
    """CREATE TABLE playoff_series (
        id INTEGER NOT NULL PRIMARY KEY, season_id INTEGER NOT NULL REFERENCES league_seasons(id),
        round_number INTEGER NOT NULL CHECK(round_number BETWEEN 1 AND 3), series_number INTEGER NOT NULL,
        home_franchise_id INTEGER NOT NULL REFERENCES franchises(id), away_franchise_id INTEGER NOT NULL REFERENCES franchises(id),
        winner_franchise_id INTEGER REFERENCES franchises(id), CHECK(home_franchise_id != away_franchise_id),
        UNIQUE(season_id, round_number, series_number))""",
    "CREATE INDEX ix_playoff_series_season_id ON playoff_series(season_id)",
    """CREATE TABLE season_games (
        id INTEGER NOT NULL PRIMARY KEY, season_id INTEGER NOT NULL REFERENCES league_seasons(id),
        competition VARCHAR(16) NOT NULL CHECK(competition IN ('regular','playoffs')),
        game_number INTEGER NOT NULL, schedule_round INTEGER NOT NULL, series_id INTEGER REFERENCES playoff_series(id),
        home_franchise_id INTEGER NOT NULL REFERENCES franchises(id), away_franchise_id INTEGER NOT NULL REFERENCES franchises(id),
        random_seed INTEGER NOT NULL, payload JSON, played_at DATETIME,
        CHECK(home_franchise_id != away_franchise_id),
        CHECK((payload IS NULL AND played_at IS NULL) OR (payload IS NOT NULL AND played_at IS NOT NULL)),
        UNIQUE(season_id, competition, game_number))""",
    "CREATE INDEX ix_season_games_season_id ON season_games(season_id)",
    "CREATE INDEX ix_season_games_series_id ON season_games(series_id)",
    "CREATE INDEX ix_season_games_home_franchise_id ON season_games(home_franchise_id)",
    "CREATE INDEX ix_season_games_away_franchise_id ON season_games(away_franchise_id)",
    """CREATE TABLE league_operations (
        id INTEGER NOT NULL PRIMARY KEY, league_id INTEGER NOT NULL REFERENCES leagues(id),
        season INTEGER NOT NULL, action VARCHAR(16) NOT NULL CHECK(action IN ('regular','playoffs','offseason','advance')),
        request_key VARCHAR(36) NOT NULL, status VARCHAR(16) NOT NULL CHECK(status IN ('running','blocked','complete')),
        result JSON NOT NULL, created_at DATETIME NOT NULL, UNIQUE(league_id, season, action), UNIQUE(request_key))""",
    "CREATE INDEX ix_league_operations_league_id ON league_operations(league_id)",
    """CREATE TABLE player_injuries (
        id INTEGER NOT NULL PRIMARY KEY, player_id INTEGER NOT NULL REFERENCES players(id),
        game_id INTEGER NOT NULL REFERENCES season_games(id), franchise_id INTEGER NOT NULL REFERENCES franchises(id),
        season_id INTEGER NOT NULL REFERENCES league_seasons(id), remaining_games INTEGER NOT NULL CHECK(remaining_games >= 0),
        description VARCHAR(120) NOT NULL, created_at DATETIME NOT NULL, UNIQUE(player_id, game_id))""",
    "CREATE INDEX ix_player_injuries_player_id ON player_injuries(player_id)",
    "CREATE INDEX ix_player_injuries_franchise_id ON player_injuries(franchise_id)",
    "CREATE INDEX ix_player_injuries_season_id ON player_injuries(season_id)",
    """CREATE TABLE development_reviews (
        id INTEGER NOT NULL PRIMARY KEY, season_id INTEGER NOT NULL REFERENCES league_seasons(id),
        player_id INTEGER NOT NULL REFERENCES players(id), proposal JSON NOT NULL,
        status VARCHAR(16) NOT NULL CHECK(status IN ('proposed','approved')), UNIQUE(season_id, player_id))""",
    "CREATE INDEX ix_development_reviews_season_id ON development_reviews(season_id)",
)


def upgrade():
    for statement in DDL:
        op.execute(statement)


def downgrade():
    for table in ("development_reviews", "player_injuries", "league_operations", "season_games", "playoff_series", "league_seasons", "league_rules_versions"):
        op.drop_table(table)
