import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { managementAPI } from '../api/management'
import { Empty, Panel, State } from '../components/ui'
import { Pagination } from '../components/Pagination'
import type { Franchise, LineupEntry, Membership, Player, Slot } from '../types'

const slots: Slot[] = ['C', 'LW', 'RW', 'LD', 'RD', 'G', 'B1', 'B2', 'B3']
const eligibleSlots = (player?: Player) => slots.filter(slot => slot.startsWith('B') || slot === player?.primary_position || player?.secondary_positions.includes(slot as Player['primary_position']))

export function LineupEditor({team, roster, players, close}: {team: Franchise; roster: Membership[]; players: Player[]; close: () => void}) {
  const cache = useQueryClient()
  const [entries, setEntries] = useState<LineupEntry[]>(() => roster.map(m => ({player_id: m.player_id, membership_id: m.id, assigned_position: m.assigned_position})))
  const plan = useMutation({mutationFn: () => managementAPI.gmLineup(team.id), onSuccess: result => {if (result.assignments.length === roster.length) setEntries(result.assignments)}})
  const mutation = useMutation({mutationFn: () => api.updateLineup(team.id, entries), onSuccess: async () => {await cache.invalidateQueries(); close()}, onError: async () => {await cache.invalidateQueries()}})
  const duplicate = new Set(entries.map(e => e.assigned_position)).size !== entries.length
  const submit = (event: FormEvent) => {event.preventDefault(); mutation.mutate()}
  return <form className="roster-editor" onSubmit={submit}>
    <p className="muted">Choose a slot for every active player. Starting and bench players can swap places in one save.</p>
    <button type="button" className="button subtle" disabled={plan.isPending || mutation.isPending} onClick={() => plan.mutate()}>Ask the GM for a lineup plan</button>
    {plan.data && <p className="review-rationale">{plan.data.rationale} Save the lineup to apply a complete recommendation.</p>}
    {plan.error && <p role="alert" className="form-error">{plan.error.message}</p>}
    {entries.map(entry => {const player = players.find(p => p.id === entry.player_id); return <label className="lineup-control" key={entry.player_id}><Link to={`/players/${entry.player_id}`}>{player?.name ?? `Player ${entry.player_id}`}</Link><select aria-label={`Position for ${player?.name ?? entry.player_id}`} value={entry.assigned_position} disabled={mutation.isPending} onChange={e => setEntries(entries.map(item => item.player_id === entry.player_id ? {...item, assigned_position: e.target.value as Slot} : item))}>{eligibleSlots(player).map(slot => <option key={slot}>{slot}</option>)}</select></label>})}
    {duplicate && <p role="alert" className="form-error">Each slot can hold only one player. Finish both sides of a swap before saving.</p>}
    {mutation.error && <p role="alert" className="form-error">{mutation.error.message} Cancel and reopen the editor to load the latest roster.</p>}
    <div className="roster-actions"><button type="button" className="button subtle" disabled={mutation.isPending} onClick={close}>Cancel</button><button type="submit" className="button primary" disabled={duplicate || mutation.isPending}>{mutation.isPending ? 'Saving…' : 'Save lineup'}</button></div>
  </form>
}

