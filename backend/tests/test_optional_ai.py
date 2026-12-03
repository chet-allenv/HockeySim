from io import BytesIO
from urllib.error import HTTPError
from uuid import uuid4
import json
import time

from pydantic import SecretStr

from app.models import League, LeagueOperation, LeagueRulesVersion, LeagueSeason, SeasonGame
from app.schemas.ai import AIContent, FranchiseDraftClass, FoundingFranchisePackage, FoundingPlayer, SuggestedAttribute, SuggestedCharacter, SuggestedFoundingGM, SuggestedFranchise, SuggestedGMAttributes
from app.services.optional_ai import ChatGPTPlanProvider, ProviderResult
from app.simulation.policy import GOALIE_ATTRIBUTES, SKATER_ATTRIBUTES
from app.simulation.game import ENGINE_VERSION
from app.simulation.policy import RulesProposal
from conftest import gm_payload, player_payload


class FakeProvider:
    def __init__(self, content=None):
        self.calls = 0
        self.contexts = []
        self.content = content

    def generate(self, instructions, context, settings):
        self.calls += 1
        self.contexts.append(context)
        content = self.content or AIContent(title="Synthetic strategy draft", body="This synthetic test draft uses public franchise context.", facts=[], source_game_ids=[], proposed_characters=[])
        scope = json.loads(context)
        if scope.get("generation_scope"):
            team_id = scope["franchise"]["id"]
            content = content.model_copy(update={"founding_rosters": [item for item in content.founding_rosters if item.franchise_id == team_id], "draft_classes": [item for item in content.draft_classes if item.franchise_id == team_id]})
        return ProviderResult(content, 30, 50)


def wait_for_job(client, league_id, job_id):
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        job = client.get(f"/api/v1/leagues/{league_id}/jobs/{job_id}").json()
        if job["status"] in ("complete", "blocked", "cancelled"):
            return job
        time.sleep(.02)
    raise AssertionError(f"Job {job_id} did not finish: {job}")


def test_chatgpt_runtime_http_error_keeps_provider_reason_for_commissioner():
    error = HTTPError("http://127.0.0.1:8765/generate", 503, "Service Unavailable", {}, BytesIO(b'{"error":"ChatGPT plan usage limit reached; try again later."}'))
    message = ChatGPTPlanProvider._read_runtime_error(error)
    assert message == "ChatGPT runtime returned HTTP 503: ChatGPT plan usage limit reached; try again later."


def test_unconfigured_ai_never_reserves_usage_or_calls_provider(client, league):
    provider = FakeProvider()
    client.app.state.ai_provider = provider
    response = client.post(f"/api/v1/leagues/{league['id']}/ai/requests", json={"purpose": "season_recap", "request_key": str(uuid4())})
    assert response.status_code == 503
    assert provider.calls == 0
    assert client.get(f"/api/v1/leagues/{league['id']}/ai/usage").json() == []


def test_structured_ai_is_idempotent_bounded_and_requires_story_review(client, league, franchise):
    provider = FakeProvider()
    client.app.state.ai_provider = provider
    client.app.state.settings.openai_api_key = SecretStr("test-key-not-real")
    client.app.state.settings.ai_model = "synthetic-test-model"
    client.app.state.settings.ai_daily_call_limit = 1
    payload = {"purpose": "strategy_explanation", "request_key": str(uuid4()), "franchise_id": franchise["id"]}
    prefix = f"/api/v1/leagues/{league['id']}"
    response = client.post(f"{prefix}/ai/requests", json=payload)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "draft"
    assert provider.calls == 1
    assert "test-key-not-real" not in response.text
    assert "test-key-not-real" not in provider.contexts[0]
    assert client.post(f"{prefix}/ai/requests", json=payload).status_code == 200
    assert provider.calls == 1
    assert client.post(f"{prefix}/ai/requests", json=payload | {"request_key": str(uuid4())}).status_code == 429
    assert client.get(f"{prefix}/stories").json() == []
    usage_id = response.json()["usage_id"]
    approval = client.post(f"{prefix}/ai/requests/{usage_id}/approve-story", json={"title": "Reviewed title", "body": "Commissioner-reviewed local text.", "facts_reviewed": True})
    assert approval.status_code == 200, approval.text
    assert len(client.get(f"{prefix}/stories").json()) == 1


