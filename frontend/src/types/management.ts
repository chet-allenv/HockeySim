import type { PlayerInput } from './index'

export interface DevelopmentReview { id: number; player_id: number; status: string; proposal: {previous_overall: number; overall_rating: number; potential_rating: number; league_experience: number; retire: boolean; rationale: string; attributes: Record<string, number>; goalie_attributes: Record<string, number>} }
export interface Prospect { id: number; league_id: number; season: number; eligible_franchise_id: number; profile: PlayerInput; status: string; approval_notes: string | null }
export interface DraftSelection { id: number; season: number; selection_number: number; franchise_id: number; prospect_id: number; player_id: number; ratings_at_selection: PlayerInput }
export interface DraftState { season: number; order: number[]; prospects: Prospect[]; selections: DraftSelection[]; next_selection_number: number | null }
export interface Trade { id: number; league_id: number; season: number; offering_franchise_id: number; receiving_franchise_id: number; offered_player_ids: number[]; requested_player_ids: number[]; parent_id: number | null; status: string; public_reasoning: string; request_key: string; created_at: string; completed_at: string | null }
export interface Checkpoint { id: number; season: number; phase: string; created_at: string; engine_version: string; random_seed: number; validation_status: string }
export interface HockeyEvent { sequence: number; second: number; kind: string; franchise_id: number; player_id: number | null; goalie_id: number | null; assists: number[]; strength: string; successful: boolean; duration: number }
export interface GamePayload { id: number; competition: string; game_number: number; home_id: number; away_id: number; random_seed: number; status?: string; decision?: string; events: HockeyEvent[] }
export interface AICharacter { name: string; character_universe: string; primary_position: PlayerInput['primary_position']; archetype: string; overall_rating: number; potential_rating: number; attributes: {attribute: string; value: number}[]; goalie_attributes: {attribute: string; value: number}[]; rationale: string }
export interface AIContent { title: string; body: string; facts: string[]; source_game_ids: number[]; proposed_characters: AICharacter[] }
export interface AIUsage { id: number; season: number; purpose: string; model: string; input_tokens: number; output_tokens: number; reserved_tokens: number; status: string; result: AIContent | null; story_id: number | null; created_at: string }
export interface AIStatus { configured: boolean; model: string | null; daily_calls: number; daily_call_limit: number; reserved_tokens_today: number; daily_token_budget: number; note: string }
export interface Story { id: number; season: number; title: string; body: string; created_at: string; usage_id: number; source: string }
export interface Award { id: number; season: number; competition: string; name: string; player_id: number | null; franchise_id: number | null; description: string; created_at: string }
