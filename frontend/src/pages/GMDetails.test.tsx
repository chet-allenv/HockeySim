import { render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { vi } from 'vitest'
import { GMDetails } from './GMDetails'

test('GM profile links authoritative employment and public decision history', async () => {
  const gm = {id: 3, character_name: 'Recorded Executive', character_universe: 'Synthetic Universe', current_franchise_id: 1, former_player_id: null, executive_experience: 7, archetype: 'Defense-first', job_status: 'active', attributes: {trading: 75, drafting: 80, player_development: 77, negotiation: 76, analytics: 82, leadership: 78, risk_management: 74}}
  const fetcher = vi.fn((url: string) => Promise.resolve(new Response(JSON.stringify(
    url.includes('/activity?') ? [{id: 9, gm_id: 3, season: 7, event_type: 'gm_strategy_selected', summary: 'Recorded Executive retained a defensive core.', franchise_id: 1, player_id: null}]
      : url.includes('/tenures?') ? [{id: 4, gm_id: 3, franchise_id: 1, started_season: 1, ended_season: null, end_reason: null, record_source: 'commissioner'}]
      : url.includes('/franchises?') ? [{id: 1, name: 'Recorded Franchise'}] : gm,
  ), {status: 200})))
  vi.stubGlobal('fetch', fetcher)
  render(<QueryClientProvider client={new QueryClient({defaultOptions: {queries: {retry: false}}})}><MemoryRouter initialEntries={['/general-managers/3']}><Routes><Route path="/general-managers/:id" element={<GMDetails/>}/></Routes></MemoryRouter></QueryClientProvider>)
  expect(await screen.findByRole('heading', {name: 'Recorded Executive'})).toBeInTheDocument()
  expect(await screen.findByText('Recorded Executive retained a defensive core.')).toBeInTheDocument()
  expect(screen.getByText('7 recorded executive seasons')).toBeInTheDocument()
  expect(screen.getByRole('heading', {name: 'Public management ratings'})).toBeInTheDocument()
  expect(screen.getAllByRole('link', {name: 'Recorded Franchise'})[0]).toHaveAttribute('href', '/franchises/1')
  expect(fetcher.mock.calls.some(([url]) => url.includes('/private'))).toBe(false)
})
