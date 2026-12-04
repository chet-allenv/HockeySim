import { useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api/client'
import { managementAPI } from '../api/management'
import { Empty, PageHeader, Panel, State, humanize } from '../components/ui'

export function Game() {
  const {id = ''} = useParams()
  const [page, setPage] = useState(0)
  const [playerFilter, setPlayerFilter] = useState('')
  const [eventFilter, setEventFilter] = useState('')
  const game = useQuery({queryKey: ['game-events', id], queryFn: () => managementAPI.events(id)})
  const teams = useQuery({queryKey: ['all-franchises'], queryFn: () => api.franchises()})
  const players = useQuery({queryKey: ['players'], queryFn: api.players})
  const replay = useMutation({mutationFn: () => managementAPI.replay(id)})
  const payload = game.data
  const teamName = (franchise: number) => teams.data?.find(t => t.id === franchise)?.name ?? `Franchise ${franchise}`
  const playerName = (player: number | null) => player === null ? '—' : players.data?.find(p => p.id === player)?.name ?? `Player ${player}`
  const goals = (team: number) => payload?.events.filter(event => ['goal', 'shootout_decision'].includes(event.kind) && event.franchise_id === team).length ?? 0
  const filteredEvents = (payload?.events ?? []).filter(event => {
    const names = [event.player_id, ...event.assists].map(playerName).join(' ').toLowerCase()
    return names.includes(playerFilter.toLowerCase()) && (!eventFilter || event.kind === eventFilter)
  })
  const visibleEvents = filteredEvents.slice(page * 10, (page + 1) * 10)
  return <State loading={game.isPending || teams.isPending || players.isPending} error={game.error || teams.error || players.error}>{payload && <>
    <Link className="back-link" to="/season">← Season centre</Link><PageHeader label={`${humanize(payload.competition)} · GAME ${payload.game_number}${payload.scheduled_date ? ` · ${payload.scheduled_date}` : ''}`} title={`${teamName(payload.home_id)} vs ${teamName(payload.away_id)}`}>In-game date: {payload.scheduled_date ?? 'Not scheduled'} · Seed {payload.random_seed}. Every score and statistic comes from the recorded events below.</PageHeader>
    {payload.status === 'scheduled' ? <Empty title="This game has not been played.">It will receive events when its competition is simulated.</Empty> : <>
      <section className="game-scoreboard"><div><span>{teamName(payload.home_id)}</span><strong>{goals(payload.home_id)}</strong></div><span>{humanize(payload.decision ?? '')}</span><div><span>{teamName(payload.away_id)}</span><strong>{goals(payload.away_id)}</strong></div></section>
      <Panel title="Deterministic replay" label="VERIFY SAVED INPUTS"><div className="management-body"><p className="muted">Replay uses the saved lineups, ratings, rules version, engine version and game seed. It verifies the stored result without modifying history.</p><button className="button subtle" disabled={replay.isPending} onClick={() => replay.mutate()}>{replay.isPending ? 'Replaying…' : 'Verify replay'}</button>{replay.data && <p role="status" className="review-rationale">{replay.data.matches ? 'The replay matches every recorded event.' : 'The replay differs. Review the saved engine version before proceeding.'}</p>}{replay.error && <p role="alert" className="form-error">{replay.error.message}</p>}</div></Panel>
      <Panel title="Game events" label={`${filteredEvents.length} MATCHING EVENTS · 10 PER PAGE`}><div className="roster-browser-controls"><label>Find player<input value={playerFilter} onChange={event => {setPlayerFilter(event.target.value); setPage(0)}} placeholder="Search player or assist"/></label><label>Event<select value={eventFilter} onChange={event => {setEventFilter(event.target.value); setPage(0)}}><option value="">All events</option>{[...new Set(payload.events.map(event => event.kind))].sort().map(kind => <option key={kind} value={kind}>{humanize(kind)}</option>)}</select></label></div><div className="table-wrap"><table><thead><tr><th>Time</th><th>Event</th><th>Franchise</th><th>Player</th><th>Assists / detail</th></tr></thead><tbody>{visibleEvents.map(event => <tr key={event.sequence}><td>{Math.floor(event.second / 60)}:{String(event.second % 60).padStart(2, '0')}</td><td>{humanize(event.kind)}</td><td>{teamName(event.franchise_id)}</td><td>{event.player_id ? <Link to={`/players/${event.player_id}`}>{playerName(event.player_id)}</Link> : '—'}</td><td>{event.assists.length ? event.assists.map(playerName).join(', ') : event.kind === 'injury' ? `${event.duration} team games` : event.kind === 'penalty' ? `${event.duration} PIM` : event.kind === 'shootout_attempt' ? event.successful ? 'Scored' : 'Stopped' : humanize(event.strength)}</td></tr>)}</tbody></table></div><div className="activity-pagination"><button className="button subtle" disabled={!page} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page + 1}</span><button className="button subtle" disabled={(page + 1) * 10 >= filteredEvents.length} onClick={() => setPage(page + 1)}>Next</button></div></Panel>
    </>}
  </>}</State>
}