def test_roster_identity_brief_is_sent_as_franchise_context(client, league, franchise):
    brief = "Characters from the original books only; prioritize Hogwarts students with a Quidditch connection."
    updated = client.patch(f"/api/v1/franchises/{franchise['id']}", json={"description": brief})
    assert updated.status_code == 200, updated.text

    provider = FakeProvider()
    client.app.state.ai_provider = provider
    client.app.state.settings.openai_api_key = SecretStr("test-key-not-real")
    client.app.state.settings.ai_model = "synthetic-test-model"
    response = client.post(f"/api/v1/leagues/{league['id']}/ai/requests", json={
        "purpose": "strategy_explanation", "request_key": str(uuid4()), "franchise_id": franchise["id"],
    })
    assert response.status_code == 200, response.text
    context = json.loads(provider.contexts[0])
    assert context["franchise"]["description"] == brief
    assert context["franchises"][0]["description"] == brief


def test_chatgpt_plan_usage_must_be_enabled_before_requests_are_available(client, league):
    client.app.state.settings.chatgpt_runtime_key = SecretStr("x" * 64)
    client.app.state.settings.chatgpt_runtime_url = "http://127.0.0.1:1"
    prefix = f"/api/v1/leagues/{league['id']}"
    status = client.get(f"{prefix}/ai/status")
    assert status.status_code == 200
    assert status.json()["configured"] is False
    assert status.json()["provider"] == "none"
    response = client.post(f"{prefix}/ai/requests", json={"purpose": "season_recap", "request_key": str(uuid4())})
    assert response.status_code == 503
    assert "Connect ChatGPT" in response.json()["error"]["message"]


def test_chatgpt_actions_require_an_existing_league(client):
    client.app.state.settings.chatgpt_runtime_key = SecretStr("x" * 64)
    response = client.post("/api/v1/leagues/9999/ai/chatgpt/sign-in")
    assert response.status_code == 404


def test_ai_franchise_ideas_are_logged_proposals_and_do_not_create_records(client, league, franchise):
    idea = SuggestedFranchise(name="Stormbreakers", abbreviation="STB", character_universe="Original", description="A fast, weather-themed club.", primary_color="#124A65", secondary_color="#F0B84A", rationale="The colors pair deep ocean blue with a bright storm warning gold.")
    client.app.state.ai_provider = FakeProvider(AIContent(title="Franchise identity ideas", body="Choose an idea and review it before creating a franchise.", facts=[], source_game_ids=[], proposed_characters=[], proposed_franchises=[idea]))
    client.app.state.settings.openai_api_key = SecretStr("test-key-not-real")
    client.app.state.settings.ai_model = "synthetic-test-model"
    prefix = f"/api/v1/leagues/{league['id']}"
    response = client.post(f"{prefix}/ai/requests", json={"purpose": "franchise_ideas", "request_key": str(uuid4()), "notes": "Suggest a storm theme"})
    assert response.status_code == 200, response.text
    assert response.json()["content"]["proposed_franchises"][0]["name"] == "Stormbreakers"
    franchises = client.get(f"/api/v1/franchises?league_id={league['id']}").json()
    assert [item["id"] for item in franchises] == [franchise["id"]]
    usage = client.get(f"{prefix}/ai/usage").json()
    assert usage[0]["purpose"] == "franchise_ideas"
    assert usage[0]["status"] == "complete"


