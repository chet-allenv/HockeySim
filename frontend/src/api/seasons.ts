import { request } from './client'
import type { Injury, LeagueSeason, Operation, PlayerStatistics, PlayoffSeries, RulesVersion, ScheduledGame, SeasonCalendar, StandingsRow } from '../types/seasons'

const post = <T>(path: string, body: unknown = {}) => request<T>(path, {method: 'POST', body: JSON.stringify(body)})
export const seasonsAPI = {
  defaults: () => request<{proposal: Record<string, unknown>; notes: string[]}>('/rules/proposed-defaults'),
  rules: (id: number) => request<RulesVersion[]>(`/leagues/${id}/rules`),
  propose: (id: number, proposal: Record<string, unknown>) => post<RulesVersion>(`/leagues/${id}/rules`, {proposal}),
  calibrate: (id: number, rules: RulesVersion) => post<RulesVersion>(`/leagues/${id}/rules/${rules.id}/calibrate`),
  approve: (id: number, rules: RulesVersion) => post<RulesVersion>(`/leagues/${id}/rules/${rules.id}/approve`, {fingerprint: rules.fingerprint, franchises_reviewed: true, characters_reviewed: true, ratings_reviewed: true, test_season_reviewed: true}),
  seasons: (id: number) => request<LeagueSeason[]>(`/leagues/${id}/seasons`),
  operations: (id: number) => request<Operation[]>(`/leagues/${id}/operations`),
  run: (id: number, action: string, season: number, seed: number, key: string) => post<Operation>(`/leagues/${id}/run/${action}`, {expected_season: season, seed, request_key: key}),
  standings: (id: number, season: number) => request<StandingsRow[]>(`/leagues/${id}/seasons/${season}/standings`),
  statistics: (id: number, season: number, competition: string) => request<PlayerStatistics[]>(`/leagues/${id}/seasons/${season}/statistics?competition=${competition}`),
  games: (id: number, season: number, competition: string, offset: number) => request<ScheduledGame[]>(`/leagues/${id}/seasons/${season}/games?competition=${competition}&offset=${offset}&limit=25`),
  calendar: (id: number, season: number) => request<SeasonCalendar>(`/leagues/${id}/seasons/${season}/calendar`),
  advanceCalendar: (id: number, season: number, seed: number, throughDate: string, expectedScheduleRound?: number) => post<Operation>(`/leagues/${id}/calendar/advance`, {expected_season: season, request_key: crypto.randomUUID(), seed, through_date: throughDate, expected_schedule_round: expectedScheduleRound}),
  playoffs: (id: number, season: number) => request<PlayoffSeries[]>(`/leagues/${id}/seasons/${season}/playoffs`),
  injuries: (id: number) => request<Injury[]>(`/leagues/${id}/injuries`),
}
