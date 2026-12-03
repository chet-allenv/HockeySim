import { request } from './client'
import type { WorkflowJob } from './jobs'
import type { AssignmentResult, LineupEntry, Player, PlayerInput, Slot } from '../types'
import type { AIContent, AIFoundingFranchise, AIStatus, AIUsage, Award, Checkpoint, DevelopmentReview, DraftSelection, DraftState, GamePayload, Prospect, Story, Trade } from '../types/management'
import type { Operation, PlayerStatistics } from '../types/seasons'

const post = <T>(path: string, value: unknown = {}) => request<T>(path, {method: 'POST', body: JSON.stringify(value)})
export const managementAPI = {
  openOffseason: (id: number, season: number) => post<Operation>(`/leagues/${id}/offseason/open`, {expected_season: season, request_key: crypto.randomUUID(), seed: 42}),
  development: (id: number) => request<DevelopmentReview[]>(`/leagues/${id}/offseason/development`),
  prepareDevelopment: (id: number) => post<DevelopmentReview[]>(`/leagues/${id}/offseason/prepare-development`),
  approveDevelopment: (id: number, review: number, retire: boolean) => post<DevelopmentReview>(`/leagues/${id}/offseason/development/${review}/approve`, {retire}),
  approveDevelopmentBatch: (id: number, reviews: {review_id: number; retire: boolean}[]) => post<DevelopmentReview[]>(`/leagues/${id}/offseason/development/approve-all`, {reviews}),
  draft: (id: number, season?: number) => request<DraftState>(`/leagues/${id}/draft${season ? `?season=${season}` : ''}`),
  createProspect: (id: number, franchise: number, profile: PlayerInput) => post<Prospect>(`/leagues/${id}/draft/prospects`, {eligible_franchise_id: franchise, profile}),
  approveProspect: (id: number, prospect: number, notes: string) => post<Prospect>(`/leagues/${id}/draft/prospects/${prospect}/approve`, {eligibility_confirmed: true, ratings_confirmed: true, notes}),
  draftPick: (id: number, prospect: number, number: number, position: Slot) => post<DraftSelection>(`/leagues/${id}/draft/select`, {prospect_id: prospect, expected_selection_number: number, assigned_position: position}),
  draftRecommendation: (id: number) => post<{prospect_id: number; franchise_id: number; selection_number: number; rationale: string}>(`/leagues/${id}/draft/gm-recommendation`),
  freeAgents: (id: number) => request<Player[]>(`/leagues/${id}/free-agents`),
  sign: (id: number, player: number, franchise: number, position: Slot) => post<Player>(`/leagues/${id}/free-agents/sign`, {player_id: player, franchise_id: franchise, assigned_position: position}),
  release: (id: number, player: number, membership: number) => post<Player>(`/leagues/${id}/free-agents/release`, {player_id: player, expected_membership_id: membership}),
  advance: (id: number, season: number) => post<Operation>(`/leagues/${id}/offseason/advance`, {expected_season: season, request_key: crypto.randomUUID(), seed: 42}),
  automateOffseason: (id: number, season: number) => post<WorkflowJob>(`/leagues/${id}/offseason/automate`, {expected_season: season, request_key: crypto.randomUUID(), seed: 42}),
  trades: (id: number, offset = 0) => request<Trade[]>(`/leagues/${id}/trades?limit=20&offset=${offset}`),
  proposeTrade: (id: number, offering: number, receiving: number, offered: number[], requested: number[], parent?: number) => post<Trade>(`/leagues/${id}/trades`, {offering_franchise_id: offering, receiving_franchise_id: receiving, offered_player_ids: offered, requested_player_ids: requested, parent_id: parent ?? null, request_key: crypto.randomUUID()}),
  negotiate: (id: number, trade: number) => post<Trade>(`/leagues/${id}/trades/${trade}/negotiate`),
  execute: (id: number, trade: number) => post<Trade>(`/leagues/${id}/trades/${trade}/execute`),
  autonomousTrades: (id: number) => post<Trade[]>(`/leagues/${id}/agents/propose-trades`),
  gmLineup: (franchise: number) => post<{assignments: LineupEntry[]; rationale: string; needs: string[]}>(`/franchises/${franchise}/gm-lineup-plan`),
  events: (game: string) => request<GamePayload>(`/games/${game}/events`),
  replay: (game: string) => post<{matches: boolean; engine_version: string}>(`/games/${game}/replay`),
  checkpoints: (id: number) => request<Checkpoint[]>(`/leagues/${id}/checkpoints`),
  restoreCopy: (id: number, checkpoint: number) => post<{restored_filename: string; folder: string; validation: {valid: boolean}; activation: string; live_database_changed: boolean}>(`/leagues/${id}/checkpoints/${checkpoint}/restore-copy`),
  aiStatus: (id: number) => request<AIStatus>(`/leagues/${id}/ai/status`),
  chatgptAction: (id: number, action: 'sign-in' | 'disconnect') => post<{session: AIStatus['chatgpt']['session']}>(`/leagues/${id}/ai/chatgpt/${action}`),
  savedAIRequest: (id: number, usage: number) => request<Pick<AIUsage, 'id' | 'status' | 'result'>>(`/leagues/${id}/ai/requests/${usage}`),
  aiUsage: (id: number, offset = 0) => request<AIUsage[]>(`/leagues/${id}/ai/usage?limit=20&offset=${offset}`),
  aiGenerate: (id: number, purpose: string, franchise: number | null, notes: string, requestKey: string = crypto.randomUUID()) => post<{usage_id: number; status: string; content: NonNullable<AIUsage['result']>}>(`/leagues/${id}/ai/requests`, {purpose, franchise_id: franchise, notes, request_key: requestKey}),
  approveFoundingRosters: (id: number, usage: number) => post<{approved: boolean; franchises: number; players: number; general_managers: number}>(`/leagues/${id}/ai/requests/${usage}/approve-founding-rosters`),
  correctFoundingPackage: (id: number, usage: number, pack: AIFoundingFranchise, notes: string) => post<{usage_id: number; status: string; content: AIContent}>(`/leagues/${id}/ai/requests/${usage}/correct-founding-package`, {request_key: crypto.randomUUID(), package: pack, notes}),
  approveStory: (id: number, usage: number, title: string, body: string) => post<Story>(`/leagues/${id}/ai/requests/${usage}/approve-story`, {title, body, facts_reviewed: true}),
  generateSeasonStory: (id: number) => post<Story>(`/leagues/${id}/stories/generate-season-recap`),
  stories: (id: number, offset = 0) => request<Story[]>(`/leagues/${id}/stories?limit=20&offset=${offset}`),
  careers: (id: number, competition: string) => request<PlayerStatistics[]>(`/leagues/${id}/history/careers?competition=${competition}`),
  records: (id: number, competition: string) => request<Record<string, {player_id: number; season: number; value: number} | null>>(`/leagues/${id}/history/records?competition=${competition}`),
  awards: (id: number) => request<Award[]>(`/leagues/${id}/awards`),
  grantAward: (id: number, value: {season: number; competition: string; name: string; player_id: number | null; franchise_id: number | null; description: string}) => post<Award>(`/leagues/${id}/awards`, value),
  uploadPortrait: (id: number, file: File, source: string, license: string) => request<Player>(`/players/${id}/portrait?source=${encodeURIComponent(source)}&license=${encodeURIComponent(license)}`, {method: 'POST', headers: {'Content-Type': file.type}, body: file}),
}
