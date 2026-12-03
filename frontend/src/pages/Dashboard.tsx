import { useState } from 'react'
import '../styles/dashboard.css'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { ArrowRight, Check, Download } from 'lucide-react'
import { api, downloadExport } from '../api/client'
import { seasonsAPI } from '../api/seasons'
import { useLeague } from '../hooks/useLeague'
import { CreateForm } from '../features/CreateForm'
import { ActivityFeed } from '../features/ActivityFeed'
import { CreateButton, Empty, PageHeader, State, humanize } from '../components/ui'

export function ExportButton({id}: {id: number}) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  return <div><button className="button subtle" disabled={busy} onClick={async () => {setBusy(true); setError(''); try {await downloadExport(id)} catch (e) {setError(e instanceof Error ? e.message : 'Export failed')} finally {setBusy(false)}}}><Download size={16}/>{busy ? 'Exporting…' : 'Export directory'}</button>{error && <p role="alert" className="form-error">{error}</p>}</div>
}

export function Dashboard() {
  const {league, isPending, error} = useLeague()
  const [create, setCreate] = useState(false)
  const summary = useQuery({queryKey: ['summary', league?.id], queryFn: () => api.summary(league!.id), enabled: !!league})
  const validation = useQuery({queryKey: ['validation', league?.id], queryFn: () => api.validation(league!.id), enabled: !!league})
  const teams = useQuery({queryKey: ['franchises', league?.id], queryFn: () => api.franchises(league!.id), enabled: !!league})
  const seasons = useQuery({queryKey: ['seasons', league?.id], queryFn: () => seasonsAPI.seasons(league!.id), enabled: !!league})
  const current = seasons.data?.find(season => season.season === league?.current_season)
  const ranking = useQuery({queryKey: ['standings', league?.id, current?.season], queryFn: () => seasonsAPI.standings(league!.id, current!.season), enabled: !!league && !!current})
  const results = useQuery({queryKey: ['dashboard-results', league?.id, current?.season], queryFn: () => seasonsAPI.games(league!.id, current!.season, 'regular', 0), enabled: !!league && !!current})
  const foundingReady = teams.data?.length === 16 && teams.data.every(team => team.roster_count >= 6 && !!team.general_manager_id)
  const setup = !league || league.current_phase === 'setup'
  const next = league?.current_phase === 'offseason' || ['playoffs_complete', 'offseason_running', 'offseason_complete'].includes(current?.status ?? '')
    ? {title: 'Open the offseason', detail: 'Review development, front-office moves, the draft and next-season setup.', to: '/offseason'}
    : ['regular_complete', 'playoffs_running'].includes(current?.status ?? '')
      ? {title: 'Continue the playoffs', detail: 'The regular season is complete. Open the bracket and continue the championship.', to: '/season'}
      : setup && !validation.data?.ready
        ? summary.data?.franchise_count !== 16
          ? {title: 'Set up the franchises', detail: 'Create the league teams and assign two conferences of eight.', to: '/franchises'}
          : !foundingReady
            ? {title: 'Finish the founding rosters', detail: 'Review the proposed players and GMs in the Season Centre.', to: '/season'}
            : {title: 'Review league rules', detail: 'Approve the rules and calibration before opening the season.', to: '/rules'}
        : {title: 'Open the season', detail: 'Start the regular season, then return here for scores and standings.', to: '/season'}
  const teamName = (id: number) => teams.data?.find(team => team.id === id)?.name ?? `Franchise ${id}`
  const steps = [
    {title: 'Create the league', done: !!league, to: '/settings'},
    {title: 'Build 16 franchises', done: summary.data?.franchise_count === 16, to: '/franchises'},
    {title: 'Fill and review rosters', done: !!foundingReady, to: '/season'},
    {title: 'Approve rules and calibration', done: !!validation.data?.ready, to: '/rules'},
  ]

  return <State loading={isPending} error={error}>
    {!league ? <div className="sport-page">
      <PageHeader label="HOCKEY OPERATIONS" title="League hub">Set up your league, choose its teams, then take it to the ice.</PageHeader>
      <section className="hero-card">
        <div><span className="status-pill">COMMISSIONER MODE</span><h2>Your hockey world starts here.</h2><p>Create a league to set up franchises, rosters and the season.</p></div>
        <button className="action-card" onClick={() => setCreate(true)}>Create your league <ArrowRight size={17}/></button>
      </section>
      <section className="surface-card"><Empty title="No league selected">Create your league, then use this page to follow setup, scores and standings.</Empty></section>
      {create && <CreateForm kind="league" close={() => setCreate(false)}/>}
    </div> : <div className="sport-page">
      <PageHeader label="LEAGUE HUB" title={league.name} action={<ExportButton id={league.id}/>}>Season {league.current_season} · {humanize(league.current_phase)}</PageHeader>
      <section className="hero-card">
        <div><span className="status-pill">{humanize(league.current_phase)} · SEASON {league.current_season}</span><h2>{next.title}</h2><p>{next.detail}</p></div>
        <Link className="action-card" to={next.to}>{next.title}<ArrowRight size={17}/></Link>
      </section>

      <State loading={summary.isPending} error={summary.error}><section className="stat-strip" aria-label="League snapshot">
        <article><span>Franchises</span><strong>{summary.data?.franchise_count ?? '—'}</strong><small>of 16 teams</small></article>
        <article><span>Players</span><strong>{summary.data?.active_player_count ?? '—'}</strong><small>on active rosters</small></article>
        <article><span>General managers</span><strong>{summary.data?.assigned_gm_count ?? '—'}</strong><small>in the front office</small></article>
        <article><span>Season</span><strong>{league.current_season}</strong><small>{humanize(league.current_phase)}</small></article>
      </section></State>

      <div className="dashboard-grid">
        {setup ? <section className="surface-card">
          <header><span className="eyebrow">LEAGUE SETUP</span><h2>Get the league ready</h2></header>
          <ol className="checklist">{steps.map((step, index) => <li key={step.title}><Link to={step.to}><span className={`step ${step.done ? 'done' : ''}`}>{step.done ? <Check size={15}/> : `0${index + 1}`}</span><span><strong>{step.title}</strong></span><ArrowRight size={16}/></Link></li>)}</ol>
          <div className="setup-readiness"><span className={`status-pill ${validation.data?.ready ? 'ready' : ''}`}>{validation.data?.ready ? 'READY TO PLAY' : `${validation.data?.issues.length ?? '…'} SETUP ITEMS`}</span><Link className="text-link" to="/settings">League checklist <ArrowRight size={14}/></Link></div>
        </section> : <section className="surface-card">
          <header><span className="eyebrow">SEASON {league.current_season}</span><h2>League standings</h2></header>
          <State loading={ranking.isPending} error={ranking.error}>{ranking.data?.length ? <div className="game-scoreboard"><table><thead><tr><th>#</th><th>Franchise</th><th>GP</th><th>W</th><th>PTS</th></tr></thead><tbody>{ranking.data.slice(0, 8).map((row, index) => <tr key={row.franchise_id}><td>{index + 1}</td><td><Link className="team-identity" to={`/franchises/${row.franchise_id}`}><span>{teams.data?.find(team => team.id === row.franchise_id)?.abbreviation}</span>{teamName(row.franchise_id)}</Link></td><td>{row.games}</td><td>{row.wins}</td><td><strong>{row.points}</strong></td></tr>)}</tbody></table><Link className="text-link" to="/season">Full standings <ArrowRight size={14}/></Link></div> : <Empty title="No standings yet">Standings will appear once games have been played.</Empty>}</State>
        </section>}

        {setup ? <section className="surface-card">
          <header><span className="eyebrow">YOUR TEAMS</span><h2>Franchise lineup</h2></header>
          <State loading={!!league && teams.isPending} error={teams.error}>{teams.data?.length ? <div className="team-list">{teams.data.slice(0, 5).map(team => <Link className="team-identity" to={`/franchises/${team.id}`} key={team.id}><span style={{background: team.primary_color, color: team.secondary_color}}>{team.abbreviation}</span><strong>{team.name}</strong><small>{team.roster_count}/9 players</small><ArrowRight size={15}/></Link>)}<Link className="text-link" to="/franchises">All franchises <ArrowRight size={14}/></Link></div> : <Empty title="No franchises yet">Create teams to start building the league.</Empty>}</State>
        </section> : <section className="surface-card">
          <header><span className="eyebrow">LATEST RESULTS</span><h2>Recent games</h2></header>
          <State loading={results.isPending} error={results.error}>{results.data?.some(game => game.home_goals !== null) ? <div className="game-scoreboard"><div className="score-list">{results.data.filter(game => game.home_goals !== null).slice(0, 5).map(game => <Link to={`/games/${game.id}`} key={game.id}><span>{teamName(game.home_franchise_id)}</span><strong>{game.home_goals}–{game.away_goals}</strong><span>{teamName(game.away_franchise_id)}</span><ArrowRight size={14}/></Link>)}</div><Link className="text-link" to="/season">Season center <ArrowRight size={14}/></Link></div> : <Empty title="No games played">Scores will appear here after the season starts.</Empty>}</State>
        </section>}
      </div>

      <section className="surface-card">
        <header><span className="eyebrow">COMMISSIONER LOG</span><h2>Recent activity</h2><Link className="text-link" to="/history">Full history <ArrowRight size={14}/></Link></header>
        <ActivityFeed key={league.id} scope="leagues" id={league.id}/>
      </section>
    </div>}
  </State>
}
