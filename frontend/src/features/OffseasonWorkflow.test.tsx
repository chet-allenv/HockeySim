import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'
import { OffseasonWorkflow } from './OffseasonWorkflow'

const playoffs = {id: 11, league_id: 1, season: 1, kind: 'playoffs', status: 'complete', stage: 'complete', stages: ['simulate_playoffs'], completed_stages: 1, total_stages: 1, progress: 100, result: {}, error: null, can_resume: false, can_cancel: false, cancel_requested: false}

function mount(jobs: unknown[], aiConfigured = false) {
  const fetcher = vi.fn((url: string, options?: RequestInit) => Promise.resolve(new Response(JSON.stringify(
    url.endsWith('/ai/status') ? {configured: aiConfigured}
      : url.endsWith('/jobs') ? jobs
      : {...playoffs, id: 12, kind: 'offseason', status: 'queued'},
  ), {status: options?.method === 'POST' ? 202 : 200})))
  vi.stubGlobal('fetch', fetcher)
  render(<QueryClientProvider client={new QueryClient({defaultOptions: {queries: {retry: false}}})}><MemoryRouter><OffseasonWorkflow leagueId={1} season={1} phase="playoffs"/></MemoryRouter></QueryClientProvider>)
  return fetcher
}

test('completed playoffs do not become the current offseason job or disable starting it', async () => {
  const fetcher = mount([playoffs])
  await waitFor(() => expect(fetcher.mock.calls.some(([url]) => url.endsWith('/jobs'))).toBe(true))
  const start = screen.getByRole('button', {name: 'Run coordinated offseason'})
  expect(start).toBeEnabled()
  expect(screen.queryByRole('region', {name: 'Offseason progress'})).not.toBeInTheDocument()
  fireEvent.click(start)
  await waitFor(() => expect(fetcher.mock.calls.some(([url, options]) => url.endsWith('/jobs/offseason') && options?.method === 'POST')).toBe(true))
  const submitted = fetcher.mock.calls.find(([url]) => url.endsWith('/jobs/offseason'))!
  expect(JSON.parse(submitted[1]!.body as string)).toMatchObject({expected_season: 1, generation_mode: 'reviewed', ai_strategy: false})
})

test('mixed job history resumes the saved offseason rather than the playoff receipt', async () => {
  const offseason = {...playoffs, id: 12, kind: 'offseason', status: 'blocked', stage: 'draft', completed_stages: 4, total_stages: 9, stages: ['checkpoint_before', 'open_offseason', 'development', 'draft_generation', 'draft'], error: 'Review eligible draft prospects.', can_resume: true}
  const fetcher = mount([playoffs, offseason])
  expect(await screen.findByText('Review eligible draft prospects.')).toBeInTheDocument()
  expect(screen.getByRole('button', {name: 'Run coordinated offseason'})).toBeDisabled()
  fireEvent.click(screen.getByRole('button', {name: 'Resume saved offseason'}))
  await waitFor(() => expect(fetcher.mock.calls.some(([url, options]) => url.endsWith('/jobs/12/resume') && options?.method === 'POST')).toBe(true))
  expect(fetcher.mock.calls.some(([url]) => url.endsWith('/jobs/11/resume'))).toBe(false)
})

test('AI strategy stays off until the commissioner explicitly checks it before starting', async () => {
  const fetcher = mount([], true)
  const choice = screen.getByRole('checkbox', {name: /Use bounded AI strategy decisions/})
  await waitFor(() => expect(choice).toBeEnabled())
  expect(choice).not.toBeChecked()
  expect(fetcher.mock.calls.some(([, options]) => options?.method === 'POST')).toBe(false)
  fireEvent.click(choice)
  expect(choice).toBeChecked()
  fireEvent.click(screen.getByRole('button', {name: 'Run coordinated offseason'}))
  await waitFor(() => expect(fetcher.mock.calls.some(([url, options]) => url.endsWith('/jobs/offseason') && options?.method === 'POST')).toBe(true))
  const submitted = fetcher.mock.calls.find(([url]) => url.endsWith('/jobs/offseason'))!
  expect(JSON.parse(submitted[1]!.body as string)).toMatchObject({generation_mode: 'reviewed', ai_strategy: true})
})

test('refresh displays saved AI options as immutable without starting more requests', async () => {
  const saved = {...playoffs, id: 12, kind: 'offseason', status: 'blocked', stage: 'draft', can_resume: true, configuration: {seed: 42, generation_mode: 'ai', ai_strategy: true}}
  const fetcher = mount([saved])
  const choice = screen.getByRole('checkbox', {name: /Use bounded AI strategy decisions/})
  await waitFor(() => expect(choice).toBeChecked())
  expect(choice).toBeDisabled()
  expect(screen.getByRole('combobox', {name: 'Prospect source'})).toHaveValue('ai')
  expect(screen.getByRole('combobox', {name: 'Prospect source'})).toBeDisabled()
  expect(fetcher.mock.calls.some(([, options]) => options?.method === 'POST')).toBe(false)
})
