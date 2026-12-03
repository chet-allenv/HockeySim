from uuid import uuid4

from sqlalchemy import func, select

from app.models import Player, PlayerAttributes, PlayerGameStatistics, SeasonGame
from app.simulation.policy import RulesProposal
from app.db.session import make_engine
from app.schemas.seasons import RunPhase
from app.services.checkpoints import CheckpointService
from app.services.seasons import SeasonService
from sqlalchemy.orm import sessionmaker
from conftest import gm_payload, player_payload


def ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def build_league(client):
    league = ok(client.post("/api/v1/leagues", json={"name": "Isolated Integration League"}), 201)
    teams = []
    for number in range(16):
        team = ok(client.post("/api/v1/franchises", json={"league_id": league["id"], "name": f"Synthetic Test Franchise {number}", "abbreviation": f"T{number:02}", "conference": "East" if number < 8 else "West", "character_universe": "Test Universe"}), 201)
        ok(client.post("/api/v1/general-managers", json=gm_payload(character_name=f"Synthetic GM {number}", current_franchise_id=team["id"])), 201)
        for index, slot in enumerate(("C", "LW", "RW", "LD", "RD", "G", "B1", "B2", "B3")):
            position = slot if index < 6 else ("C", "LW", "RD")[index - 6]
            ok(client.post("/api/v1/players", json=player_payload(f"Synthetic Player {number}-{index}", position, franchise_id=team["id"], assigned_position=slot)), 201)
        teams.append(team)
    policy = RulesProposal().payload() | {"injury_probability": 0}
    rules = ok(client.post(f"/api/v1/leagues/{league['id']}/rules", json={"proposal": policy}), 201)
    rules = ok(client.post(f"/api/v1/leagues/{league['id']}/rules/{rules['id']}/calibrate"))
    assert rules["calibration_report"]["valid"] is True
    ok(client.post(f"/api/v1/leagues/{league['id']}/rules/{rules['id']}/approve", json={"fingerprint": rules["fingerprint"], "franchises_reviewed": True, "characters_reviewed": True, "ratings_reviewed": True, "test_season_reviewed": True}))
    assert ok(client.get(f"/api/v1/leagues/{league['id']}/validation"))["ready"] is True
    return league, teams