def test_franchise_ideas_reject_existing_franchise_names(client, league, franchise):
    idea = SuggestedFranchise(name=franchise["name"], abbreviation="NEW", character_universe="Test Universe", description="Duplicate identity.", primary_color="#124A65", secondary_color="#F0B84A", rationale="Not unique.")
    client.app.state.ai_provider = FakeProvider(AIContent(title="Franchise ideas", body="Review before use.", facts=[], source_game_ids=[], proposed_characters=[], proposed_franchises=[idea]))
    client.app.state.settings.openai_api_key = SecretStr("test-key-not-real")
    client.app.state.settings.ai_model = "synthetic-test-model"
    response = client.post(f"/api/v1/leagues/{league['id']}/ai/requests", json={"purpose": "franchise_ideas", "request_key": str(uuid4())})
    assert response.status_code == 503
    assert "no league data was generated" in response.json()["error"]["message"]


def test_founding_package_generates_and_approves_144_theme_players_and_supporting_gms(client, league, franchise):
    prefix = f"/api/v1/leagues/{league['id']}"
    franchises = [franchise]
    for number in range(1, 16):
        response = client.post("/api/v1/franchises", json={"league_id": league["id"], "name": f"Franchise {number}", "abbreviation": f"T{number:02d}", "conference": None, "character_universe": f"Universe {number}"})
        assert response.status_code == 201, response.text
        franchises.append(response.json())
    packages = []
    for number, team in enumerate(franchises):
        universe = team["character_universe"]
        players = []
        for slot in ("C", "LW", "RW", "LD", "RD", "G", "B1", "B2", "B3"):
            position = "C" if slot.startswith("B") else slot
            goalie = [SuggestedAttribute(attribute=key, value=70) for key in GOALIE_ATTRIBUTES] if position == "G" else []
            players.append(FoundingPlayer(
                name=f"Hero {number} {slot}", character_universe=universe, primary_position=position,
                secondary_positions=[], archetype="Two-way", overall_rating=75, potential_rating=82,
                attributes=[SuggestedAttribute(attribute=key, value=75) for key in SKATER_ATTRIBUTES],
                goalie_attributes=goalie, assigned_position=slot,
            ))
        packages.append(FoundingFranchisePackage(
            franchise_id=team["id"],
            general_manager=SuggestedFoundingGM(
                character_name=f"Niche executive {number}", character_universe=universe,
                archetype="Patient builder", attributes=SuggestedGMAttributes(**{key: 70 for key in ("trading", "drafting", "player_development", "negotiation", "analytics", "leadership", "risk_management")}),
                rationale="A capable supporting character, leaving the headline heroes available for the roster.",
            ),
            players=players,
        ))
    content = AIContent(title="Founding rosters", body="Sixteen themed teams with supporting-character GMs.", facts=[], source_game_ids=[], proposed_characters=[], founding_rosters=packages)
    client.app.state.ai_provider = FakeProvider(content)
    client.app.state.settings.openai_api_key = SecretStr("test-key-not-real")
    client.app.state.settings.ai_model = "synthetic-test-model"
    generation = client.post(f"{prefix}/jobs/founding-rosters", json={"expected_season": 1, "request_key": str(uuid4())})
    assert generation.status_code == 202, generation.text
    job = wait_for_job(client, league["id"], generation.json()["id"])
    assert job["status"] == "complete", job
    usage_id = job["result"]["usage_id"]
    approved = client.post(f"{prefix}/ai/requests/{usage_id}/approve-founding-rosters")
    assert approved.status_code == 200, approved.text
    assert approved.json() == {"approved": True, "franchises": 16, "players": 144, "general_managers": 16}
    directory = client.get(f"/api/v1/franchises?league_id={league['id']}").json()
    assert all(team["roster_count"] == 9 and team["general_manager_id"] for team in directory)
    assert len(client.get("/api/v1/players?limit=100").json()) + len(client.get("/api/v1/players?limit=100&offset=100").json()) == 144
    assert len(client.get("/api/v1/general-managers?limit=100").json()) == 16
    assert client.post(f"{prefix}/ai/requests/{usage_id}/approve-founding-rosters").json()["approved"] is True


