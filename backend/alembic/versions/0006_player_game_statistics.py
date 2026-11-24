"""Indexed per-game statistical projections rebuilt from recorded JSON events."""
from alembic import op

revision = "0006_player_game_statistics"
down_revision = "0005_historical_awards"
branch_labels = None
depends_on = None

DDL = (
    """CREATE TABLE player_game_statistics (
        id INTEGER NOT NULL PRIMARY KEY, game_id INTEGER NOT NULL REFERENCES season_games(id),
        player_id INTEGER NOT NULL REFERENCES players(id), franchise_id INTEGER NOT NULL REFERENCES franchises(id),
        is_goalie BOOLEAN NOT NULL, data JSON NOT NULL, UNIQUE(game_id, player_id))""",
    "CREATE INDEX ix_player_game_statistics_game_id ON player_game_statistics(game_id)",
    "CREATE INDEX ix_player_game_statistics_player_id ON player_game_statistics(player_id)",
    "CREATE INDEX ix_player_game_statistics_franchise_id ON player_game_statistics(franchise_id)",
)

BACKFILL_SQL = """
WITH participants AS (
    SELECT g.id AS game_id, g.payload,
           json_extract(p.value, '$[0]') AS player_id,
           json_extract(p.value, '$[1]') AS franchise_id,
           json_extract(p.value, '$[2]') AS is_goalie
    FROM season_games g, json_each(g.payload, '$.participants') p
    WHERE g.played_at IS NOT NULL
), events AS (
    SELECT g.id AS game_id, e.value AS event,
           json_extract(e.value, '$.kind') AS kind,
           json_extract(e.value, '$.player_id') AS player_id,
           json_extract(e.value, '$.goalie_id') AS goalie_id,
           json_extract(e.value, '$.franchise_id') AS franchise_id
    FROM season_games g, json_each(g.payload, '$.events') e
    WHERE g.played_at IS NOT NULL
), scores AS (
    SELECT game_id, franchise_id, count(*) AS goals
    FROM events WHERE kind IN ('goal','shootout_decision') GROUP BY game_id, franchise_id
)
INSERT INTO player_game_statistics(game_id, player_id, franchise_id, is_goalie, data)
SELECT p.game_id, p.player_id, p.franchise_id, p.is_goalie,
json_object(
    'games', 1,
    'goals', (SELECT count(*) FROM events e WHERE e.game_id=p.game_id AND e.kind='goal' AND e.player_id=p.player_id),
    'assists', (SELECT count(*) FROM events e, json_each(e.event, '$.assists') a WHERE e.game_id=p.game_id AND e.kind='goal' AND a.value=p.player_id),
    'points', (SELECT count(*) FROM events e WHERE e.game_id=p.game_id AND e.kind='goal' AND e.player_id=p.player_id) + (SELECT count(*) FROM events e, json_each(e.event, '$.assists') a WHERE e.game_id=p.game_id AND e.kind='goal' AND a.value=p.player_id),
    'shots', (SELECT count(*) FROM events e WHERE e.game_id=p.game_id AND e.kind IN ('goal','save') AND e.player_id=p.player_id),
    'penalty_minutes', (SELECT coalesce(sum(json_extract(e.event, '$.duration')),0) FROM events e WHERE e.game_id=p.game_id AND e.kind='penalty' AND e.player_id=p.player_id),
    'saves', (SELECT count(*) FROM events e WHERE e.game_id=p.game_id AND e.kind='save' AND e.goalie_id=p.player_id),
    'goals_allowed', (SELECT count(*) FROM events e WHERE e.game_id=p.game_id AND e.kind='goal' AND e.goalie_id=p.player_id),
    'shots_against', (SELECT count(*) FROM events e WHERE e.game_id=p.game_id AND e.kind IN ('goal','save') AND e.goalie_id=p.player_id),
    'wins', CASE WHEN p.is_goalie=1 AND coalesce((SELECT s.goals FROM scores s WHERE s.game_id=p.game_id AND s.franchise_id=p.franchise_id),0) > coalesce((SELECT s.goals FROM scores s WHERE s.game_id=p.game_id AND s.franchise_id!=p.franchise_id),0) THEN 1 ELSE 0 END,
    'power_play_goals', (SELECT count(*) FROM events e WHERE e.game_id=p.game_id AND e.kind='goal' AND e.player_id=p.player_id AND json_extract(e.event, '$.strength')='power_play'),
    'short_handed_goals', (SELECT count(*) FROM events e WHERE e.game_id=p.game_id AND e.kind='goal' AND e.player_id=p.player_id AND json_extract(e.event, '$.strength')='short_handed')
)
FROM participants p
"""


def upgrade():
    for statement in DDL:
        op.execute(statement)
    op.execute(BACKFILL_SQL)


def downgrade():
    op.drop_table("player_game_statistics")
