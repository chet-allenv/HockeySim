from pathlib import Path
import shutil
from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest

from app.core.config import Settings
from app.main import create_app

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def tmp_path():
    """Workspace-isolated files with inherited Windows permissions.

    Python's private 0700 temp directories can exclude restricted Windows test
    tokens. Ordinary inherited permissions work in the authorized workspace.
    """
    scratch_root = (ROOT.parent / ".runtime" / "pytest").resolve()
    scratch_root.mkdir(parents=True, exist_ok=True)
    path = scratch_root / uuid4().hex
    path.mkdir()
    try:
        yield path
    finally:
        resolved = path.resolve()
        if resolved.is_relative_to(scratch_root):
            try:
                shutil.rmtree(resolved)
            except PermissionError:
                # A failed assertion may retain an open SQLite handle through
                # its traceback on Windows. Preserve that scratch copy for
                # diagnosis instead of masking the original failure.
                pass


def migration_config(url: str) -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["database_url"] = url
    return config


@pytest.fixture
def client(tmp_path):
    url = f"sqlite:///{(tmp_path / 'test.sqlite3').as_posix()}"
    command.upgrade(migration_config(url), "head")
    app = create_app(Settings(data_dir=tmp_path, openai_api_key=None, ai_model="", _env_file=None), database_url=url)
    with TestClient(app) as test_client:
        yield test_client
    app.state.engine.dispose()


@pytest.fixture
def league(client):
    response = client.post("/api/v1/leagues", json={"name": "Test League"})
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def franchise(client, league):
    response = client.post("/api/v1/franchises", json={"league_id": league["id"], "name": "Test Franchise", "abbreviation": "TST", "conference": "Test East", "character_universe": "Test Universe"})
    assert response.status_code == 201, response.text
    return response.json()


def player_payload(name="Test Player", position="C", **overrides):
    value = {
        "name": name, "character_universe": "Test Universe", "primary_position": position,
        "overall_rating": 76, "potential_rating": 84,
        "attributes": {"season": 1, **{key: 75 for key in ("skating", "shooting", "passing", "defense", "physicality", "hockey_iq", "stamina", "discipline")}},
    }
    if position == "G":
        value["goalie_attributes"] = {"season": 1, **{key: 76 for key in ("reflexes", "positioning", "glove", "blocking", "rebound_control", "movement", "hockey_iq", "stamina")}}
    return value | overrides


def gm_payload(**overrides):
    return {
        "character_name": "Test Executive", "character_universe": "Test Universe",
        "attributes": {key: 75 for key in ("trading", "drafting", "player_development", "negotiation", "analytics", "leadership", "risk_management")},
    } | overrides