def test_ai_draft_class_is_theme_scoped_logged_and_not_applied_until_offseason_automation(client, league, franchise):
    franchises = [franchise]
    for number in range(1, 16):
        response = client.post("/api/v1/franchises", json={"league_id": league["id"], "name": f"Draft Franchise {number}", "abbreviation": f"D{number:02d}", "conference": None, "character_universe": f"Draft Universe {number}"})
        assert response.status_code == 201, response.text
        franchises.append(response.json())
    with client.app.state.session_factory() as session:
        stored_league = session.get(League, league["id"])
        stored_league.current_phase = "offseason"
        session.add(LeagueOperation(league_id=league["id"], season=1, action="offseason", request_key=str(uuid4()), result={"stage": "development_review"}))
        session.commit()
    classes = []
    for team_number, team in enumerate(franchises):
        prospects = []
        for index in range(3):
            prospects.append(SuggestedCharacter(
                name=f"Rookie {team_number}-{index}", character_universe=team["character_universe"],
                primary_position="C", archetype="Playmaker", overall_rating=72, potential_rating=84,
                attributes=[SuggestedAttribute(attribute=key, value=74) for key in SKATER_ATTRIBUTES],
                goalie_attributes=[], rationale="A theme-eligible rookie prospect for the annual draft.",
            ))
        classes.append(FranchiseDraftClass(franchise_id=team["id"], prospects=prospects))
    content = AIContent(title="Annual draft classes", body="Three original rookie candidates for each franchise theme.", facts=[], source_game_ids=[], proposed_characters=[], draft_classes=classes)
    provider = FakeProvider(content)
    client.app.state.ai_provider = provider
    client.app.state.settings.openai_api_key = SecretStr("test-key-not-real")
    client.app.state.settings.ai_model = "synthetic-test-model"
    prefix = f"/api/v1/leagues/{league['id']}"
    response = client.post(f"{prefix}/ai/requests", json={"purpose": "draft_classes", "request_key": str(uuid4())})
    assert response.status_code == 200, response.text
    assert len(response.json()["content"]["draft_classes"]) == 16
    assert len(client.get("/api/v1/players?limit=100").json()) == 0
    usage = client.get(f"{prefix}/ai/usage").json()[0]
    assert usage["purpose"] == "draft_classes" and usage["status"] == "complete"


def test_ai_draft_class_rejects_a_franchise_theme_mismatch(client, league, franchise):
    franchises = [franchise]
    for number in range(1, 16):
        response = client.post("/api/v1/franchises", json={"league_id": league["id"], "name": f"Theme Franchise {number}", "abbreviation": f"H{number:02d}", "conference": None, "character_universe": f"Theme Universe {number}"})
        franchises.append(response.json())
    with client.app.state.session_factory() as session:
        session.get(League, league["id"]).current_phase = "offseason"
        session.add(LeagueOperation(league_id=league["id"], season=1, action="offseason", request_key=str(uuid4()), result={"stage": "development_review"}))
        session.commit()
    classes = []
    for team_number, team in enumerate(franchises):
        universe = "Wrong Universe" if team_number == 0 else team["character_universe"]
        prospects = [SuggestedCharacter(name=f"Unique {team_number}-{index}", character_universe=universe, primary_position="C", archetype="Two-way", overall_rating=70, potential_rating=80, attributes=[SuggestedAttribute(attribute=key, value=70) for key in SKATER_ATTRIBUTES], goalie_attributes=[], rationale="Candidate.") for index in range(3)]
        classes.append(FranchiseDraftClass(franchise_id=team["id"], prospects=prospects))
    client.app.state.ai_provider = FakeProvider(AIContent(title="Bad draft class", body="Not accepted.", facts=[], source_game_ids=[], proposed_characters=[], draft_classes=classes))
    client.app.state.settings.openai_api_key = SecretStr("test-key-not-real")
    client.app.state.settings.ai_model = "synthetic-test-model"
    response = client.post(f"/api/v1/leagues/{league['id']}/ai/requests", json={"purpose": "draft_classes", "request_key": str(uuid4())})
    assert response.status_code == 503
    assert "no league data was generated" in response.json()["error"]["message"]


