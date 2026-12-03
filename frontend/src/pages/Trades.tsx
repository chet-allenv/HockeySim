import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, ArrowRightLeft, Handshake, Shield } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { managementAPI } from '../api/management'
import { Empty, PageHeader, State, humanize } from '../components/ui'
import { useLeague } from '../hooks/useLeague'
import { Pagination } from '../components/Pagination'

export function Trades() {
  const {league, isPending, error} = useLeague()
  const cache = useQueryClient()
  const [offering, setOffering] = useState('')
  const [receiving, setReceiving] = useState('')
  const [offered, setOffered] = useState<number[]>([])
  const [requested, setRequested] = useState<number[]>([])
  const [playerFilters, setPlayerFilters] = useState<Record<'offer' | 'request', string>>({offer: '', request: ''})
  const [positionFilters, setPositionFilters] = useState<Record<'offer' | 'request', string>>({offer: '', request: ''})
  const [parent, setParent] = useState<number>()
  const [offset, setOffset] = useState(0)
  const teams = useQuery({queryKey: ['franchises', league?.id], queryFn: () => api.franchises(league!.id), enabled: !!league})
  const players = useQuery({queryKey: ['players'], queryFn: api.players})
  const trades = useQuery({queryKey: ['trades', league?.id, offset], queryFn: () => managementAPI.trades(league!.id, offset), enabled: !!league})
  const task = useMutation({mutationFn: (action: () => Promise<unknown>) => action(), onSuccess: async () => {await cache.invalidateQueries()}})
  const allowed = league?.current_phase === 'offseason'
  const activeTeams = teams.data?.filter(team => team.active) ?? []
  const name = (id: number) => teams.data?.find(team => team.id === id)?.name ?? `Franchise ${id}`
  const team = (id: number | string) => teams.data?.find(item => item.id === Number(id))
  const player = (id: number) => players.data?.find(item => item.id === id)
  const select = (id: number, ids: number[]) => ids.includes(id) ? ids.filter(playerId => playerId !== id) : [...ids, id]
  const offeredTeam = team(offering)
  const requestedTeam = team(receiving)
  const offeredRoster = players.data?.filter(item => item.current_franchise_id === Number(offering) && item.career_status === 'active') ?? []
  const requestedRoster = players.data?.filter(item => item.current_franchise_id === Number(receiving) && item.career_status === 'active') ?? []

  const playerPicker = (side: 'offer' | 'request') => {
    const isOffer = side === 'offer'
    const selectedTeamId = isOffer ? offering : receiving
    const setter = isOffer ? setOffering : setReceiving
    const selectedIds = isOffer ? offered : requested
    const setSelectedIds = isOffer ? setOffered : setRequested
    const roster = isOffer ? offeredRoster : requestedRoster
    const selectedTeam = isOffer ? offeredTeam : requestedTeam
    const filteredRoster = roster.filter(player => `${player.name} ${player.character_universe}`.toLowerCase().includes(playerFilters[side].toLowerCase()) && (!positionFilters[side] || player.primary_position === positionFilters[side])).slice(0, 10)
    return <section className="trade-side surface-card" aria-label={isOffer ? 'Players your team offers' : 'Players your team requests'}>
      <header className="card-heading">
        <span className="eyebrow">{isOffer ? 'YOUR SIDE' : 'THEIR SIDE'}</span>
        <h3>{isOffer ? 'Offer' : 'Request'}</h3>
      </header>
      <div className="management-body">
        <label>{isOffer ? 'Offering team' : 'Receiving team'}<select value={selectedTeamId} onChange={event => {setter(event.target.value); setSelectedIds([])}}>
          <option value="">Choose a team</option>{activeTeams.map(franchise => <option key={franchise.id} value={franchise.id}>{franchise.name}</option>)}
        </select></label>
        {selectedTeam && <div className="team-identity trade-team-identity"><span className="team-monogram" style={{background: selectedTeam.primary_color, color: selectedTeam.secondary_color}}>{selectedTeam.abbreviation}</span><strong>{selectedTeam.name}</strong><small>{selectedTeam.roster_count}/9 roster spots</small></div>}
        {!selectedTeamId ? <p className="muted">Choose a team to view its active players.</p> : <div className="trade-player-list">
          <div className="roster-browser-controls"><label>Find player<input aria-label={`Filter ${isOffer ? 'offered' : 'requested'} players`} value={playerFilters[side]} onChange={event => setPlayerFilters({...playerFilters, [side]: event.target.value})} placeholder="Search roster"/></label><label>Position<select aria-label={`Filter ${isOffer ? 'offered' : 'requested'} position`} value={positionFilters[side]} onChange={event => setPositionFilters({...positionFilters, [side]: event.target.value})}><option value="">All positions</option>{['C', 'LW', 'RW', 'LD', 'RD', 'G'].map(position => <option key={position}>{position}</option>)}</select></label></div>
          {filteredRoster.length ? filteredRoster.map(rosterPlayer => <label className={`trade-player-option ${selectedIds.includes(rosterPlayer.id) ? 'is-selected' : ''}`} key={rosterPlayer.id}>
            <input type="checkbox" checked={selectedIds.includes(rosterPlayer.id)} onChange={() => setSelectedIds(select(rosterPlayer.id, selectedIds))}/>
            <span className="trade-player-position">{rosterPlayer.primary_position}</span><span className="trade-player-copy"><strong>{rosterPlayer.name}</strong><small>{rosterPlayer.archetype}</small></span>
            <span className="trade-player-rating">{rosterPlayer.overall_rating}<small>OVR</small></span>
          </label>) : <Empty title={roster.length ? 'No players match these filters' : 'No active players'}>Change the player name or position filter to see available roster players.</Empty>}
        </div>}
        <p className="trade-selection-count">{selectedIds.length} player{selectedIds.length === 1 ? '' : 's'} selected</p>
      </div>
    </section>
  }

  return <State loading={isPending} error={error}>
    <div className="sport-page trades-page">
      <PageHeader label="FRONT OFFICE" title="Trade desk">Build an offer, let the GMs respond, then decide whether to complete it.</PageHeader>
      {!league ? <section className="surface-card"><Empty title="Create a league first">Trade proposals and negotiation history live with your league.</Empty></section> : <>
        <section className="hero-card trade-hero">
          <div><span className="status-pill">{allowed ? 'OFFSEASON WINDOW OPEN' : 'OFFSEASON WINDOW CLOSED'}</span><h2>{parent ? `Counteroffer #${parent}` : 'Find a deal for your team'}</h2><p>Proposals do not move players. Only an accepted deal that you execute changes a roster.</p></div>
          <div className="hero-card-action"><ArrowRightLeft size={22}/><span>{allowed ? 'GM review available' : 'Trades are an offseason action'}</span></div>
        </section>

        {!allowed && <div className="status-pill warning trade-window-note">The trade window opens during the offseason. You can review prior proposals below.</div>}
        <section className="trade-builder surface-card">
          <header className="card-heading"><div><span className="eyebrow">{parent ? `COUNTER TO PROPOSAL #${parent}` : 'NEW NEGOTIATION'}</span><h2>Build the exchange</h2></div>{parent && <button className="button subtle" onClick={() => setParent(undefined)}>Start a separate trade</button>}</header>
          <div className="trade-builder-body">
            <div className="trade-parties trade-builder-sides">
              {playerPicker('offer')}
              {playerPicker('request')}
            </div>
            <div className="trade-builder-footer">
              <p className="muted">Both sides need at least one player. The receiving GM reviews the offer independently.</p>
              <div className="management-actions">
                <button className="button primary action-card" disabled={!allowed || task.isPending || !offering || !receiving || offering === receiving || !offered.length || !requested.length} onClick={() => task.mutate(() => managementAPI.proposeTrade(league.id, Number(offering), Number(receiving), offered, requested, parent))}>
                  {task.isPending ? 'Submitting…' : 'Submit offer for GM review'} <ArrowRight size={16}/>
                </button>
                <button className="button subtle" disabled={!allowed || task.isPending} onClick={() => task.mutate(() => managementAPI.autonomousTrades(league.id))}><Handshake size={16}/> Ask GMs to find deals</button>
              </div>
            </div>
            {task.error && <p role="alert" className="form-error">{task.error.message}</p>}
          </div>
        </section>

        <section className="trade-history">
          <header className="section-heading"><div><span className="eyebrow">NEGOTIATION LOG</span><h2>Trade proposals</h2></div><span className="status-pill">{trades.data?.length ?? 0} on this page</span></header>
          <State loading={teams.isPending || players.isPending || trades.isPending} error={teams.error || players.error || trades.error}>
            {trades.data?.length ? <div className="negotiation-list">{trades.data.map(trade => {
              const canAct = allowed && !task.isPending && trade.season === league.current_season
              const offeredNames = trade.offered_player_ids.map(id => player(id)?.name ?? `Player ${id}`)
              const requestedNames = trade.requested_player_ids.map(id => player(id)?.name ?? `Player ${id}`)
              return <article className="surface-card negotiation-card" key={trade.id}>
                <header className="card-heading"><div><span className="eyebrow">SEASON {trade.season}{trade.parent_id ? ` · COUNTER TO #${trade.parent_id}` : ''}</span><h3>Proposal #{trade.id}</h3></div><span className={`status-pill ${trade.status}`}>{humanize(trade.status)}</span></header>
                <div className="negotiation-exchange">
                  <section><span className="eyebrow">{name(trade.offering_franchise_id)} OFFERS</span><ul>{offeredNames.map((playerName, index) => <li key={`${trade.offered_player_ids[index]}-${index}`}><Shield size={14}/>{playerName}</li>)}</ul></section>
                  <ArrowRightLeft className="negotiation-arrow" size={20}/>
                  <section><span className="eyebrow">{name(trade.receiving_franchise_id)} OFFERS</span><ul>{requestedNames.map((playerName, index) => <li key={`${trade.requested_player_ids[index]}-${index}`}><Shield size={14}/>{playerName}</li>)}</ul></section>
                </div>
                <p className="review-rationale">{trade.public_reasoning}</p>
                <div className="negotiation-next-step">
                  <span className="eyebrow">NEXT STEP</span>
                  <div className="management-actions">
                    {trade.status === 'proposed' && <button className="button primary" disabled={!canAct} onClick={() => task.mutate(() => managementAPI.negotiate(league.id, trade.id))}>Ask GMs to negotiate</button>}
                    {trade.status === 'accepted' && <button className="button primary" disabled={!canAct} onClick={() => task.mutate(() => managementAPI.execute(league.id, trade.id))}>Execute agreed trade</button>}
                    {!['completed', 'countered'].includes(trade.status) && <button className="button subtle" disabled={!canAct} onClick={() => {setParent(trade.id); setOffering(String(trade.offering_franchise_id)); setReceiving(String(trade.receiving_franchise_id)); setOffered(trade.offered_player_ids); setRequested(trade.requested_player_ids); window.scrollTo({top: 0, behavior: 'smooth'})}}>Prepare counteroffer</button>}
                    <Link className="text-link" to={`/franchises/${trade.offering_franchise_id}`}>View {name(trade.offering_franchise_id)}</Link>
                    <Link className="text-link" to={`/franchises/${trade.receiving_franchise_id}`}>View {name(trade.receiving_franchise_id)}</Link>
                  </div>
                </div>
              </article>
            })}</div> : <section className="surface-card"><Empty title="No offers yet">Propose an exchange or ask the GMs to look for a deal. A review can legitimately produce no offers.</Empty></section>}
            <Pagination offset={offset} count={trades.data?.length ?? 0} onChange={setOffset}/>
          </State>
        </section>
      </>}
    </div>
  </State>
}