def test_full_regular_playoff_offseason_draft_transition_and_restore(client):
    league, teams = build_league(client)
    prefix = f"/api/v1/leagues/{league['id']}"
    regular_request = {"expected_season": 1, "request_key": str(uuid4()), "seed": 91}
    regular = ok(client.post(f"{prefix}/run/regular", json=regular_request))
    assert regular["status"] == "complete", regular
    assert regular["result"]["games_completed"] == 640
    assert ok(client.post(f"{prefix}/run/regular", json=regular_request))["id"] == regular["id"]
    assert ok(client.get(f"{prefix}/seasons/1/validation"))["valid"] is True
    rows = ok(client.get(f"{prefix}/seasons/1/standings"))
    assert len(rows) == 16 and all(row["games"] == 80 for row in rows)
    games = ok(client.get(f"{prefix}/seasons/1/games?limit=1"))
    assert ok(client.post(f"/api/v1/games/{games[0]['id']}/replay"))["matches"] is True
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(SeasonGame)) == 640
        assert session.scalar(select(func.count()).select_from(PlayerGameStatistics)) > 7000
    playoffs = ok(client.post(f"{prefix}/run/playoffs", json={"expected_season": 1, "request_key": str(uuid4()), "seed": 91}))
    assert playoffs["status"] == "complete", playoffs
    bracket = ok(client.get(f"{prefix}/seasons/1/playoffs"))
    assert len(bracket) == 7
    assert all(max(series["home_wins"], series["away_wins"]) == 4 for series in bracket)
    assert all(min(series["home_wins"], series["away_wins"]) <= 3 for series in bracket)
    assert playoffs["result"]["champion_franchise_id"] in {team["id"] for team in teams}
    checkpoint_service = CheckpointService(client.app.state.session_factory, client.app.state.settings.data_dir)
    regular_checkpoint = next(row for row in ok(client.get(f"{prefix}/checkpoints")) if row["phase"] == "end_regular")
    restored_path, report = checkpoint_service.restore_copy(league["id"], regular_checkpoint["id"])
    assert report["valid"] is True
    restored_engine = make_engine("sqlite:///" + restored_path.as_posix())
    try:
        restored_factory = sessionmaker(restored_engine, expire_on_commit=False)
        recovered = SeasonService(restored_factory, restored_path.parent).run(league["id"], "playoffs", RunPhase(expected_season=1, request_key=uuid4(), seed=91))
        assert recovered.status == "complete"
        assert recovered.result == playoffs["result"]
    finally:
        restored_engine.dispose()
    opened = ok(client.post(f"{prefix}/offseason/open", json={"expected_season": 1, "request_key": str(uuid4()), "seed": 91}))
    assert opened["result"]["stage"] == "rules_review"
    reviews = ok(client.post(f"{prefix}/offseason/prepare-development"))
    assert len(reviews) == 144
    ok(client.post(f"{prefix}/offseason/development/approve-all", json={"reviews": [{"review_id": review["id"], "retire": False} for review in reviews]}))
    draft = ok(client.get(f"{prefix}/draft"))
    assert draft["order"] == [row["franchise_id"] for row in reversed(rows)]
    for number, franchise_id in enumerate(draft["order"], 1):
        roster = ok(client.get(f"/api/v1/franchises/{franchise_id}/roster"))
        bench = next(member for member in roster if member["assigned_position"] == "B1")
        ok(client.post(f"{prefix}/free-agents/release", json={"player_id": bench["player_id"], "expected_membership_id": bench["id"]}))
        profile = player_payload(f"Synthetic Draft Rookie {number}")
        prospect = ok(client.post(f"{prefix}/draft/prospects", json={"eligible_franchise_id": franchise_id, "profile": profile}), 201)
        ok(client.post(f"{prefix}/draft/prospects/{prospect['id']}/approve", json={"eligibility_confirmed": True, "ratings_confirmed": True, "notes": "Synthetic isolated integration fixture approved for this test."}))
        pick = ok(client.post(f"{prefix}/draft/select", json={"prospect_id": prospect["id"], "expected_selection_number": number, "assigned_position": "B1"}))
        assert pick["season"] == 2 and pick["selection_number"] == number
    assert len(ok(client.get(f"{prefix}/free-agents"))) == 16
    # Executive management may run before advancement, but experience is
    # credited only once from the actual played-game/tenure history at advance.
    from app.services.gm_careers import GMCareerService
    with client.app.state.session_factory() as session:
        GMCareerService(session).run(league["id"])
    assert all(gm["executive_experience"] == 0 for gm in ok(client.get("/api/v1/general-managers")))
    request = {"expected_season": 1, "request_key": str(uuid4()), "seed": 91}
    advanced = ok(client.post(f"{prefix}/offseason/advance", json=request))
    assert advanced["result"]["next_season"] == 2
    assert ok(client.post(f"{prefix}/offseason/advance", json=request))["id"] == advanced["id"]
    assert all(gm["executive_experience"] == 1 for gm in ok(client.get("/api/v1/general-managers")))
    assert ok(client.get(prefix))["current_season"] == 2
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Player)) == 160
        assert session.scalar(select(func.count()).select_from(PlayerAttributes).where(PlayerAttributes.season == 1)) == 144
        assert session.scalar(select(func.count()).select_from(PlayerAttributes).where(PlayerAttributes.season == 2)) == 160
    assert all(member["season"] == 2 for member in ok(client.get(f"/api/v1/franchises/{teams[0]['id']}/roster")))
    assert len(ok(client.get(f"{prefix}/seasons/1/standings"))) == 16
    # A historical retry returns the original operation without manufacturing
    # a checkpoint from the next season's state.
    assert ok(client.post(f"{prefix}/run/regular", json=regular_request))["id"] == regular["id"]
    checkpoints = ok(client.get(f"{prefix}/checkpoints"))
    assert {checkpoint["phase"] for checkpoint in checkpoints} >= {"founding", "end_regular", "end_playoffs", "end_offseason"}
    restored = ok(client.post(f"{prefix}/checkpoints/{checkpoints[0]['id']}/restore-copy"))
    assert restored["validation"]["valid"] is True and restored["live_database_changed"] is False
