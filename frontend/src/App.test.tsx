import { render, screen, fireEvent } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'
import { LeagueProvider } from './hooks/useLeague'
import { Dashboard } from './pages/Dashboard'
import { Players } from './pages/Directories'
import { request } from './api/client'

function renderPage(page: React.ReactNode) {
  const client = new QueryClient({defaultOptions: {queries: {retry: false}}})
  return render(<QueryClientProvider client={client}><MemoryRouter><LeagueProvider>{page}</LeagueProvider></MemoryRouter></QueryClientProvider>)
}

test('renders an empty database and offers league creation', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('[]', {status: 200})))
  renderPage(<Dashboard/>)
  expect(await screen.findByText('Every universe. One league.')).toBeInTheDocument()
  expect(screen.getByRole('button', {name: 'Create league'})).toBeInTheDocument()
  expect(screen.getByText('The ice is open.')).toBeInTheDocument()
})

test('renders a server failure as an actionable error', async () => {
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('network failed')))
  renderPage(<Dashboard/>)
  expect(await screen.findByRole('alert')).toHaveTextContent('Cannot reach the league server')
})

test('API client preserves structured validation errors', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({error: {message: 'Check fields', details: [{field: 'body.overall_rating', message: 'Must be at most 99'}]}}), {status: 422})))
  await expect(request('/players')).rejects.toThrow('body.overall_rating: Must be at most 99')
})

test('directory searches real records without invented statistics', async () => {
  const player = {id: 1, name: 'Test Character', character_universe: 'Test Universe', primary_position: 'C', overall_rating: 76, potential_rating: 82, current_franchise_name: null, league_experience: 0, career_status: 'active'}
  vi.stubGlobal('fetch', vi.fn().mockImplementation((url: string) => Promise.resolve(new Response(JSON.stringify(url.includes('/players') ? [player] : []), {status: 200}))))
  renderPage(<Players/>)
  expect(await screen.findByText('Test Character')).toBeInTheDocument()
  fireEvent.change(screen.getByRole('textbox', {name: 'Search players'}), {target: {value: 'no match'}})
  expect(screen.getByText('No players match your filters.')).toBeInTheDocument()
})
