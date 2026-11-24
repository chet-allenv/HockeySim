import { useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api/client'
import { managementAPI } from '../api/management'
import { Empty, PageHeader, Panel, State, humanize } from '../components/ui'

export function Game() {
  const {id = ''} = useParams()
  const [page, setPage] = useState(0)
  const game = useQuery({queryKey: ['game-events', id], queryFn: () => managementAPI.events(id)})
  const teams = useQuery({queryKey: ['all-franchises'], queryFn: () => api.franchises()})
  const players = useQuery({queryKey: ['players'], queryFn: api.players})
  const replay = useMutation({mutationFn: () => managementAPI.replay(id)})
  const payload = game.data
  const teamName = (franchise: number) => teams.data?.find(t => t.id === franchise)?.name ?? `Franchise ${franchise}`
  const playerName = (player: number | null) => player === null ? '—' : players.data?.find(p => p.id === player)?.name ?? `Player ${player}`
  const goals = (team: number) => payload?.events.filter(event => ['goal', 'shootout_decision'].includes(event.kind) && event.franchise_id === team).length ?? 0
  return <State loading={game.isPending || teams.isPending || players.isPending} error={game.error || teams.error || players.error}>{payload && <>
    <Link className="back-link" to="/season">← Season centre</Link><PageHeader label={`${humanize(payload.competition)} · GAME ${payload.game_number}`} title={`${teamName(payload.home_id)} vs ${teamName(payload.away_id)}`}>Seed {payload.random_seed}. Every score and statistic comes from the recorded events below.</PageHeader>
    {payload.status === 'scheduled' ? <Empty title="This game has not been played.">It will receive events when its competition is simulated.</Empty> : <>
      <section className="game-scoreboard"><div><span>{teamName(payload.home_id)}</span><strong>{goals(payload.home_id)}</strong></div><span>{humanize(payload.decision ?? '')}</span><div><span>{teamName(payload.away_id)}</span><strong>{goals(payload.away_id)}</strong></div></section>
      <Panel title="Deterministic replay" label="VERIFY SAVED INPUTS"><div className="management-body"><p className="muted">Replay uses the saved lineups, ratings, rules version, engine version and game seed. It verifies the stored result without modifying history.</p><button className="button subtle" disabled={replay.isPending} onClick={() => replay.mutate()}>{replay.isPending ? 'Replaying…' : 'Verify replay'}</button>{replay.data && <p role="status" className="review-rationale">{replay.data.matches ? 'The replay matches every recorded event.' : 'The replay differs. Review the saved engine version before proceeding.'}</p>}{replay.error && <p role="alert" className="form-error">{replay.error.message}</p>}</div></Panel>
      <Panel title="Game events" label={`${payload.events.length} RECORDED EVENTS`}><div className="table-wrap"><table><thead><tr><th>Time</th><th>Event</th><th>Franchise</th><th>Player</th><th>Assists / detail</th></tr></thead><tbody>{payload.events.slice(page * 50, (page + 1) * 50).map(event => <tr key={event.sequence}><td>{Math.floor(event.second / 60)}:{String(event.second % 60).padStart(2, '0')}</td><td>{humanize(event.kind)}</td><td>{teamName(event.franchise_id)}</td><td>{event.player_id ? <Link to={`/players/${event.player_id}`}>{playerName(event.player_id)}</Link> : '—'}</td><td>{event.assists.length ? event.assists.map(playerName).join(', ') : event.kind === 'injury' ? `${event.duration} team games` : event.kind === 'penalty' ? `${event.duration} PIM` : event.kind === 'shootout_attempt' ? event.successful ? 'Scored' : 'Stopped' : humanize(event.strength)}</td></tr>)}</tbody></table></div><div className="activity-pagination"><button className="button subtle" disabled={!page} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page + 1}</span><button className="button subtle" disabled={(page + 1) * 50 >= payload.events.length} onClick={() => setPage(page + 1)}>Next</button></div></Panel>
    </>}
  </>}</State>
}
