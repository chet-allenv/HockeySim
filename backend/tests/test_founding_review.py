"""Commissioner corrections are immutable proposal receipts, never provider reruns."""
from uuid import uuid4

import pytest

from sqlalchemy import select

from app.models import AIUsageRecord, CommissionerActivity
from app.schemas.ai import AIContent, FoundingFranchisePackage, FoundingPlayer, SuggestedAttribute, SuggestedFoundingGM, SuggestedGMAttributes
from app.simulation.policy import GOALIE_ATTRIBUTES, SKATER_ATTRIBUTES


@pytest.fixture
def founding_proposal(client, league):
    packages = []
    for number in range(16):
        response = client.post("/api/v1/franchises", json={"league_id": league["id"], "name": f"Review Team {number}", "abbreviation": f"V{number:02d}", "character_universe": f"Review Universe {number}", "conference": None})
        assert response.status_code == 201
        team = response.json()
        players = []
        for slot in ("C", "LW", "RW", "LD", "RD", "G", "B1", "B2", "B3"):
            position = "C" if slot.startswith("B") else slot
            players.append(FoundingPlayer(name=f"Review Player {number} {slot}", character_universe=team["character_universe"],
                primary_position=position, archetype="Balanced", overall_rating=75, potential_rating=83,
                attributes=[SuggestedAttribute(attribute=key, value=75) for key in SKATER_ATTRIBUTES],
                goalie_attributes=[SuggestedAttribute(attribute=key, value=75) for key in GOALIE_ATTRIBUTES] if position == "G" else [],
                assigned_position=slot, secondary_positions=[]))
        packages.append(FoundingFranchisePackage(franchise_id=team["id"], players=players,
            general_manager=SuggestedFoundingGM(character_name=f"Review GM {number}", character_universe=team["character_universe"], archetype="Patient",
                attributes=SuggestedGMAttributes(**{key: 70 for key in ("trading", "drafting", "player_development", "negotiation", "analytics", "leadership", "risk_management")}), rationale="Review fixture")))
    content = AIContent(title="Synthetic founding proposal", body="For review.", facts=[], source_game_ids=[], proposed_characters=[], founding_rosters=packages)
    with client.app.state.session_factory() as session:
        source = AIUsageRecord(league_id=league["id"], season=1, purpose="founding_rosters", model="synthetic-provider", status="complete", request_key=str(uuid4()), reserved_tokens=100, result=content.model_dump(mode="json"))
        session.add(source)
        session.commit()
        return source.id, content


def test_founding_correction_preserves_source_and_manual_ratings_and_is_idempotent(client, league, founding_proposal):
    usage_id, content = founding_proposal
    package = content.founding_rosters[0].model_dump(mode="json")
    package["players"][0]["name"] = "Commissioner corrected character"
    package["players"][0]["overall_rating"] = 89
    payload = {"request_key": str(uuid4()), "package": package, "notes": "Commissioner reviewed identity and rating correction"}
    url = f"/api/v1/leagues/{league['id']}/ai/requests/{usage_id}/correct-founding-package"
    response = client.post(url, json=payload)
    assert response.status_code == 200, response.text
    corrected_id = response.json()["usage_id"]
    assert corrected_id != usage_id
    assert client.post(url, json=payload).json()["usage_id"] == corrected_id
    with client.app.state.session_factory() as session:
        source = session.get(AIUsageRecord, usage_id)
        assert source.result == content.model_dump(mode="json")
        corrected = session.get(AIUsageRecord, corrected_id)
        assert corrected.result["founding_rosters"][0]["players"][0]["overall_rating"] == 89
        assert corrected.reserved_tokens == 0
        corrections = session.scalars(select(CommissionerActivity).where(CommissionerActivity.event_type == "founding_draft_corrected")).all()
        assert len(corrections) == 1
        assert corrections[0].summary.endswith(payload["notes"])
    assert client.get("/api/v1/players").json() == []
    assert client.post(f"/api/v1/leagues/{league['id']}/ai/requests/{corrected_id}/approve-founding-rosters").status_code == 200
    assert client.post(url, json=payload).json()["usage_id"] == corrected_id
    approved_url = f"/api/v1/leagues/{league['id']}/ai/requests/{corrected_id}/correct-founding-package"
    assert client.post(approved_url, json=payload | {"request_key": str(uuid4())}).status_code == 409


@pytest.mark.parametrize("invalid", ["universe", "duplicate"])
def test_founding_correction_rejects_universe_and_duplicate_identity(client, league, founding_proposal, invalid):
    usage_id, content = founding_proposal
    package = content.founding_rosters[0].model_dump(mode="json")
    if invalid == "universe":
        package["players"][0]["character_universe"] = "Unapproved universe"
    else:
        package["players"][0]["name"] = package["general_manager"]["character_name"]
    response = client.post(f"/api/v1/leagues/{league['id']}/ai/requests/{usage_id}/correct-founding-package", json={"request_key": str(uuid4()), "package": package, "notes": "Synthetic invalid correction"})
    assert response.status_code == 422, response.text
    assert client.get("/api/v1/players").json() == []
