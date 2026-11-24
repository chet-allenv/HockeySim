import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, vi } from 'vitest'
import { api, APIError } from '../api/client'
import { LineupEditor } from './RosterManagement'
import type { Franchise, Membership, Player } from '../types'

afterEach(() => vi.restoreAllMocks())

const team: Franchise = {id: 1, league_id: 1, name: 'Test Team', abbreviation: 'TST', conference: 'East', character_universe: 'Tests', description: '', primary_color: '#173B45', secondary_color: '#E5B65A', founding_season: 1, active: true, roster_count: 2, general_manager_id: null, general_manager_name: null}
const players: Player[] = [1, 2].map(id => ({id, name: `Player ${id}`, character_universe: 'Tests', primary_position: 'C', secondary_positions: [], archetype: 'Balanced', overall_rating: 75, potential_rating: 80, league_experience: 0, career_status: 'active', morale: 50, consistency: 50, injury_proneness: 50, attributes: [], goalie_attributes: [], current_franchise_id: 1, current_franchise_name: 'Test Team', created_at: '2026-11-23T00:00:00Z'}))
const memberships: Membership[] = [
  {id: 11, player_id: 1, franchise_id: 1, season: 1, assigned_position: 'C', start_date: '2026-11-23', end_date: null, roster_status: 'active'},
  {id: 12, player_id: 2, franchise_id: 1, season: 1, assigned_position: 'B1', start_date: '2026-11-23', end_date: null, roster_status: 'active'},
]

function editor(close = vi.fn()) {
  const cache = new QueryClient({defaultOptions: {mutations: {retry: false}}})
  render(<QueryClientProvider client={cache}><MemoryRouter><LineupEditor team={team} roster={memberships} players={players} close={close}/></MemoryRouter></QueryClientProvider>)
  return close
}

test('saves both sides of a starting/bench swap with original membership IDs', async () => {
  const update = vi.spyOn(api, 'updateLineup').mockResolvedValue([])
  const close = editor()
  fireEvent.change(screen.getByRole('combobox', {name: 'Position for Player 1'}), {target: {value: 'B1'}})
  expect(screen.getByRole('button', {name: 'Save lineup'})).toBeDisabled()
  expect(screen.getByRole('alert')).toHaveTextContent('Each slot can hold only one player')
  fireEvent.change(screen.getByRole('combobox', {name: 'Position for Player 2'}), {target: {value: 'C'}})
  fireEvent.click(screen.getByRole('button', {name: 'Save lineup'}))
  await waitFor(() => expect(close).toHaveBeenCalledOnce())
  expect(update).toHaveBeenCalledWith(1, [
    {player_id: 1, membership_id: 11, assigned_position: 'B1'},
    {player_id: 2, membership_id: 12, assigned_position: 'C'},
  ])
})

test('keeps the editor open and explains a stale roster conflict', async () => {
  vi.spyOn(api, 'updateLineup').mockRejectedValue(new APIError('Roster changed since it was loaded.', 409))
  const close = editor()
  fireEvent.click(screen.getByRole('button', {name: 'Save lineup'}))
  expect(await screen.findByRole('alert')).toHaveTextContent('Roster changed since it was loaded')
  expect(close).not.toHaveBeenCalled()
})
