import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, test, vi } from 'vitest'
import { LeagueProvider } from '../hooks/useLeague'
import { Newsroom } from './Newsroom'

afterEach(() => vi.unstubAllGlobals())

test('keeps recorded results available when commentary fails and can retry', async () => {
  const league = {id: 1, name: 'Test league', current_season: 2, current_phase: 'setup'}
  const story = {
    id: 2, season: 1, title: 'Season 1 playoffs', body: 'Recorded results.',
    source: 'Recorded league events', source_game_ids: [], references: {},
    recap: {phase: 'playoffs', status: 'failed', tables: [{title: 'Final', columns: ['Winner'], rows: [['Bludgers']]}]},
  }
  const fetcher = vi.fn((input: string, options?: RequestInit) => {
    const payload = options?.method === 'POST' ? story.recap
      : input.includes('/stories?') ? [story]
      : input.includes('/leagues?') ? [league] : []
    return Promise.resolve(new Response(JSON.stringify(payload)))
  })
  vi.stubGlobal('fetch', fetcher)
  const client = new QueryClient({defaultOptions: {queries: {retry: false}}})
  render(<QueryClientProvider client={client}><MemoryRouter><LeagueProvider><Newsroom/></LeagueProvider></MemoryRouter></QueryClientProvider>)

  const headlines = (await screen.findByRole('heading', {name: 'Headlines'})).closest('section')!
  const reader = within(headlines)
  fireEvent.click(reader.getByText('Read recap and results'))
  fireEvent.click(reader.getByText('Final'))
  expect(reader.getByText('Bludgers')).toBeVisible()
  fireEvent.click(reader.getByRole('button', {name: 'Retry commentary'}))
  await waitFor(() => expect(fetcher.mock.calls.some(([url, options]) =>
    url.endsWith('/stories/2/recap') && options?.method === 'POST')).toBe(true))
})
