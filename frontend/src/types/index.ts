export type Position = 'C' | 'LW' | 'RW' | 'LD' | 'RD' | 'G'
export type Slot = Position | 'B1' | 'B2' | 'B3'
export interface League { id: number; name: string; current_season: number; current_phase: string; current_date: string; created_at: string; updated_at: string }
export interface FranchiseInput { league_id: number; name: string; abbreviation: string; conference: string | null; character_universe: string; description: string; primary_color: string; secondary_color: string; founding_season: number; active: boolean; logo_path?: string | null }
export interface Franchise extends FranchiseInput { id: number; roster_count: number; general_manager_id: number | null; general_manager_name: string | null }
export interface Attributes { season: number; skating: number; shooting: number; passing: number; defense: number; physicality: number; hockey_iq: number; stamina: number; discipline: number }
export interface GoalieAttributes { season: number; reflexes: number; positioning: number; glove: number; blocking: number; rebound_control: number; movement: number; hockey_iq: number; stamina: number }
export interface PlayerInput { name: string; character_universe: string; primary_position: Position; secondary_positions: Position[]; archetype: string; overall_rating: number; potential_rating: number; league_experience: number; career_status: 'active' | 'retired'; morale?: number; consistency?: number; injury_proneness?: number; attributes: Attributes; goalie_attributes?: GoalieAttributes | null; franchise_id: number | null; assigned_position: Slot | null; portrait_path?: string | null; portrait_source?: string | null; portrait_license?: string | null }
export interface Player extends Omit<PlayerInput, 'attributes' | 'goalie_attributes' | 'franchise_id' | 'assigned_position'> { id: number; morale: number; consistency: number; injury_proneness: number; attributes: (Attributes & { overall_rating: number; potential_rating: number; morale: number; consistency: number; injury_proneness: number })[]; goalie_attributes: GoalieAttributes[]; current_franchise_id: number | null; current_franchise_name: string | null; created_at: string }
export interface GMAttributes { trading: number; drafting: number; player_development: number; negotiation: number; analytics: number; leadership: number; risk_management: number }
export interface GMInput { character_name: string; character_universe: string; current_franchise_id: number | null; former_player_id?: number | null; executive_experience: number; archetype: string; attributes: GMAttributes }
export interface GM extends GMInput { id: number; job_status: string }
export interface ValidationReport { league_id: number; ready: boolean; issues: {code: string; message: string; franchise_id: number | null}[] }
export interface Summary { franchise_count: number; active_player_count: number; assigned_gm_count: number }
export interface Membership { id: number; player_id: number; franchise_id: number; season: number; assigned_position: Slot; start_date: string; end_date: string | null; roster_status: string }
export interface AssignmentInput { expected_membership_id: number | null; franchise_id: number | null; assigned_position: Slot | null }
export interface AssignmentResult { membership: Membership | null; changed: boolean }
export interface LineupEntry { player_id: number; membership_id: number; assigned_position: Slot }
export interface GMTenure { id: number; gm_id: number; franchise_id: number; started_season: number; ended_season: number | null; contracted_through_season?: number | null; started_at: string; ended_at: string | null; end_reason: 'dismissed' | 'replaced' | null; record_source: 'commissioner' | 'migration_snapshot' }
export interface GMAppointmentInput { gm_id: number | null; expected_tenure_id: number | null }
export interface GMAppointmentResult { tenure: GMTenure | null; changed: boolean }
export interface Activity { id: number; league_id: number | null; franchise_id: number | null; player_id: number | null; gm_id: number | null; season: number | null; event_date?: string | null; event_type: string; summary: string; created_at: string }
