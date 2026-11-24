import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { seasonsAPI } from '../api/seasons'
import { Empty, PageHeader, Panel, State, humanize } from '../components/ui'
import { useLeague } from '../hooks/useLeague'

export function Season() {
  const {league, isPending, error} = useLeague()
  const cache = useQueryClient()
  const [selected, setSelected] = useState<number>()
  const [competition, setCompetition] = useState('regular')
  const [offset, setOffset] = useState(0)
  const [seed, setSeed] = useState(42)
  const seasons = useQuery({queryKey: ['seasons', league?.id], queryFn: () => seasonsAPI.seasons(league!.id), enabled: !!league})
  const operations = useQuery({queryKey: ['operations', league?.id], queryFn: () => seasonsAPI.operations(league!.id), enabled: !!league})
  const teams = useQuery({queryKey: ['franchises', league?.id], queryFn: () => api.franchises(league!.id), enabled: !!league})
  const players = useQuery({queryKey: ['players'], queryFn: api.players})
  const season = seasons.data?.find(s => s.season === selected) ?? seasons.data?.[0]
  const ranking = useQuery({queryKey: ['standings', league?.id, season?.season], queryFn: () => seasonsAPI.standings(league!.id, season!.season), enabled: !!season && !!league})
  const statistics = useQuery({queryKey: ['statistics', league?.id, season?.season, competition], queryFn: () => seasonsAPI.statistics(league!.id, season!.season, competition), enabled: !!season && !!league})
  const games = useQuery({queryKey: ['games', league?.id, season?.season, competition, offset], queryFn: () => seasonsAPI.games(league!.id, season!.season, competition, offset), enabled: !!season && !!league})
  const playoffs = useQuery({queryKey: ['playoffs', league?.id, season?.season], queryFn: () => seasonsAPI.playoffs(league!.id, season!.season), enabled: !!season && !!league})
  const injuries = useQuery({queryKey: ['injuries', league?.id], queryFn: () => seasonsAPI.injuries(league!.id), enabled: !!league})
  const run = useMutation({mutationFn: (action: 'regular' | 'playoffs') => {
    if (!league) throw new Error('Create a league first.')
    return seasonsAPI.run(league.id, action, league.current_season, seed, crypto.randomUUID())
  }, onSuccess: async () => {await cache.invalidateQueries()}})
  const name = (id: number) => teams.data?.find(t => t.id === id)?.name ?? `Franchise ${id}`
  return <State loading={isPending || (!!league && seasons.isPending)} error={error || seasons.error}>
    <PageHeader label="HOCKEY OPERATIONS" title="Season centre">Run one phase, review the results, then decide what comes next.</PageHeader>
    {!league ? <Empty title="Your league comes first.">Create a league and approve its setup and rules before scheduling games.</Empty> : <>
      <Panel title={`Season ${league.current_season} controls`} label={humanize(league.current_phase)}><div className="season-controls"><label>Random seed<input type="number" min={0} max={Number.MAX_SAFE_INTEGER} value={seed} onChange={event => setSeed(Number(event.target.value))}/></label><button className="button primary" disabled={run.isPending || !Number.isSafeInteger(seed) || seed < 0} onClick={() => run.mutate('regular')}>Run / resume regular season</button><button className="button subtle" disabled={run.isPending} onClick={() => run.mutate('playoffs')}>Run / resume playoffs</button><Link className="text-link" to="/rules">Review rules</Link></div>
        {run.isPending && <p role="status" className="simulation-status">Simulating recorded game events. Progress is saved after each game; retries resume the same phase.</p>}
        {run.error && <p role="alert" className="form-error">{run.error.message}</p>}
        <State loading={operations.isPending} error={operations.error}><div className="operation-results">{operations.data?.slice(0, 4).map(op => <p key={op.id}><strong>Season {op.season} {op.action}: {op.status}</strong>{typeof op.result.message === 'string' && <span> · {op.result.message}</span>}</p>)}</div></State>
      </Panel>
      {season ? <>
        <div className="filters"><select aria-label="Season" value={season.season} onChange={event => {setSelected(Number(event.target.value)); setOffset(0)}}>{seasons.data?.map(s => <option key={s.id} value={s.season}>Season {s.season} · {humanize(s.status)}</option>)}</select><select aria-label="Competition" value={competition} onChange={event => {setCompetition(event.target.value); setOffset(0)}}><option value="regular">Regular season</option><option value="playoffs">Playoffs</option></select><span className="result-count">Seed {season.random_seed} · {season.engine_version}</span></div>
        {season.champion_franchise_id && <div className="season-champion"><span className="eyebrow">SEASON {season.season} CHAMPION</span><h2>{name(season.champion_franchise_id)}</h2></div>}
        <Panel title="Regular-season standings" label="DERIVED FROM GAME EVENTS"><State loading={ranking.isPending || teams.isPending} error={ranking.error || teams.error}><div className="table-wrap"><table><thead><tr>{['Franchise', 'GP', 'W', 'L', 'OTL', 'PTS', 'GF', 'GA', 'DIFF'].map(h => <th key={h}>{h}</th>)}</tr></thead><tbody>{ranking.data?.map(row => <tr key={row.franchise_id}><td><Link to={`/franchises/${row.franchise_id}`}>{name(row.franchise_id)}</Link></td>{[row.games, row.wins, row.losses, row.overtime_losses, row.points, row.goals_for, row.goals_against, row.goal_difference].map((v, i) => <td key={i}>{v}</td>)}</tr>)}</tbody></table></div></State></Panel>
        {!!playoffs.data?.length && <Panel title="Playoff series" label="FIRST TO FOUR WINS"><State error={playoffs.error}><div className="table-wrap"><table><thead><tr><th>Round</th><th>Higher seed</th><th>Series</th><th>Lower seed</th><th>Winner</th></tr></thead><tbody>{playoffs.data.map(s => <tr key={s.id}><td>{s.round_number}</td><td>{name(s.home_franchise_id)}</td><td>{s.home_wins}–{s.away_wins}</td><td>{name(s.away_franchise_id)}</td><td>{s.winner_franchise_id ? name(s.winner_franchise_id) : 'In progress'}</td></tr>)}</tbody></table></div></State></Panel>}
        <Panel title="Player statistics" label={humanize(competition)}><State loading={statistics.isPending || players.isPending} error={statistics.error || players.error}>{statistics.data?.length ? <div className="table-wrap"><table><thead><tr>{['Player', 'GP', 'G', 'A', 'PTS', 'SOG', 'PIM', 'SV', 'GA', 'SV%'].map(h => <th key={h}>{h}</th>)}</tr></thead><tbody>{statistics.data.map(row => <tr key={row.player_id}><td><Link to={`/players/${row.player_id}`}>{players.data?.find(p => p.id === row.player_id)?.name ?? `Player ${row.player_id}`}</Link></td>{[row.games, row.goals, row.assists, row.points, row.shots, row.penalty_minutes, row.saves, row.goals_allowed, row.shots_against ? row.save_percentage.toFixed(3) : '—'].map((v, i) => <td key={i}>{v}</td>)}</tr>)}</tbody></table></div> : <Empty title="No completed games in this competition.">Player totals appear only after recorded games.</Empty>}</State></Panel>
        <Panel title="Schedule & results" label={humanize(competition)}><State loading={games.isPending} error={games.error}><div className="table-wrap"><table><thead><tr><th>Game</th><th>Home</th><th>Score</th><th>Away</th><th>Decision</th></tr></thead><tbody>{games.data?.map(game => <tr key={game.id}><td><Link to={`/games/${game.id}`}>#{game.game_number}</Link></td><td>{name(game.home_franchise_id)}</td><td>{game.home_goals === null ? 'Scheduled' : `${game.home_goals}–${game.away_goals}`}</td><td>{name(game.away_franchise_id)}</td><td>{game.decision ? humanize(game.decision) : '—'}</td></tr>)}</tbody></table></div><div className="activity-pagination"><button className="button subtle" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 25))}>Previous</button><span>Page {offset / 25 + 1}</span><button className="button subtle" disabled={games.data?.length !== 25} onClick={() => setOffset(offset + 25)}>Next</button></div></State></Panel>
      </> : <Empty title="The season is waiting." action={<Link className="button subtle" to="/rules">Review proposed rules</Link>}>Complete your founding setup, run an engine calibration, and approve the rules before starting a season.</Empty>}
      <Panel title="Injury history" label="AVAILABILITY & RECOVERY"><State loading={injuries.isPending} error={injuries.error}>{injuries.data?.length ? <div className="table-wrap"><table><thead><tr><th>Player</th><th>Season</th><th>Franchise</th><th>Recovery</th></tr></thead><tbody>{injuries.data.map(injury => <tr key={injury.id}><td><Link to={`/players/${injury.player_id}`}>{players.data?.find(p => p.id === injury.player_id)?.name ?? `Player ${injury.player_id}`}</Link></td><td>{injury.season}</td><td>{name(injury.franchise_id)}</td><td>{injury.remaining_games ? `${injury.remaining_games} team games` : 'Recovered'}</td></tr>)}</tbody></table></div> : <Empty title="No recorded injuries.">Availability changes will be recorded from game events.</Empty>}</State></Panel>
    </>}
  </State>
}
