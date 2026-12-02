import { fireEvent, render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { vi } from 'vitest'
import { LeagueProvider } from '../hooks/useLeague'
import { AIStudio } from './AIStudio'
import { Rules } from './Rules'
import { Season } from './Season'
import { Game } from './Game'

const league = {id: 1, name: 'Test League', current_season: 1, current_phase: 'setup'}
function mockAPI(extra: (url: string, options?: RequestInit) => unknown = () => undefined) {
  const fetcher = vi.fn((url: string, options?: RequestInit) => {
    const value = extra(url, options) ?? (url.includes('/leagues?') ? [league] : [])
    return Promise.resolve(new Response(JSON.stringify(value), {status: 200}))
  })
  vi.stubGlobal('fetch', fetcher)
  return fetcher
}
function page(content: React.ReactNode, path = '/') {
  return render(<QueryClientProvider client={new QueryClient({defaultOptions: {queries: {retry: false}}})}><MemoryRouter initialEntries={[path]}><LeagueProvider><Routes><Route path="*" element={content}/><Route path="/games/:id" element={<Game/>}/></Routes></LeagueProvider></MemoryRouter></QueryClientProvider>)
}

test('unconfigured AI disables generation and never creates a request on page load', async () => {
  const fetcher = mockAPI(url => url.endsWith('/ai/status') ? {
    configured: false,
    provider: 'none',
    chatgpt: {session: {status: 'unavailable', sharing: false}, models: []},
    model: null,
    daily_calls: 0,
    daily_call_limit: 1000,
    reserved_tokens_today: 0,
    daily_token_budget: 10000000,
    note: 'AI is not configured.',
  } : undefined)
  page(<AIStudio/>)
  expect(await screen.findByText('AI is unconfigured')).toBeInTheDocument()
  expect(screen.getByRole('button', {name: 'Generate draft'})).toBeDisabled()
  expect(fetcher.mock.calls.every(([, options]) => !options?.method || options.method === 'GET')).toBe(true)
})

test('rules approval requires every review checkbox and a successful saved calibration', async () => {
  const rule = {id: 1, version: 1, status: 'proposed', fingerprint: 'abc123', proposal: {}, calibration_report: {valid: true}}
  mockAPI(url => url.endsWith('/rules/proposed-defaults') ? {proposal: {}, notes: ['Proposed rules require review.']} : url.endsWith('/rules') ? [rule] : undefined)
  page(<Rules/>)
  const approve = await screen.findByRole('button', {name: 'Approve saved rules and setup review'})
  expect(approve).toBeDisabled()
  const checks = screen.getAllByRole('checkbox')
  checks.slice(0, 3).forEach(check => fireEvent.click(check))
  expect(approve).toBeDisabled()
  fireEvent.click(checks[3])
  expect(approve).toBeEnabled()
  fireEvent.change(screen.getByRole('textbox', {name: /Rules proposal JSON/}), {target: {value: '{"changed":true}'}})
  expect(approve).toBeDisabled()
})

test('season centre presents separate explicit phase controls without advancing on load', async () => {
  const fetcher = mockAPI(url => url.endsWith('/validation') ? {ready: true} : undefined)
  page(<Season/>)
  expect(await screen.findByText('The season is waiting.')).toBeInTheDocument()
  expect(screen.getByRole('button', {name: 'Run / resume regular season'})).toBeEnabled()
  expect(screen.getByRole('button', {name: 'Run / resume playoffs'})).toBeDisabled()
  expect(fetcher.mock.calls.every(([, options]) => !options?.method || options.method === 'GET')).toBe(true)
})

test('scheduled game shows no invented score and offers no replay', async () => {
  mockAPI(url => url.includes('/games/4/events') ? {id: 4, home_id: 1, away_id: 2, competition: 'regular', game_number: 1, random_seed: 42, status: 'scheduled', events: []} : undefined)
  page(<Game/>, '/games/4')
  expect(await screen.findByText('This game has not been played.')).toBeInTheDocument()
  expect(screen.queryByRole('button', {name: 'Verify replay'})).not.toBeInTheDocument()
})
