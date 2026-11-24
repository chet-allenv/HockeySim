import ast
import json
from pathlib import Path
import sqlite3
import unittest

from app.simulation.game import player_statistics, simulate_game
from app.simulation.policy import RulesProposal
from test_engine import team


class StatisticalProjectionMigrationTests(unittest.TestCase):
    def test_backfill_sql_reconciles_with_real_event_statistics(self):
        path = Path(__file__).resolve().parents[1] / "alembic/versions/0006_player_game_statistics.py"
        tree = ast.parse(path.read_text(encoding="utf8"))
        values = {node.targets[0].id: ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id in ("DDL", "BACKFILL_SQL")}
        with sqlite3.connect(":memory:") as connection:
            connection.execute("CREATE TABLE season_games(id INTEGER PRIMARY KEY, payload JSON, played_at DATETIME)")
            for statement in values["DDL"]:
                connection.execute(statement)
            games = [simulate_game(team(1), team(2), seed, RulesProposal()) for seed in range(12)]
            for index, game in enumerate(games, 1):
                connection.execute("INSERT INTO season_games VALUES (?, ?, ?)", (index, json.dumps(game.payload()), "2026-11-23"))
            connection.execute(values["BACKFILL_SQL"])
            for index, game in enumerate(games, 1):
                actual = {player_id: json.loads(data) for player_id, data in connection.execute("SELECT player_id, data FROM player_game_statistics WHERE game_id=?", (index,))}
                self.assertEqual(actual, player_statistics(game))


if __name__ == "__main__":
    unittest.main()