export function FoundingAssignment({team, players}: {team: Franchise; players: Player[]}) {
  const cache = useQueryClient()
  const [playerId, setPlayerId] = useState('')
  const [slot, setSlot] = useState<Slot>('B1')
  const [playerSearch, setPlayerSearch] = useState('')
  const [playerPosition, setPlayerPosition] = useState('')
  const candidates = players.filter(p => p.career_status === 'active' && !p.current_franchise_id && p.character_universe.toLowerCase() === team.character_universe.toLowerCase())
  const visibleCandidates = candidates.filter(player => player.name.toLowerCase().includes(playerSearch.toLowerCase()) && (!playerPosition || player.primary_position === playerPosition)).slice(0, 10)
  const player = candidates.find(p => p.id === Number(playerId))
  const mutation = useMutation({
    mutationFn: () => api.assignPlayer(Number(playerId), {expected_membership_id: null, franchise_id: team.id, assigned_position: slot}),
    onSuccess: async () => {setPlayerId(''); await cache.invalidateQueries()},
  })
  const occupied = team.roster_count >= 9
  return <form className="founding-assignment" onSubmit={event => {event.preventDefault(); mutation.mutate()}}>
    <label>Find player<input aria-label="Search unassigned founding players" value={playerSearch} onChange={event => {setPlayerSearch(event.target.value); setPlayerId('')}} placeholder="Search player name"/></label><label>Position<select aria-label="Filter unassigned founding players by position" value={playerPosition} onChange={event => {setPlayerPosition(event.target.value); setPlayerId('')}}><option value="">All positions</option>{['C', 'LW', 'RW', 'LD', 'RD', 'G'].map(position => <option key={position}>{position}</option>)}</select></label><label>Unassigned founding player<select aria-label="Unassigned founding player" required value={playerId} disabled={mutation.isPending || occupied} onChange={event => {setPlayerId(event.target.value); setSlot('B1'); mutation.reset()}}><option value="">{occupied ? 'Roster is full' : 'Choose a player'}</option>{visibleCandidates.map(p => <option key={p.id} value={p.id}>{p.name} · {p.primary_position}</option>)}</select><small className="muted">Showing up to 10 matches from {candidates.length} eligible players.</small></label>
    <label>Roster slot<select aria-label="New player roster slot" value={slot} disabled={mutation.isPending || occupied} onChange={event => setSlot(event.target.value as Slot)}>{eligibleSlots(player).map(position => <option key={position}>{position}</option>)}</select></label>
    <button className="button primary" type="submit" disabled={!playerId || occupied || mutation.isPending}>{mutation.isPending ? 'Assigning…' : 'Assign player'}</button>
    {mutation.error && <p role="alert" className="form-error">{mutation.error.message}</p>}
    {!candidates.length && !occupied && <p className="muted">Create an unassigned player from this franchise's universe to add them here.</p>}
  </form>
}

export function MembershipHistory({kind, id, players}: {kind: 'franchises' | 'players'; id: string; players?: Player[]}) {
  const [search, setSearch] = useState('')
  const [position, setPosition] = useState('')
  const [historySeason, setHistorySeason] = useState('')
  const [offset, setOffset] = useState(0)
  const history = useQuery({queryKey: ['roster-history', kind, id], queryFn: () => api.rosterHistory(kind, id)})
  const teams = useQuery({queryKey: ['all-franchises'], queryFn: () => api.franchises()})
  const allDisplayRows: (Membership & {seasons: number[]})[] = (() => {
    const entries = history.data ?? []
    if (kind === 'players') return [...entries].reverse().map(entry => ({...entry, seasons: [entry.season]}))
    const byPlayer = new Map<number, Membership[]>()
    for (const entry of entries) byPlayer.set(entry.player_id, [...(byPlayer.get(entry.player_id) ?? []), entry])
    return [...byPlayer.values()].map(playerEntries => {
      const latest = [...playerEntries].sort((a, b) => b.season - a.season || b.id - a.id)[0]
      return {...latest, seasons: [...new Set(playerEntries.map(entry => entry.season))].sort((a, b) => a - b)}
    }).sort((a, b) => b.season - a.season || b.id - a.id)
  })()
  const filteredRows = allDisplayRows.filter(entry => {
    const player = players?.find(item => item.id === entry.player_id)
    const team = teams.data?.find(item => item.id === entry.franchise_id)
    const searchable = kind === 'franchises' ? `${player?.name ?? ''} ${player?.character_universe ?? ''}` : `${team?.name ?? ''} ${team?.abbreviation ?? ''}`
    return searchable.toLowerCase().includes(search.toLowerCase())
      && (!position || entry.assigned_position === position)
      && (!historySeason || entry.seasons.includes(Number(historySeason)))
  })
  const displayRows = filteredRows.slice(offset, offset + 10)
  return <Panel title="Roster history" label="PRESERVED AFFILIATIONS"><State loading={history.isPending || teams.isPending} error={history.error || teams.error}>
    <div className="roster-browser-controls"><label>{kind === 'franchises' ? 'Find player' : 'Find franchise'}<input aria-label="Filter roster history" value={search} onChange={event => {setSearch(event.target.value); setOffset(0)}} placeholder={kind === 'franchises' ? 'Search player' : 'Search franchise'}/></label><label>Position<select aria-label="Filter roster history by position" value={position} onChange={event => {setPosition(event.target.value); setOffset(0)}}><option value="">All positions</option>{['C', 'LW', 'RW', 'LD', 'RD', 'G', 'B1', 'B2', 'B3'].map(slot => <option key={slot}>{slot}</option>)}</select></label><label>Season<select aria-label="Filter roster history by season" value={historySeason} onChange={event => {setHistorySeason(event.target.value); setOffset(0)}}><option value="">All seasons</option>{[...new Set(allDisplayRows.flatMap(entry => entry.seasons))].sort((a, b) => b - a).map(season => <option key={season}>{season}</option>)}</select></label><span className="muted">{filteredRows.length} entries · 10 per page</span></div>
    {displayRows.length ? <div className="table-wrap"><table><thead><tr>{kind === 'franchises' && <th>Player</th>}<th>Franchise</th><th>Seasons</th><th>Slot</th><th>From</th><th>Through</th></tr></thead><tbody>{displayRows.map(m => <tr key={kind === 'franchises' ? m.player_id : m.id}>{kind === 'franchises' && <td><Link to={`/players/${m.player_id}`}>{players?.find(p => p.id === m.player_id)?.name ?? `Player ${m.player_id}`}</Link></td>}<td><Link to={`/franchises/${m.franchise_id}`}>{teams.data?.find(t => t.id === m.franchise_id)?.name ?? `Franchise ${m.franchise_id}`}</Link></td><td>{m.seasons.join(', ')}</td><td>{m.assigned_position}</td><td>{m.start_date}</td><td>{m.end_date ?? 'Current'}</td></tr>)}</tbody></table></div> : <Empty title="No roster assignments match these filters.">Try a different player name or position.</Empty>}
    <Pagination offset={offset} count={filteredRows.length - offset} pageSize={10} label="Roster history pages" onChange={setOffset}/>
  </State></Panel>
}

export function PlayerRosterControls({player}: {player: Player}) {
  const cache = useQueryClient()
  const history = useQuery({queryKey: ['roster-history', 'players', String(player.id)], queryFn: () => api.rosterHistory('players', String(player.id))})
  const teams = useQuery({queryKey: ['all-franchises'], queryFn: () => api.franchises()})
  const leagues = useQuery({queryKey: ['leagues'], queryFn: api.leagues})
  const [target, setTarget] = useState('')
  const [slot, setSlot] = useState<Slot>('B1')
  const [retiring, setRetiring] = useState(false)
  const current = history.data?.find(m => !m.end_date)
  const previousLeagueIds = new Set(history.data?.map(m => teams.data?.find(t => t.id === m.franchise_id)?.league_id).filter(id => id !== undefined))
  const currentTeam = teams.data?.find(t => t.id === current?.franchise_id)
  const sourceSetup = !currentTeam || leagues.data?.find(l => l.id === currentTeam.league_id)?.current_phase === 'setup'
  const candidates = teams.data?.filter(t => t.active && leagues.data?.find(l => l.id === t.league_id)?.current_phase === 'setup' && t.character_universe.toLowerCase() === player.character_universe.toLowerCase() && (!previousLeagueIds.size || previousLeagueIds.has(t.league_id))) ?? []
  const assign = useMutation({mutationFn: () => api.assignPlayer(player.id, {expected_membership_id: current?.id ?? null, franchise_id: target ? Number(target) : null, assigned_position: target ? slot : null}), onSuccess: async () => {setTarget(''); await cache.invalidateQueries()}})
  const retire = useMutation({mutationFn: () => api.retirePlayer(player.id), onSuccess: async () => {setRetiring(false); await cache.invalidateQueries()}})
  const busy = assign.isPending || retire.isPending
  return <Panel title="Commissioner controls" label="PLAYER PERSONNEL"><State loading={history.isPending || teams.isPending || leagues.isPending} error={history.error || teams.error || leagues.error}>
    {player.career_status === 'retired' ? <div className="roster-editor"><p className="muted">This career has ended. Historical assignments and ratings remain available.</p></div> : <div className="roster-editor">
      <p className="muted">Founding-roster corrections are available during setup. Prior affiliations remain in the history.</p>
      <form className="founding-assignment player-assignment" onSubmit={event => {event.preventDefault(); assign.mutate()}}>
        <label>Target franchise<select aria-label="Target franchise" value={target} disabled={busy || !sourceSetup} onChange={e => {setTarget(e.target.value); assign.reset()}}><option value="">Release to unassigned</option>{candidates.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}</select></label>
        {target && <label>Roster slot<select aria-label="Target roster slot" value={slot} disabled={busy} onChange={e => setSlot(e.target.value as Slot)}>{eligibleSlots(player).map(s => <option key={s}>{s}</option>)}</select></label>}
        <button className="button primary" type="submit" disabled={busy || !sourceSetup || (!target && !current)}>{assign.isPending ? 'Saving…' : target ? 'Save assignment' : 'Release player'}</button>
      </form>
      {!sourceSetup && <p className="muted">Founding assignments are closed outside the setup phase.</p>}
      {assign.error && <div role="alert" className="form-error">{assign.error.message}<div><button type="button" className="button subtle" onClick={async () => {await cache.invalidateQueries(); assign.reset()}}>Refresh records</button></div></div>}
      <div className="retirement-review">{retiring ? <><h3>End {player.name}'s playing career?</h3><p>Retirement is permanent. This closes their current roster assignment and preserves their records. They may later become an eligible general manager.</p><div className="roster-actions"><button className="button subtle" disabled={busy} onClick={() => setRetiring(false)}>Keep active</button><button className="button danger" disabled={busy} onClick={() => retire.mutate()}>{retire.isPending ? 'Retiring…' : 'Confirm retirement'}</button></div></> : <button className="button subtle" disabled={busy} onClick={() => setRetiring(true)}>Review retirement</button>}</div>
      {retire.error && <p role="alert" className="form-error">{retire.error.message}</p>}
    </div>}
  </State></Panel>
}
