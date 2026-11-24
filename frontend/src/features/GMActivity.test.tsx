import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, vi } from 'vitest'
import { api, APIError } from '../api/client'
import { ActivityFeed } from './ActivityFeed'
import { GMManagement } from './GMManagement'
import type { Activity, Franchise, GM, GMTenure } from '../types'

afterEach(() => vi.restoreAllMocks())

function renderFeature(element: React.ReactNode) {
  const cache = new QueryClient({defaultOptions: {queries: {retry: false}, mutations: {retry: false}}})
  return render(<QueryClientProvider client={cache}><MemoryRouter>{element}</MemoryRouter></QueryClientProvider>)
}

const team: Franchise = {id: 1, league_id: 1, name: 'Test Franchise', abbreviation: 'TST', conference: 'East', character_universe: 'Tests', description: '', primary_color: '#173B45', secondary_color: '#E5B65A', founding_season: 1, active: true, roster_count: 0, general_manager_id: 1, general_manager_name: 'Current GM'}
const tenure: GMTenure = {id: 7, gm_id: 1, franchise_id: 1, started_season: 1, ended_season: null, started_at: '2026-11-23T12:00:00', ended_at: null, end_reason: null, record_source: 'commissioner'}
const managers: GM[] = [1, 2].map(id => ({id, character_name: id === 1 ? 'Current GM' : 'Next GM', character_universe: 'Tests', current_franchise_id: id === 1 ? 1 : null, former_player_id: null, executive_experience: 0, archetype: 'Patient', job_status: id === 1 ? 'active' : 'unassigned', attributes: {trading: 75, drafting: 75, player_development: 75, negotiation: 75, analytics: 75, leadership: 75, risk_management: 75}}))

function mockAppointments() {
  vi.spyOn(api, 'gmHistory').mockResolvedValue([tenure])
  vi.spyOn(api, 'gms').mockResolvedValue(managers)
  vi.spyOn(api, 'rosterHistory').mockResolvedValue([])
}

test('renders persisted commissioner activity with links to the affected records', async () => {
  const event: Activity = {id: 4, league_id: 1, franchise_id: 1, player_id: 3, gm_id: null, season: 1, event_type: 'roster_assigned', summary: 'Test Player joined Test Franchise at C.', created_at: '2026-11-23T12:00:00'}
  const activity = vi.spyOn(api, 'activity').mockResolvedValue([event])
  renderFeature(<ActivityFeed scope="leagues" id={1}/>)
  expect(await screen.findByText(event.summary)).toBeInTheDocument()
  expect(screen.getByRole('link', {name: 'View player'})).toHaveAttribute('href', '/players/3')
  expect(activity).toHaveBeenCalledWith('leagues', 1, 0, 5)
})

test('activity error is actionable instead of showing invented events', async () => {
  vi.spyOn(api, 'activity').mockRejectedValue(new APIError('Database unavailable.', 503))
  renderFeature(<ActivityFeed scope="leagues" id={1}/>)
  expect(await screen.findByRole('alert')).toHaveTextContent('Database unavailable')
})

test('replacement submits the observed tenure ID with the selected candidate', async () => {
  mockAppointments()
  const appoint = vi.spyOn(api, 'appointGM').mockResolvedValue({tenure: {...tenure, id: 8, gm_id: 2}, changed: true})
  renderFeature(<GMManagement team={team} canEdit/>)
  fireEvent.change(await screen.findByRole('combobox', {name: 'Eligible unassigned GM'}), {target: {value: '2'}})
  fireEvent.click(screen.getByRole('button', {name: 'Replace GM'}))
  await waitFor(() => expect(appoint).toHaveBeenCalledWith(1, {gm_id: 2, expected_tenure_id: 7}))
})

test('dismissal requires review and preserves the stale appointment error', async () => {
  mockAppointments()
  const appoint = vi.spyOn(api, 'appointGM').mockRejectedValue(new APIError('GM appointment changed since it was loaded.', 409))
  renderFeature(<GMManagement team={team} canEdit/>)
  fireEvent.click(await screen.findByRole('button', {name: 'Review dismissal'}))
  expect(appoint).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button', {name: 'Confirm dismissal'}))
  expect(await screen.findByRole('alert')).toHaveTextContent('GM appointment changed since it was loaded')
  expect(appoint).toHaveBeenCalledWith(1, {gm_id: null, expected_tenure_id: 7})
})
