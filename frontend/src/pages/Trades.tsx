import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { managementAPI } from '../api/management'
import { Empty, PageHeader, Panel, State, humanize } from '../components/ui'
import { useLeague } from '../hooks/useLeague'
import { Pagination } from '../components/Pagination'

export function Trades() {
  const {league, isPending, error} = useLeague()
  const cache = useQueryClient()
  const [offering, setOffering] = useState('')
  const [receiving, setReceiving] = useState('')
  const [offered, setOffered] = useState<number[]>([])
  const [requested, setRequested] = useState<number[]>([])
  const [parent, setParent] = useState<number>()
  const [offset, setOffset] = useState(0)
  const teams = useQuery({queryKey: ['franchises', league?.id], queryFn: () => api.franchises(league!.id), enabled: !!league})
  const players = useQuery({queryKey: ['players'], queryFn: api.players})
  const trades = useQuery({queryKey: ['trades', league?.id, offset], queryFn: () => managementAPI.trades(league!.id, offset), enabled: !!league})
  const task = useMutation({mutationFn: (action: () => Promise<unknown>) => action(), onSuccess: async () => {await cache.invalidateQueries()}})
  const allowed = league?.current_phase === 'offseason'
  const name = (id: number) => teams.data?.find(t => t.id === id)?.name ?? `Franchise ${id}`
  const playerNames = (ids: number[]) => ids.map(id => players.data?.find(p => p.id === id)?.name ?? `Player ${id}`).join(', ')
  const select = (id: number, ids: number[]) => ids.includes(id) ? ids.filter(player => player !== id) : [...ids, id]
  return <State loading={isPending || (!!league && trades.isPending)} error={error || trades.error}>
    <PageHeader label="FRONT OFFICE NEGOTIATIONS" title="Trades & GM decisions">Independent GMs evaluate offers. Agreed exchanges wait for commissioner execution.</PageHeader>
    {!league ? <Empty title="Create a league first.">Trade history will preserve proposals, counteroffers, decisions, and completed exchanges.</Empty> : <>
      <Panel title={parent ? `Counteroffer to proposal #${parent}` : 'Propose an exchange'} label={allowed ? 'OFFSEASON WINDOW OPEN' : 'OFFSEASON WINDOW CLOSED'}><div className="management-body"><div className="trade-parties">{[{label: 'Offering franchise', value: offering, setter: setOffering, ids: offered, setIds: setOffered}, {label: 'Receiving franchise', value: receiving, setter: setReceiving, ids: requested, setIds: setRequested}].map(side => <section key={side.label}><label>{side.label}<select value={side.value} onChange={event => {side.setter(event.target.value); side.setIds([])}}><option value="">Choose franchise</option>{teams.data?.filter(t => t.active).map(team => <option key={team.id} value={team.id}>{team.name}</option>)}</select></label><div className="trade-player-list">{players.data?.filter(p => p.current_franchise_id === Number(side.value) && p.career_status === 'active').map(player => <label className="inline-check" key={player.id}><input type="checkbox" checked={side.ids.includes(player.id)} onChange={() => side.setIds(select(player.id, side.ids))}/>{player.name} · {player.primary_position} · {player.overall_rating} OVR / {player.potential_rating} POT</label>)}</div></section>)}</div>
        <div className="management-actions"><button className="button primary" disabled={!allowed || task.isPending || !offering || !receiving || offering === receiving || !offered.length || !requested.length} onClick={() => task.mutate(() => managementAPI.proposeTrade(league.id, Number(offering), Number(receiving), offered, requested, parent))}>Submit proposal</button><button className="button subtle" disabled={!allowed || task.isPending} onClick={() => task.mutate(() => managementAPI.autonomousTrades(league.id))}>Let independent GMs propose exchanges</button>{parent && <button className="button subtle" onClick={() => setParent(undefined)}>Start separate negotiation</button>}</div>
        {!allowed && <p className="muted">The current proposed rules permit trades during the offseason. No players move when an offer is merely proposed or accepted.</p>}
      </div></Panel>
      {task.error && <p role="alert" className="form-error">{task.error.message}</p>}
      <State loading={teams.isPending || players.isPending} error={teams.error || players.error}>{trades.data?.length ? <div className="negotiation-list">{trades.data.map(trade => <Panel key={trade.id} title={`Proposal #${trade.id} · ${humanize(trade.status)}`} label={`SEASON ${trade.season}${trade.parent_id ? ` · COUNTER TO #${trade.parent_id}` : ''}`}><div className="management-body"><div className="trade-parties"><div><h3>{name(trade.offering_franchise_id)} offers</h3><p>{playerNames(trade.offered_player_ids)}</p></div><div><h3>{name(trade.receiving_franchise_id)} offers</h3><p>{playerNames(trade.requested_player_ids)}</p></div></div><p className="review-rationale">{trade.public_reasoning}</p><div className="management-actions">{trade.status === 'proposed' && <button className="button primary" disabled={!allowed || task.isPending || trade.season !== league.current_season} onClick={() => task.mutate(() => managementAPI.negotiate(league.id, trade.id))}>Run independent GM negotiation</button>}{trade.status === 'accepted' && <button className="button primary" disabled={!allowed || task.isPending || trade.season !== league.current_season} onClick={() => task.mutate(() => managementAPI.execute(league.id, trade.id))}>Execute agreed trade</button>}{!['completed', 'countered'].includes(trade.status) && <button className="button subtle" disabled={!allowed || task.isPending || trade.season !== league.current_season} onClick={() => {setParent(trade.id); setOffering(String(trade.offering_franchise_id)); setReceiving(String(trade.receiving_franchise_id)); setOffered(trade.offered_player_ids); setRequested(trade.requested_player_ids); window.scrollTo({top: 0, behavior: 'smooth'})}}>Prepare commissioner counteroffer</button>}<Link className="text-link" to={`/franchises/${trade.offering_franchise_id}`}>View franchise histories</Link></div></div></Panel>)}</div> : <Empty title="No negotiations recorded.">Use real rostered players to make a proposal, or ask the GMs to seek mutually beneficial exchanges. A review may legitimately produce no offers.</Empty>}</State>
      <Pagination offset={offset} count={trades.data?.length ?? 0} onChange={setOffset}/>
    </>}
  </State>
}
