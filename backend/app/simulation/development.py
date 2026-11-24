from random import Random

from app.simulation.policy import RulesProposal, weighted_overall


def development_proposal(position: str, attributes: dict[str, int], goalie_attributes: dict[str, int], overall: int, potential: int, experience: int, games_played: int, policy: RulesProposal, seed: int, morale: int = 50, consistency: int = 50, injury_proneness: int = 50, team_success: float = .5, gm_development: int = 50) -> dict:
    """Experience/opportunity-based proposals; never consult canonical age."""
    rng = Random(seed)
    if experience <= 3 and overall < potential:
        delta = rng.randint(0, 3) if games_played >= 20 else rng.randint(0, 1)
        if games_played >= 40 and rng.random() < policy.exceptional_growth_probability:
            delta = rng.randint(4, 5)
    elif experience >= 9:
        delta = -rng.randint(1, 2) if rng.random() < min(.9, .2 + (experience - 9) * .08) else 0
    else:
        delta = rng.choice((0, 0, 1)) if overall < potential else 0
    if 0 <= delta < 3 and experience <= 7 and overall < potential and games_played >= 40 and rng.random() < max(0, min(.2, (team_success - .5) / 2 + (gm_development - 50) / 500)):
        delta += 1
    delta = min(delta, max(0, potential - overall)) if delta > 0 else delta
    def adjust(values):
        return {key: max(1, min(99, value + delta)) for key, value in values.items()}
    updated, updated_goalie = adjust(attributes), adjust(goalie_attributes)
    new_overall = weighted_overall(position, updated_goalie if position == "G" else updated, policy)
    retirement_chance = 0 if experience < policy.retirement_start_experience else min(.65, policy.retirement_probability * (experience - policy.retirement_start_experience + 1))
    context = {"morale": max(1, min(99, morale + round((team_success - .5) * 8) + (1 if games_played >= 40 else -1))), "consistency": min(99, consistency + int(experience > 0 and experience % 4 == 0)), "injury_proneness": injury_proneness}
    return {"attributes": updated, "goalie_attributes": updated_goalie, "season_context": context, "overall_rating": new_overall, "potential_rating": potential, "league_experience": experience + int(games_played > 0), "retire": rng.random() < retirement_chance, "attribute_change": delta, "rationale": f"Based on {experience} league seasons, {games_played} games of opportunity, team performance, GM development, potential and the approved rules version."}
