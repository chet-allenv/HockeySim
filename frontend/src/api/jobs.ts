import { request } from './client'

export interface WorkflowJob {
  id: number; league_id: number; season: number; kind: string
  status: 'queued' | 'running' | 'blocked' | 'cancelled' | 'complete'
  stage: string; stages: string[]; completed_stages: number; total_stages: number
  progress: number; result: Record<string, unknown>; error: string | null
  cancel_requested: boolean; can_resume: boolean; can_cancel: boolean
  created_at: string; updated_at: string
  configuration?: {seed: number | null; generation_mode: 'reviewed' | 'ai' | null; ai_strategy: boolean}
}
const post = <T>(path: string, body: unknown = {}) => request<T>(path, {method: 'POST', body: JSON.stringify(body)})
export const jobsAPI = {
  list: (league: number) => request<WorkflowJob[]>(`/leagues/${league}/jobs`),
  phase: (league: number, phase: 'regular' | 'playoffs', season: number, seed: number, key: string) => post<WorkflowJob>(`/leagues/${league}/jobs/${phase}`, {expected_season: season, request_key: key, seed}),
  founding: (league: number, season: number, key: string, notes: string) => post<WorkflowJob>(`/leagues/${league}/jobs/founding-rosters`, {expected_season: season, request_key: key, notes}),
  offseason: (league: number, season: number, mode: 'reviewed' | 'ai', key: string, aiStrategy = false) => post<WorkflowJob>(`/leagues/${league}/jobs/offseason`, {expected_season: season, generation_mode: mode, request_key: key, seed: 42, ai_strategy: aiStrategy}),
  resume: (league: number, job: number) => post<WorkflowJob>(`/leagues/${league}/jobs/${job}/resume`),
  restartWithAI: (league: number, job: number) => post<WorkflowJob>(`/leagues/${league}/jobs/${job}/restart-with-ai`),
  cancel: (league: number, job: number) => post<WorkflowJob>(`/leagues/${league}/jobs/${job}/cancel`),
}
