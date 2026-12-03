import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'
import { LeagueProvider } from '../hooks/useLeague'
import { Season } from './Season'
import { Dashboard } from './Dashboard'

const league = {id: 1, name: 'Workflow Test League', current_season: 1, current_phase: 'setup'}
const job = {id: 8, league_id: 1, season: 1, kind: 'regular', status: 'blocked', stage: 'simulate_regular', stages: ['simulate_regular'], completed_stages: 0, total_stages: 1, progress: 20, result: {}, error: 'Assign an eligible starting goalie.', can_resume: true, can_cancel: true, cancel_requested: false}
function mount(content: React.ReactNode, answer: (url: string, options?: RequestInit) => unknown) {
  const fetcher = vi.fn((url: string, options?: RequestInit) => Promise.resolve(new Response(JSON.stringify(answer(url, options) ?? (url.includes('/leagues?') ? [league] : [])), {status: 200})))
  vi.stubGlobal('fetch', fetcher)
  render(<QueryClientProvider client={new QueryClient({defaultOptions: {queries: {retry: false}}})}><MemoryRouter><LeagueProvider>{content}</LeagueProvider></MemoryRouter></QueryClientProvider>)
  return fetcher
}

test('season restores saved blocked job and resumes it without creating a duplicate', async () => {
  const fetcher = mount(<Season/>, (url, options) => url.endsWith('/jobs/8/resume') ? {...job, status: 'queued', can_resume: false} : url.endsWith('/jobs') ? [job] : url.endsWith('/validation') ? {ready: true, issues: []} : undefined)
  expect(await screen.findByText('Assign an eligible starting goalie.')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', {name: 'Resume regular'}))
  await waitFor(() => expect(fetcher.mock.calls.some(([url, options]) => url.endsWith('/jobs/8/resume') && options?.method === 'POST')).toBe(true))
  expect(fetcher.mock.calls.some(([url]) => url.endsWith('/jobs/regular'))).toBe(false)
})

test('founding generation resumes its durable job and displays saved franchise progress', async () => {
  const teams = Array.from({length: 16}, (_, index) => ({id: index + 1, name: `Club ${index}`, active: true, roster_count: 0, general_manager_id: null}))
  const founding = {...job, id: 9, kind: 'founding_rosters', stage: 'generate_founding_rosters', error: 'Provider timed out; completed packages were retained.'}
  const fetcher = mount(<Season/>, (url) => url.endsWith('/jobs/9/resume') ? {...founding, status: 'queued'} : url.endsWith('/jobs') ? [founding] : url.includes('/franchises?') ? teams : url.endsWith('/ai/status') ? {configured: true} : url.includes('/ai/usage?') ? [{id: 3, season: 1, purpose: 'founding_rosters', model: 'coordinator', status: 'failed', result: {completed: 12, total: 16, children: []}}] : url.endsWith('/validation') ? {ready: false, issues: []} : undefined)
  expect(await screen.findByText('12 of 16 franchise packages saved.')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', {name: 'Resume founding generation'}))
  await waitFor(() => expect(fetcher.mock.calls.some(([url, options]) => url.endsWith('/jobs/9/resume') && options?.method === 'POST')).toBe(true))
  expect(fetcher.mock.calls.some(([url]) => url.endsWith('/ai/requests'))).toBe(false)
})

test('operational dashboard shows the next phase and real standings instead of a founding checklist', async () => {
  mount(<Dashboard/>, url => url.includes('/leagues?') ? [{...league, current_phase: 'playoffs'}] : url.endsWith('/seasons') ? [{id: 1, season: 1, status: 'regular_complete'}] : url.endsWith('/standings') ? [{franchise_id: 1, games: 80, wins: 50, points: 106}] : url.endsWith('/summary') ? {franchise_count: 16, active_player_count: 144, assigned_gm_count: 16} : url.endsWith('/validation') ? {ready: true, issues: []} : undefined)
  expect(await screen.findByRole('link', {name: 'Run / resume the playoffs'})).toBeInTheDocument()
  expect(await screen.findByText('106')).toBeInTheDocument()
  expect(screen.queryByText('FOUNDING CHECKLIST')).not.toBeInTheDocument()
})
