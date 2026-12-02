import type { Activity, AssignmentInput, AssignmentResult, Franchise, FranchiseInput, GM, GMAppointmentInput, GMAppointmentResult, GMInput, GMTenure, League, LineupEntry, Membership, Player, PlayerInput, Summary, ValidationReport } from '../types'

const base = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '')
export const apiUrl = (path: string) => `${base}/api/v1${path}`
export const assetUrl = (path: string) => path.startsWith('/') ? `${base}${path}` : path

export class APIError extends Error {
  constructor(message: string, public status: number) { super(message); this.name = 'APIError' }
}

export async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  let response: Response
  try {
    response = await fetch(apiUrl(path), { ...options, headers: { 'Content-Type': 'application/json', ...options.headers } })
  } catch { throw new APIError('Cannot reach the league server. Start FastAPI on port 8000 and try again.', 0) }
  const body = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = body?.error?.details?.map((d: {field: string; message: string}) => `${d.field}: ${d.message}`).join('; ')
    throw new APIError(detail || body?.error?.message || `Server request failed (${response.status}).`, response.status)
  }
  if (body === null) throw new APIError('The server returned an unreadable response.', response.status)
  return body as T
}

// Fetch every page for complete directory counts/filters; individual API calls
// remain bounded. Replace with incremental UI pagination for large histories.
async function all<T>(path: string): Promise<T[]> {
  const result: T[] = []
  for (let offset = 0; ; offset += 100) {
    const page = await request<T[]>(`${path}${path.includes('?') ? '&' : '?'}limit=100&offset=${offset}`)
    result.push(...page)
    if (page.length < 100) return result
  }
}
const post = <T>(path: string, value: unknown) => request<T>(path, {method: 'POST', body: JSON.stringify(value)})
export const api = {
  leagues: () => all<League>('/leagues'),
  createLeague: (value: {name: string; current_season: number}) => post<League>('/leagues', value),
  franchises: (leagueId?: number) => all<Franchise>(`/franchises${leagueId ? `?league_id=${leagueId}` : ''}`),
  franchise: (id: string) => request<Franchise>(`/franchises/${id}`),
  createFranchise: (value: FranchiseInput) => post<Franchise>('/franchises', value),
  patchFranchise: (id: number, value: Partial<Pick<FranchiseInput, 'conference' | 'name' | 'abbreviation' | 'description' | 'primary_color' | 'secondary_color' | 'active'>>) => request<Franchise>(`/franchises/${id}`, {method: 'PATCH', body: JSON.stringify(value)}),
  deleteFranchise: (id: number) => request<{deleted: boolean; id: number}>(`/franchises/${id}`, {method: 'DELETE'}),
  roster: (id: string) => request<Membership[]>(`/franchises/${id}/roster`),
  rosterHistory: (kind: 'franchises' | 'players', id: string) => all<Membership>(`/${kind}/${id}/roster-history`),
  updateLineup: (id: number, assignments: LineupEntry[]) => request<Membership[]>(`/franchises/${id}/lineup`, {method: 'PUT', body: JSON.stringify({assignments})}),
  assignPlayer: (id: number, input: AssignmentInput) => request<AssignmentResult>(`/players/${id}/roster`, {method: 'PUT', body: JSON.stringify(input)}),
  players: () => all<Player>('/players'),
  player: (id: string) => request<Player>(`/players/${id}`),
  createPlayer: (value: PlayerInput) => post<Player>('/players', value),
  retirePlayer: (id: number) => request<Player>(`/players/${id}`, {method: 'PATCH', body: JSON.stringify({career_status: 'retired'})}),
  gms: () => all<GM>('/general-managers'),
  createGM: (value: GMInput) => post<GM>('/general-managers', value),
  gmHistory: (id: number) => all<GMTenure>(`/franchises/${id}/gm-history`),
  gmTenures: (id: number) => all<GMTenure>(`/general-managers/${id}/tenures`),
  appointGM: (id: number, input: GMAppointmentInput) => request<GMAppointmentResult>(`/franchises/${id}/general-manager`, {method: 'PUT', body: JSON.stringify(input)}),
  activity: (scope: 'leagues' | 'franchises', id: number, offset = 0, limit = 5) => request<Activity[]>(`/${scope}/${id}/activity?offset=${offset}&limit=${limit}`),
  validation: (id: number) => request<ValidationReport>(`/leagues/${id}/validation`),
  assignDefaultConferences: (id: number) => request<{assigned: number; conferences: string[]; counts: Record<string, number>}>(`/leagues/${id}/conferences/assign-defaults`, {method: 'POST'}),
  summary: (id: number) => request<Summary>(`/leagues/${id}/summary`),
}

export async function downloadExport(id: number): Promise<void> {
  let response: Response
  try { response = await fetch(apiUrl(`/leagues/${id}/export`)) }
  catch { throw new APIError('Cannot reach the league server.', 0) }
  if (!response.ok) throw new APIError('Export failed. Check the server and league selection.', response.status)
  const url = URL.createObjectURL(await response.blob())
  const link = document.createElement('a')
  link.href = url; link.download = `league-${id}.xlsx`; link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
