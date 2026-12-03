import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { managementAPI } from '../api/management'
import type { AIContent, AIFoundingFranchise } from '../types/management'

type ProposedPlayer = AIFoundingFranchise['players'][number]
type Position = ProposedPlayer['primary_position']
const positions: Position[] = ['C', 'LW', 'RW', 'LD', 'RD', 'G']
const slots: ProposedPlayer['assigned_position'][] = [...positions, 'B1', 'B2', 'B3']
const goalieAttributes = ['reflexes', 'positioning', 'glove', 'blocking', 'rebound_control', 'movement', 'hockey_iq', 'stamina']
const label = (value: string) => value.replaceAll('_', ' ').replace(/\b\w/g, letter => letter.toUpperCase())

interface Props {
  leagueId: number; usageId: number; pack: AIFoundingFranchise; teamName: string
  aiConfigured: boolean; disabled: boolean
  onSaved: (receipt: {usage_id: number; content: AIContent}) => void
  onBusyChange: (busy: boolean) => void
  onDirtyChange?: (dirty: boolean) => void
}

export function FoundingPackageReview({leagueId, usageId, pack, teamName, aiConfigured, disabled, onSaved, onBusyChange, onDirtyChange}: Props) {
  const [draft, setDraft] = useState<AIFoundingFranchise>(() => structuredClone(pack))
  const [json, setJson] = useState(JSON.stringify(pack, null, 2))
  const [notes, setNotes] = useState('')
  const original = JSON.stringify(pack, null, 2)
  const dirty = json !== original
  const update = (next: AIFoundingFranchise) => {setDraft(next); const text = JSON.stringify(next, null, 2); setJson(text); onDirtyChange?.(text !== original)}
  const playerChange = (index: number, changes: Partial<ProposedPlayer>) => update({...draft, players: draft.players.map((player, current) => current === index ? {...player, ...changes} : player)})
  const positionChange = (index: number, position: Position) => {
    const player = draft.players[index]
    playerChange(index, {primary_position: position, secondary_positions: player.secondary_positions.filter(item => item !== position), goalie_attributes: position === 'G' ? goalieAttributes.map(attribute => ({attribute, value: player.goalie_attributes.find(item => item.attribute === attribute)?.value ?? player.overall_rating})) : []})
  }
  const coverage = positions.filter(position => {
    const assigned = draft.players.filter(player => player.assigned_position === position)
    return assigned.length === 1 && [assigned[0].primary_position, ...assigned[0].secondary_positions].includes(position) && (position !== 'G' || assigned[0].goalie_attributes.length === 8)
  }).length
  const ratings = draft.players.map(player => player.overall_rating)
  const mean = ratings.length ? (ratings.reduce((total, rating) => total + rating, 0) / ratings.length).toFixed(1) : '—'
  const save = useMutation({mutationFn: async (regenerate: boolean) => {
    let replacement: AIFoundingFranchise
    if (regenerate) {
      const generated = await managementAPI.aiGenerate(leagueId, 'founding_rosters', pack.franchise_id, 'Regenerate this founding franchise only. Preserve its approved universe, six eligible starters and three bench players, and propose an eligible supporting-character GM.')
      const candidate = generated.content.founding_rosters?.find(item => item.franchise_id === pack.franchise_id)
      if (!candidate) throw new Error('The provider did not return a package for this franchise. The current draft is preserved.')
      replacement = candidate
    } else {
      replacement = JSON.parse(json) as AIFoundingFranchise
      if (replacement.franchise_id !== pack.franchise_id) throw new Error('Keep the franchise ID unchanged when correcting this package.')
    }
    return managementAPI.correctFoundingPackage(leagueId, usageId, replacement, notes.trim() || 'Commissioner requested a new proposal for this founding franchise.')
  }, onMutate: () => onBusyChange(true), onSuccess: receipt => onSaved(receipt), onSettled: () => onBusyChange(false)})
  return <article className="prospect-card">
    <h3>{teamName}</h3><p><strong>GM: {draft.general_manager.character_name}</strong> · {draft.general_manager.archetype}</p><p className="review-rationale">{draft.general_manager.rationale}</p>
    <p aria-live="polite">{draft.players.length}/9 players · {coverage}/6 eligible starting slots · Average OVR {mean}{ratings.length ? ` · Range ${Math.min(...ratings)}–${Math.max(...ratings)} · ${ratings.filter(rating => rating >= 90).length} rated 90+` : ''}</p>
    <details><summary>Review and edit this franchise</summary>
      <fieldset style={{minWidth: 0}} disabled={disabled || save.isPending}><legend>Players</legend>
        {draft.players.map((player, index) => <details key={index}><summary>{player.assigned_position} · {player.name} · {player.overall_rating} OVR / {player.potential_rating} POT</summary>
          <p className="muted">Universe: {player.character_universe}</p>
          <div className="management-form">
            <label>Character name<input aria-label={`Player ${index + 1} name`} maxLength={120} value={player.name} onChange={event => playerChange(index, {name: event.target.value})}/></label>
            <label>Primary position<select aria-label={`Player ${index + 1} primary position`} value={player.primary_position} onChange={event => positionChange(index, event.target.value as Position)}>{positions.map(position => <option key={position}>{position}</option>)}</select></label>
            <label>Lineup slot<select aria-label={`Player ${index + 1} lineup slot`} value={player.assigned_position} onChange={event => playerChange(index, {assigned_position: event.target.value as ProposedPlayer['assigned_position']})}>{slots.map(slot => <option key={slot}>{slot}</option>)}</select></label>
            <label>Archetype<input aria-label={`Player ${index + 1} archetype`} maxLength={80} value={player.archetype} onChange={event => playerChange(index, {archetype: event.target.value})}/></label>
            <label>Overall<input aria-label={`Player ${index + 1} overall`} type="number" min={1} max={99} value={player.overall_rating} onChange={event => playerChange(index, {overall_rating: Number(event.target.value)})}/></label>
            <label>Potential<input aria-label={`Player ${index + 1} potential`} type="number" min={1} max={99} value={player.potential_rating} onChange={event => playerChange(index, {potential_rating: Number(event.target.value)})}/></label>
          </div>
          <fieldset><legend>Secondary eligible positions</legend>{positions.filter(position => position !== player.primary_position).map(position => <label className="inline-check" key={position}><input aria-label={`Player ${index + 1} eligible at ${position}`} type="checkbox" checked={player.secondary_positions.includes(position)} onChange={event => playerChange(index, {secondary_positions: event.target.checked ? [...player.secondary_positions, position] : player.secondary_positions.filter(item => item !== position)})}/>{position}</label>)}</fieldset>
          <details><summary>Skater attributes</summary><div className="management-form">{player.attributes.map((attribute, attributeIndex) => <label key={attribute.attribute}>{label(attribute.attribute)}<input aria-label={`Player ${index + 1} ${label(attribute.attribute)}`} type="number" min={1} max={99} value={attribute.value} onChange={event => playerChange(index, {attributes: player.attributes.map((item, current) => current === attributeIndex ? {...item, value: Number(event.target.value)} : item)})}/></label>)}</div></details>
          {player.primary_position === 'G' && <details open><summary>Proposed goalie attributes</summary><p className="muted">{pack.players[index].primary_position !== 'G' ? "When converting a skater, these proposed ratings begin at the player's proposed OVR. Review every goalie attribute before saving." : 'Review all eight proposed goalie attributes before founding approval.'}</p><div className="management-form">{player.goalie_attributes.map((attribute, attributeIndex) => <label key={attribute.attribute}>{label(attribute.attribute)}<input aria-label={`Player ${index + 1} goalie ${label(attribute.attribute)}`} type="number" min={1} max={99} value={attribute.value} onChange={event => playerChange(index, {goalie_attributes: player.goalie_attributes.map((item, current) => current === attributeIndex ? {...item, value: Number(event.target.value)} : item)})}/></label>)}</div></details>}
        </details>)}
      </fieldset>
      <fieldset disabled={disabled || save.isPending}><legend>General manager</legend><p className="muted">Universe: {draft.general_manager.character_universe}</p><div className="management-form"><label>GM name<input maxLength={120} value={draft.general_manager.character_name} onChange={event => update({...draft, general_manager: {...draft.general_manager, character_name: event.target.value}})}/></label><label>GM philosophy<input maxLength={80} value={draft.general_manager.archetype} onChange={event => update({...draft, general_manager: {...draft.general_manager, archetype: event.target.value}})}/></label></div><details><summary>Public GM ratings</summary><div className="management-form">{(Object.keys(draft.general_manager.attributes) as (keyof typeof draft.general_manager.attributes)[]).map(attribute => <label key={attribute}>{label(attribute)}<input aria-label={`GM ${label(attribute)}`} type="number" min={1} max={99} value={draft.general_manager.attributes[attribute]} onChange={event => update({...draft, general_manager: {...draft.general_manager, attributes: {...draft.general_manager.attributes, [attribute]: Number(event.target.value)}}})}/></label>)}</div></details></fieldset>
      <details><summary>Advanced: complete proposal JSON</summary><label>Complete package for {teamName}<textarea aria-label={`Founding package for ${teamName}`} rows={18} spellCheck={false} value={json} onChange={event => {setJson(event.target.value); onDirtyChange?.(event.target.value !== original)}} disabled={disabled || save.isPending}/></label><p className="muted">Advanced JSON edits replace the form proposal when saved. Franchise and universe eligibility remain subject to validation.</p></details>
      <label>Correction notes<input maxLength={500} value={notes} onChange={event => setNotes(event.target.value)} disabled={disabled || save.isPending}/></label><button className="button subtle" disabled={disabled || save.isPending || !notes.trim()} onClick={() => save.mutate(false)}>Save corrected package</button><p className="muted">Saving creates a revised proposal. Review eligible positions, unique identities and the complete lineup before bulk founding approval.</p>
      {dirty && <><p role="status">Unsaved franchise changes. Save or discard them before reviewing another franchise or approving the founding teams.</p><button className="button subtle" disabled={disabled || save.isPending} onClick={() => {setDraft(structuredClone(pack)); setJson(original); onDirtyChange?.(false)}}>Discard unsaved changes</button></>}
    </details>
    <button className="button subtle" disabled={disabled || save.isPending || !aiConfigured} onClick={() => save.mutate(true)}>{save.isPending ? 'Updating package…' : 'Regenerate this franchise with AI'}</button>
    {save.error && <p role="alert" className="form-error">{save.error.message}</p>}
  </article>
}
