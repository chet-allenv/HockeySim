import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { vi } from 'vitest'
import { FoundingPackageReview } from './FoundingPackageReview'
import type { AIFoundingFranchise } from '../types/management'

const pack: AIFoundingFranchise = {franchise_id: 7, general_manager: {character_name: 'Test GM', character_universe: 'Tests', archetype: 'Patient', attributes: {trading: 70, drafting: 70, player_development: 70, negotiation: 70, analytics: 70, leadership: 70, risk_management: 70}, rationale: 'A patient builder.'}, players: []}
function editor(proposal = pack, onDirtyChange = vi.fn()) {
  const saved = vi.fn()
  render(<QueryClientProvider client={new QueryClient({defaultOptions: {mutations: {retry: false}}})}><FoundingPackageReview leagueId={1} usageId={4} pack={proposal} teamName="Test Club" aiConfigured={false} disabled={false} onSaved={saved} onBusyChange={vi.fn()} onDirtyChange={onDirtyChange}/></QueryClientProvider>)
  return saved
}

test('invalid edited JSON preserves the draft and never sends a correction', async () => {
  const fetcher = vi.fn()
  vi.stubGlobal('fetch', fetcher)
  editor()
  fireEvent.change(screen.getByLabelText('Founding package for Test Club'), {target: {value: '{'}})
  fireEvent.change(screen.getByLabelText('Correction notes'), {target: {value: 'Adjust the lineup.'}})
  fireEvent.click(screen.getByRole('button', {name: 'Save corrected package'}))
  expect(await screen.findByRole('alert')).toBeInTheDocument()
  expect(fetcher).not.toHaveBeenCalled()
})

function completePackage(): AIFoundingFranchise {
  const slots = ['C', 'LW', 'RW', 'LD', 'RD', 'G', 'B1', 'B2', 'B3'] as const
  return {...pack, players: slots.map((slot, index) => ({name: `Review Player ${index}`, character_universe: 'Tests', primary_position: slot.startsWith('B') ? 'C' : slot as 'C' | 'LW' | 'RW' | 'LD' | 'RD' | 'G', assigned_position: slot, secondary_positions: [], archetype: 'Balanced', overall_rating: 75, potential_rating: 84, rationale: 'Theme-eligible character.', attributes: ['skating', 'shooting', 'passing', 'defense', 'physicality', 'hockey_iq', 'stamina', 'discipline'].map(attribute => ({attribute, value: 75})), goalie_attributes: slot === 'G' ? ['reflexes', 'positioning', 'glove', 'blocking', 'rebound_control', 'movement', 'hockey_iq', 'stamina'].map(attribute => ({attribute, value: 75})) : []}))}
}

test('structured player and GM edits save the same typed package without changing universe identity', async () => {
  const receipt = {usage_id: 12, status: 'draft', content: {founding_rosters: []}}
  const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify(receipt), {status: 200}))
  vi.stubGlobal('fetch', fetcher)
  editor(completePackage())
  expect(screen.getByText(/9\/9 players · 6\/6 eligible starting slots · Average OVR 75.0/)).toBeInTheDocument()
  fireEvent.change(screen.getByLabelText('Player 1 name'), {target: {value: 'Corrected character'}})
  fireEvent.change(screen.getByLabelText('Player 1 potential'), {target: {value: '88'}})
  fireEvent.change(screen.getByLabelText('Player 1 Shooting'), {target: {value: '82'}})
  fireEvent.change(screen.getByLabelText('GM name'), {target: {value: 'Corrected executive'}})
  fireEvent.change(screen.getByLabelText('GM philosophy'), {target: {value: 'Defense-first'}})
  fireEvent.change(screen.getByLabelText('GM Drafting'), {target: {value: '86'}})
  fireEvent.change(screen.getByLabelText('Correction notes'), {target: {value: 'Reviewed character and GM ratings.'}})
  fireEvent.click(screen.getByRole('button', {name: 'Save corrected package'}))
  await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(1))
  const submitted = JSON.parse(fetcher.mock.calls[0][1].body).package
  expect(submitted.franchise_id).toBe(7)
  expect(submitted.players[0].name).toBe('Corrected character')
  expect(submitted.players[0].potential_rating).toBe(88)
  expect(submitted.players[0].attributes.find((item: {attribute: string}) => item.attribute === 'shooting').value).toBe(82)
  expect(submitted.players[0].character_universe).toBe('Tests')
  expect(submitted.general_manager.character_name).toBe('Corrected executive')
  expect(submitted.general_manager.archetype).toBe('Defense-first')
  expect(submitted.general_manager.attributes.drafting).toBe(86)
})

test('goalie conversion provides eight reviewable proposed ratings and reveals coverage gaps', () => {
  editor(completePackage())
  fireEvent.change(screen.getByLabelText('Player 1 primary position'), {target: {value: 'G'}})
  expect(screen.getByLabelText('Player 1 goalie Reflexes')).toHaveValue(75)
  expect(screen.getByText(/When converting a skater/)).toBeInTheDocument()
  expect(screen.getByText(/5\/6 eligible starting slots/)).toBeInTheDocument()
  fireEvent.change(screen.getByLabelText('Player 1 goalie Reflexes'), {target: {value: '81'}})
  fireEvent.click(screen.getByLabelText('Player 1 eligible at C'))
  expect(screen.getByLabelText('Player 1 eligible at C')).toBeChecked()
  fireEvent.change(screen.getByLabelText('Player 1 primary position'), {target: {value: 'C'}})
  expect(screen.queryByLabelText('Player 1 goalie Reflexes')).not.toBeInTheDocument()
})

test('discard restores the saved proposal and clears dirty state without a network request', () => {
  const fetcher = vi.fn()
  vi.stubGlobal('fetch', fetcher)
  const changed = vi.fn()
  editor(completePackage(), changed)
  fireEvent.change(screen.getByLabelText('Player 1 name'), {target: {value: 'Unsaved character'}})
  expect(changed).toHaveBeenLastCalledWith(true)
  expect(screen.getByText(/Unsaved franchise changes/)).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', {name: 'Discard unsaved changes'}))
  expect(screen.getByLabelText('Player 1 name')).toHaveValue('Review Player 0')
  expect(changed).toHaveBeenLastCalledWith(false)
  expect(fetcher).not.toHaveBeenCalled()
})

test('a saved correction selects the new review receipt for bulk approval', async () => {
  const receipt = {usage_id: 12, status: 'draft', content: {title: 'Corrected teams', body: '', facts: [], source_game_ids: [], proposed_characters: [], founding_rosters: [pack]}}
  const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify(receipt), {status: 200}))
  vi.stubGlobal('fetch', fetcher)
  const saved = editor()
  fireEvent.change(screen.getByLabelText('Correction notes'), {target: {value: 'Commissioner checked the positions.'}})
  fireEvent.click(screen.getByRole('button', {name: 'Save corrected package'}))
  await waitFor(() => expect(saved).toHaveBeenCalledWith(receipt))
  expect(fetcher.mock.calls[0][0]).toContain('/ai/requests/4/correct-founding-package')
  const body = JSON.parse(fetcher.mock.calls[0][1].body)
  expect(body.package.franchise_id).toBe(7)
  expect(body.notes).toBe('Commissioner checked the positions.')
  expect(screen.getByRole('button', {name: 'Regenerate this franchise with AI'})).toBeDisabled()
})
