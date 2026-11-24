import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { managementAPI } from '../api/management'
import { seasonsAPI } from '../api/seasons'
import { Empty, Panel, State, humanize } from '../components/ui'

export function HistoricalRecords({leagueId}: {leagueId: number}) {
  const cache = useQueryClient()
  const [competition, setCompetition] = useState('regular')
  const [awardName, setAwardName] = useState('')
  const [awardSeason, setAwardSeason] = useState('')
  const [winnerKind, setWinnerKind] = useState('player')
  const [winner, setWinner] = useState('')
  const [description, setDescription] = useState('')
  const seasons = useQuery({queryKey: ['seasons', leagueId], queryFn: () => seasonsAPI.seasons(leagueId)})
  const teams = useQuery({queryKey: ['franchises', leagueId], queryFn: () => api.franchises(leagueId)})
  const players = useQuery({queryKey: ['players'], queryFn: api.players})
  const careers = useQuery({queryKey: ['careers', leagueId, competition], queryFn: () => managementAPI.careers(leagueId, competition)})
  const records = useQuery({queryKey: ['records', leagueId, competition], queryFn: () => managementAPI.records(leagueId, competition)})
  const awards = useQuery({queryKey: ['awards', leagueId], queryFn: () => managementAPI.awards(leagueId)})
  const grant = useMutation({mutationFn: () => managementAPI.grantAward(leagueId, {season: Number(awardSeason), competition, name: awardName, player_id: winnerKind === 'player' ? Number(winner) : null, franchise_id: winnerKind === 'franchise' ? Number(winner) : null, description}), onSuccess: async () => {setAwardName(''); setWinner(''); setDescription(''); await cache.invalidateQueries()}})
  const teamName = (id: number) => teams.data?.find(t => t.id === id)?.name ?? `Franchise ${id}`
  const playerName = (id: number) => players.data?.find(p => p.id === id)?.name ?? `Player ${id}`
  return <State loading={seasons.isPending || teams.isPending || players.isPending} error={seasons.error || teams.error || players.error}>
    <Panel title="Season archive & champions" label="PRESERVED HISTORY">{seasons.data?.length ? <div className="table-wrap"><table><thead><tr><th>Season</th><th>Status</th><th>Champion</th><th>Engine</th><th>Seed</th></tr></thead><tbody>{seasons.data.map(season => <tr key={season.id}><td>{season.season}</td><td>{humanize(season.status)}</td><td>{season.champion_franchise_id ? <Link to={`/franchises/${season.champion_franchise_id}`}>{teamName(season.champion_franchise_id)}</Link> : 'Not decided'}</td><td>{season.engine_version}</td><td>{season.random_seed}</td></tr>)}</tbody></table></div> : <Empty title="Greatness needs a first chapter.">Completed games, standings, champions, and career records will appear as the league plays. No historical results are invented.</Empty>}</Panel>
    <div className="filters"><label>Competition<select value={competition} onChange={event => setCompetition(event.target.value)}><option value="regular">Regular season</option><option value="playoffs">Playoffs</option></select></label><Link className="text-link" to="/season">Review schedules, standings, and playoff series</Link></div>
    <Panel title="Single-season records" label="FIRST RECORDED HOLDER AT EACH HIGH MARK"><State loading={records.isPending} error={records.error}><div className="record-grid">{Object.entries(records.data ?? {}).map(([metric, record]) => <div key={metric}><span className="eyebrow">{humanize(metric)}</span>{record ? <><strong>{record.value}</strong><Link to={`/players/${record.player_id}`}>{playerName(record.player_id)}</Link><small>Season {record.season}</small></> : <p className="muted">No recorded mark</p>}</div>)}</div></State></Panel>
    <Panel title="Career leaders" label={`${humanize(competition)} · ALL PRESERVED SEASONS`}><State loading={careers.isPending} error={careers.error}>{careers.data?.length ? <div className="table-wrap"><table><thead><tr>{['Player', 'GP', 'G', 'A', 'PTS', 'Shots', 'PIM', 'Saves', 'GA', 'Goalie W'].map(h => <th key={h}>{h}</th>)}</tr></thead><tbody>{careers.data.map(row => <tr key={row.player_id}><td><Link to={`/players/${row.player_id}`}>{playerName(row.player_id)}</Link></td>{[row.games, row.goals, row.assists, row.points, row.shots, row.penalty_minutes, row.saves, row.goals_allowed, row.wins].map((value, index) => <td key={index}>{value}</td>)}</tr>)}</tbody></table></div> : <Empty title="No career statistics in this competition.">Totals derive from indexed game events and retain retired players’ careers.</Empty>}</State></Panel>
    <Panel title="Commissioner awards" label="EXPLICITLY GRANTED · NEVER FABRICATED"><State loading={awards.isPending} error={awards.error}>{awards.data?.length ? <div className="table-wrap"><table><thead><tr><th>Season</th><th>Competition</th><th>Award</th><th>Winner</th></tr></thead><tbody>{awards.data.map(award => <tr key={award.id}><td>{award.season}</td><td>{humanize(award.competition)}</td><td>{award.name}</td><td>{award.player_id ? <Link to={`/players/${award.player_id}`}>{playerName(award.player_id)}</Link> : award.franchise_id ? teamName(award.franchise_id) : '—'}</td></tr>)}</tbody></table></div> : <Empty title="No awards granted yet.">Choose a completed competition and participating winner to add a lasting award record.</Empty>}</State>
      {!!seasons.data?.length && <form className="management-body" onSubmit={event => {event.preventDefault(); grant.mutate()}}><div className="management-form"><label>Award name<input required maxLength={120} value={awardName} onChange={event => setAwardName(event.target.value)}/></label><label>Season<select required value={awardSeason} onChange={event => setAwardSeason(event.target.value)}><option value="">Choose season</option>{seasons.data.map(season => <option key={season.id} value={season.season}>{season.season}</option>)}</select></label><label>Winner type<select value={winnerKind} onChange={event => {setWinnerKind(event.target.value); setWinner('')}}><option value="player">Player</option><option value="franchise">Franchise</option></select></label><label>Winner<select required value={winner} onChange={event => setWinner(event.target.value)}><option value="">Choose winner</option>{winnerKind === 'player' ? players.data?.map(player => <option key={player.id} value={player.id}>{player.name}</option>) : teams.data?.map(team => <option key={team.id} value={team.id}>{team.name}</option>)}</select></label></div><label>Commissioner description<textarea maxLength={3000} value={description} onChange={event => setDescription(event.target.value)}/></label><button className="button primary" disabled={grant.isPending}>Grant reviewed award</button>{grant.error && <p role="alert" className="form-error">{grant.error.message}</p>}</form>}
    </Panel>
  </State>
}