def test_automated_offseason_generates_draft_gm_picks_lineups_and_advances(client, league):
    franchises = []
    for number in range(16):
        response = client.post("/api/v1/franchises", json={"league_id": league["id"], "name": f"Auto Club {number}", "abbreviation": f"A{number:02d}", "conference": None, "character_universe": f"Auto Universe {number}"})
        assert response.status_code == 201, response.text
        franchises.append(response.json())
    for index, team in enumerate(franchises):
        for slot in ("C", "LW", "RW", "LD", "RD", "G", "B1", "B2", "B3"):
            position = "C" if slot.startswith("B") else slot
            payload = player_payload(name=f"Auto {index} {slot}", position=position, character_universe=team["character_universe"], franchise_id=team["id"], assigned_position=slot)
            assert client.post("/api/v1/players", json=payload).status_code == 201
        executive = gm_payload(character_name=f"Auto GM {index}", character_universe=team["character_universe"], current_franchise_id=team["id"])
        assert client.post("/api/v1/general-managers", json=executive).status_code == 201
    assert client.post(f"/api/v1/leagues/{league['id']}/conferences/assign-defaults").status_code == 200
    proposal = RulesProposal().payload()
    with client.app.state.session_factory() as session:
        stored_league = session.get(League, league["id"])
        stored_league.current_phase = "offseason"
        rules = LeagueRulesVersion(league_id=league["id"], version=1, proposal=proposal, fingerprint=RulesProposal.from_payload(proposal).fingerprint(), status="approved")
        session.add(rules)
        session.flush()
        season = LeagueSeason(league_id=league["id"], season=1, rules_id=rules.id, random_seed=42, engine_version=ENGINE_VERSION, status="playoffs_complete")
        session.add(season)
        session.flush()
        for number in range(8):
            session.add(SeasonGame(season_id=season.id, competition="regular", game_number=number + 1, schedule_round=1, home_franchise_id=franchises[number * 2]["id"], away_franchise_id=franchises[number * 2 + 1]["id"], random_seed=number + 1))
        session.add(LeagueOperation(league_id=league["id"], season=1, action="offseason", request_key=str(uuid4()), result={"stage": "development_review"}))
        session.commit()
    draft_classes = []
    for team_number, team in enumerate(franchises):
        prospects = [SuggestedCharacter(name=f"Auto Rookie {team_number}-{index}", character_universe=team["character_universe"], primary_position="C", archetype="Playmaker", overall_rating=73 + index, potential_rating=84, attributes=[SuggestedAttribute(attribute=key, value=74) for key in SKATER_ATTRIBUTES], goalie_attributes=[], rationale="Generated from the franchise's theme for its annual rookie draft.") for index in range(3)]
        draft_classes.append(FranchiseDraftClass(franchise_id=team["id"], prospects=prospects))
    client.app.state.ai_provider = FakeProvider(AIContent(title="Annual draft class", body="Three eligible candidates for each franchise.", facts=[], source_game_ids=[], proposed_characters=[], draft_classes=draft_classes))
    client.app.state.settings.openai_api_key = SecretStr("test-key-not-real")
    client.app.state.settings.ai_model = "synthetic-test-model"
    payload = {"expected_season": 1, "request_key": str(uuid4()), "seed": 42}
    response = client.post(f"/api/v1/leagues/{league['id']}/offseason/automate", json=payload)
    assert response.status_code == 202, response.text
    job_id = response.json()["id"]
    duplicate = client.post(f"/api/v1/leagues/{league['id']}/offseason/automate", json=payload)
    assert duplicate.status_code == 202, duplicate.text
    assert duplicate.json()["id"] == job_id
    job = wait_for_job(client, league["id"], job_id)
    assert job["status"] == "complete", job
    assert job["result"]["complete"] is True
    assert job["result"]["draft_selections"] == 16
    assert job["result"]["automated_lineups"] == 16
    assert client.get(f"/api/v1/leagues/{league['id']}").json()["current_season"] == 2
    assert len(client.get(f"/api/v1/leagues/{league['id']}/draft?season=2").json()["selections"]) == 16
    assert all(team["roster_count"] == 9 and team["general_manager_id"] for team in client.get(f"/api/v1/franchises?league_id={league['id']}").json())
