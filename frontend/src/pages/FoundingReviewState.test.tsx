import { fireEvent, render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'
import { LeagueProvider } from '../hooks/useLeague'
import { Season } from './Season'

test('one unsaved franchise locks other editors and bulk approval until discard', async () => {
  const attributes = {trading: 70, drafting: 70, player_development: 70, negotiation: 70, analytics: 70, leadership: 70, risk_management: 70}
  const teams = Array.from({length: 16}, (_, index) => ({id: index + 1, name: `Club ${index}`, active: true, roster_count: 0, general_manager_id: null}))
  const packages = teams.map(team => ({franchise_id: team.id, general_manager: {character_name: `GM ${team.id}`, character_universe: 'Tests', archetype: 'Balanced', rationale: 'Eligible executive.', attributes}, players: []}))
  const fetcher = vi.fn((url: string, options?: RequestInit) => Promise.resolve(new Response(JSON.stringify(url.includes('/leagues?') ? [{id: 1, name: 'Founding review', current_season: 1, current_phase: 'setup'}] : url.includes('/franchises?') ? teams : url.includes('/ai/usage?') ? [{id: 3, purpose: 'founding_rosters', season: 1, status: 'complete', result: {title: 'Founding review', body: 'Review each franchise.', founding_rosters: packages}}] : url.endsWith('/ai/status') ? {configured: false} : url.endsWith('/validation') ? {ready: false, issues: []} : []), {status: 200})))
  vi.stubGlobal('fetch', fetcher)
  render(<QueryClientProvider client={new QueryClient({defaultOptions: {queries: {retry: false}}})}><MemoryRouter><LeagueProvider><Season/></LeagueProvider></MemoryRouter></QueryClientProvider>)
  const approve = await screen.findByRole('button', {name: 'Approve and create all rosters & GMs'})
  expect(approve).toBeEnabled()
  const names = screen.getAllByLabelText('GM name')
  fireEvent.change(names[0], {target: {value: 'Unsaved executive'}})
  expect(approve).toBeDisabled()
  expect(names[0]).toBeEnabled()
  expect(names[1]).toBeDisabled()
  fireEvent.click(screen.getByRole('button', {name: 'Discard unsaved changes'}))
  expect(names[0]).toHaveValue('GM 1')
  expect(names[1]).toBeEnabled()
  expect(approve).toBeEnabled()
  expect(fetcher.mock.calls.every(([, options]) => !options?.method || options.method === 'GET')).toBe(true)
})
