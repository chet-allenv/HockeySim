import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useLocation } from 'react-router-dom'
import { ArrowRight, Newspaper, Swords } from 'lucide-react'
import { api, assetUrl, request } from '../api/client'
import { jobsAPI } from '../api/jobs'
import { Empty, PageHeader, State } from '../components/ui'
import { Pagination } from '../components/Pagination'
import { useLeague } from '../hooks/useLeague'
import { ActivityFeed } from '../features/ActivityFeed'
import { Season } from './Season'
import { Offseason } from './Offseason'
import '../styles/recaps.css'

interface Recap {
  phase: string
  status: 'ready' | 'pending' | 'failed' | 'unavailable' | 'complete'
  error?: string | null
  title?: string
  subtitle?: string
  opening?: string
  sections?: {heading: string; body: string}[]
  predictions?: string[]
  closing?: string
  tables?: {title: string; columns: string[]; rows: (string | number | null)[][]}[]
}


interface Story {
  id: number
  season: number
  title: string
  body: string
  created_at?: string
  source: string
  recap?: Recap | null
  source_game_ids: number[]
  references: Record<string, number | number[]>
}

function RecapTable({table}: {table: NonNullable<Recap['tables']>[number]}) {
  const [search, setSearch] = useState('')
  const [offset, setOffset] = useState(0)
  const playerList = table.columns.some(column => /player|prospect|winner/i.test(column))
  const filteredRows = playerList
    ? table.rows.filter(row => row.join(' ').toLowerCase().includes(search.toLowerCase()))
    : table.rows
  const visibleRows = playerList ? filteredRows.slice(offset, offset + 10) : filteredRows
  return <details>
    <summary>{table.title}</summary>
    {playerList && <div className="roster-browser-controls"><label>Filter players<input value={search} onChange={event => {setSearch(event.target.value); setOffset(0)}} placeholder="Search names, teams, or details"/></label><span className="muted">{filteredRows.length} matches · 10 per page</span></div>}
    <div className="table-wrap"><table>
      <thead><tr>{table.columns.map((column, index) => <th key={index} scope="col">{column}</th>)}</tr></thead>
      <tbody>{visibleRows.map((row, rowIndex) => <tr key={rowIndex}>{row.map((cell, cellIndex) => <td key={cellIndex}>
        {table.columns[cellIndex] === 'Game ID' && typeof cell === 'number' ? <Link className="text-link" to={`/games/${cell}`}>Game {cell}</Link> : cell ?? '—'}
      </td>)}</tr>)}</tbody>
    </table></div>
    {playerList && <Pagination offset={offset} count={filteredRows.length - offset} pageSize={10} label="Recap player table pages" onChange={setOffset}/>}
  </details>
}

function recapIsProcessing(story: Story) {
  return story.recap?.status === 'pending'
    || (story.recap?.status === 'ready' && Date.now() - Date.parse(story.created_at ?? '') < 5 * 60_000)
}
interface Rivalry {
  franchise_ids: number[]
  playoff_meetings: number
  championship_meetings: number
  completed_trades: number
  series_ids: number[]
  trade_ids: number[]
}

function storyLabel(source: string) {
  if (source === 'Recorded league events') return 'RECORDED FACTS'
  if (source.startsWith('AI recap')) return 'AI RECAP · GAME-BASED'
  return 'COMMISSIONER-REVIEWED STORY'
}

function StoryEvidence({story}: {story: Story}) {
  const references = Object.entries(story.references ?? {}).filter(([key]) => key !== 'game_ids')
  const hasEvidence = story.source_game_ids.length > 0 || references.length > 0
  if (!hasEvidence) return <span className="muted">No linked evidence</span>
  return <details className="story-evidence">
    <summary>Evidence · {story.source_game_ids.length + references.reduce((total, [, value]) => total + (Array.isArray(value) ? value.length : 1), 0)} records</summary>
    {story.source_game_ids.length > 0 && <div className="evidence-row"><strong>Recorded games</strong><div className="evidence-links">{story.source_game_ids.map(id => <Link key={id} to={`/games/${id}`}>Game {id}</Link>)}</div></div>}
    {references.map(([key, value]) => <div className="evidence-row" key={key}><strong>{key.replaceAll('_', ' ')}</strong><span>{Array.isArray(value) ? value.join(', ') || 'None recorded' : value}</span></div>)}
  </details>
}

function StoryCard({story, featured = false}: {story: Story; featured?: boolean}) {
  const {league} = useLeague()
  const cache = useQueryClient()
  const recap = story.recap
  const generate = useMutation({
    mutationFn: () => request<Recap>(`/leagues/${league!.id}/stories/${story.id}/recap`, {method: 'POST'}),
    onSettled: () => cache.invalidateQueries({queryKey: ['newsroom', league?.id]}),
  })

  return <article className={`broadcast-story ${featured ? 'featured' : ''}`}>
    <div className="broadcast-story-top"><span className="status-pill">{recap ? recap.phase.replaceAll('_', ' ') : storyLabel(story.source)}</span><span className="eyebrow">Season {story.season}</span></div>
    <h3>{recap?.title || story.title}</h3>
    <p>{recap?.subtitle || story.body}</p>
    {recap && <details className="recap-reader">
      <summary>Read recap and results</summary>
      {recap.status === 'pending' && <p role="status">The broadcast desk is writing this recap.</p>}
      {recap.status === 'failed' && <p>{recap.error || 'Commentary is unavailable. The recorded results are below.'}</p>}
      {recap.status === 'unavailable' && <p>Connect a provider in <Link className="text-link" to="/ai">Scouting &amp; stories</Link> to generate commentary.</p>}
      {recap.status !== 'complete' && recap.status !== 'pending' && <button className="button subtle" disabled={generate.isPending} onClick={() => generate.mutate()}>{generate.isPending ? 'Requesting commentary…' : recap.status === 'failed' ? 'Retry commentary' : 'Generate commentary'}</button>}
      {generate.error && <p className="form-error" role="alert">{generate.error.message}</p>}
      {recap.opening && <p className="recap-opening">{recap.opening}</p>}
      {recap.sections?.map((section, index) => <section key={index}><h4>{section.heading}</h4><p>{section.body}</p></section>)}
      {!!recap.predictions?.length && <section><h4>Commentator predictions</h4><ul>{recap.predictions.map((prediction, index) => <li key={index}>{prediction}</li>)}</ul></section>}
      {recap.closing && <p>{recap.closing}</p>}
      {recap.tables?.map((table, index) => <RecapTable key={index} table={table}/>) }
    </details>}
    <StoryEvidence story={story}/>
  </article>
}

export function Newsroom() {
  const {league, isPending, error} = useLeague()
  const cache = useQueryClient()
  const previousJobs = useRef('')
  const {hash} = useLocation()
  useEffect(() => {
    if (hash === '#recap-archive' || hash === '#headlines') {
      document.getElementById(hash.slice(1))?.scrollIntoView?.()
    }
  }, [hash, league?.id, isPending])
  const [offset, setOffset] = useState(0)
  const [control, setControl] = useState<'season' | 'offseason'>()
  const [teamFilter, setTeamFilter] = useState('')
  const [recapPhase, setRecapPhase] = useState('')
  const [recapSeason, setRecapSeason] = useState('')
  const jobs = useQuery({
    queryKey: ['jobs', league?.id],
    queryFn: () => jobsAPI.list(league!.id),
    enabled: !!league,
    refetchInterval: query => query.state.data?.some(job => ['queued', 'running'].includes(job.status)) ? 2000 : false,
  })
  const activeJob = jobs.data?.find(job => ['queued', 'running'].includes(job.status))
  useEffect(() => {
    const signature = jobs.data?.map(job => `${job.id}:${job.status}`).join(',') ?? ''
    if (previousJobs.current && signature !== previousJobs.current) {
      void cache.invalidateQueries({queryKey: ['newsroom', league?.id]})
      void cache.invalidateQueries({queryKey: ['activity']})
    }
    previousJobs.current = signature
  }, [cache, jobs.data, league?.id])
  const stories = useQuery({queryKey: ['newsroom', league?.id, 'headlines'], queryFn: () => request<Story[]>(`/leagues/${league!.id}/stories?limit=20`), enabled: !!league, refetchInterval: query => query.state.data?.some(recapIsProcessing) ? 3000 : false})
  const rivalries = useQuery({queryKey: ['rivalries', league?.id], queryFn: () => request<Rivalry[]>(`/leagues/${league!.id}/rivalries`), enabled: !!league})
  const teams = useQuery({queryKey: ['franchises', league?.id], queryFn: () => api.franchises(league!.id), enabled: !!league})
  const name = (id: number) => teams.data?.find(team => team.id === id)?.name ?? `Franchise ${id}`
  const followedTeam = teams.data?.find(team => String(team.id) === teamFilter)
  const latest = stories.data?.slice(0, 3) ?? []
  const archiveParams = new URLSearchParams({offset: String(offset), limit: '20'})
  if (recapPhase) archiveParams.set('recap_phase', recapPhase)
  if (/^[1-9][0-9]*$/.test(recapSeason)) archiveParams.set('recap_season', recapSeason)
  const archive = useQuery({
    queryKey: ['newsroom', league?.id, 'archive', archiveParams.toString()],
    queryFn: () => request<Story[]>(`/leagues/${league!.id}/stories?${archiveParams}`),
    enabled: !!league,
    refetchInterval: query => query.state.data?.some(recapIsProcessing) ? 3000 : false,
  })
  const recorded = stories.data?.filter(story => story.source === 'Recorded league events') ?? []

  return <State loading={isPending} error={error}>
    <div className="sport-page newsroom-page">
      <PageHeader title="Newsroom" label="LEAGUE BROADCAST DESK">Headlines and rivalries drawn from your league's records.</PageHeader>
      {!league ? <section className="surface-card"><Empty title="Create your league first" action={<Link to="/overview" className="button primary">Set up league</Link>}>Reports appear after game results and league activity have been recorded.</Empty></section> : <>
        <section className="hero-card newsroom-hero">
          <div><span className="eyebrow">SEASON {league.current_season} · {league.current_phase.replaceAll('_', ' ').toUpperCase()}</span><h2>Your league, as it happens.</h2><p>Recorded results and reviewed stories live together here, with the evidence each report uses.</p></div>
          <Link className="action-card" to="/season"><Newspaper size={17}/> Open season center <ArrowRight size={16}/></Link>
        </section>

        <section className="surface-card">
          <header><h2>League controls</h2><Link className="text-link" to="/overview">League overview</Link></header>
          <div className="recap-controls">
            <button className="button subtle" aria-expanded={control === 'season'} onClick={() => setControl(control === 'season' ? undefined : 'season')}>Season and playoffs</button>
            <button className="button subtle" aria-expanded={control === 'offseason'} onClick={() => setControl(control === 'offseason' ? undefined : 'offseason')}>Offseason</button>
            {activeJob && <span className="status-pill" role="status">{activeJob.kind.replaceAll('_', ' ')} · {activeJob.status}</span>}
          </div>
          {control === 'season' && <div className="recap-controls-body"><Season/></div>}
          {control === 'offseason' && <div className="recap-controls-body"><Offseason/></div>}
        </section>

        <section id="headlines" className="newsroom-section surface-card">
          <State loading={stories.isPending} error={stories.error}>
            <header className="card-heading"><div><span className="eyebrow">LATEST REPORTS</span><h2>Headlines</h2></div><span className="status-pill">{latest.length} ON THIS PAGE</span></header>
            {latest.length ? <div className="headline-grid">{latest.map((story, index) => <StoryCard key={story.id} story={story} featured={index === 0}/>)}</div> : <Empty title="No headlines yet">Completed game and offseason workflows will save reports from recorded league events. Reviewed stories appear here after approval.</Empty>}
          </State>
        </section>

        <section className="newsroom-grid">
          <section className="surface-card facts-desk">
            <header className="card-heading"><div><span className="eyebrow">FROM THE OFFICIAL RECORD</span><h2>Recorded facts</h2></div><span className="status-pill ready">OFFICIAL RECORD</span></header>
            <State loading={stories.isPending} error={stories.error}>{recorded.length ? <div className="fact-list">{recorded.slice(0, 4).map(story => <article key={story.id}><span className="eyebrow">SEASON {story.season} · {story.source}</span><p>{story.body}</p><StoryEvidence story={story}/></article>)}</div> : <Empty title="No recorded reports yet">Play and complete a season phase to create fact-based reports. This area never invents scores or standings.</Empty>}</State>
          </section>

          <section className="surface-card rivalry-desk">
            <header className="card-heading"><div><span className="eyebrow">MEETINGS & MOVES</span><h2>Rivalry watch</h2></div><Swords size={17}/></header>
            <State loading={rivalries.isPending || teams.isPending} error={rivalries.error || teams.error}>{rivalries.data?.length ? <div className="rivalry-list">{rivalries.data.slice(0, 6).map(pair => <article className="rivalry-card" key={pair.franchise_ids.join('-')}>
              <div className="rivalry-teams">{pair.franchise_ids.map((id, index) => <span key={id}>{index > 0 && <span className="versus">VS</span>}<Link to={`/franchises/${id}`}>{name(id)}</Link></span>)}</div>
              <div className="rivalry-stats"><span><strong>{pair.playoff_meetings}</strong> playoff series</span><span><strong>{pair.championship_meetings}</strong> finals</span><span><strong>{pair.completed_trades}</strong> trades</span></div>
              <details className="story-evidence"><summary>Inspect rivalry evidence</summary><p>Completed playoff series: {pair.series_ids.join(', ') || 'None recorded'}</p><p>Completed trades: {pair.trade_ids.join(', ') || 'None recorded'}</p><div className="evidence-links"><Link to="/season">Season records</Link><Link to="/trades">Trade history</Link><Link to="/history">Full league history</Link></div></details>
            </article>)}</div> : <Empty title="Rivalries develop over time">Playoff meetings and completed trades create the record between teams.</Empty>}</State>
          </section>
        </section>

        <section className="surface-card">
          <header><h2>Team updates</h2><label>Follow <select value={teamFilter} onChange={event => setTeamFilter(event.target.value)}>
            <option value="">All teams</option>{teams.data?.map(team => <option key={team.id} value={team.id}>{team.name}</option>)}
          </select></label></header>
          {followedTeam && <Link className="recap-followed-team" to={`/franchises/${followedTeam.id}`}>
            <span className="team-monogram" style={{background: followedTeam.primary_color, color: followedTeam.secondary_color}}>
              {followedTeam.logo_path ? <img src={assetUrl(followedTeam.logo_path)} alt=""/> : followedTeam.abbreviation}
            </span>
            {followedTeam.name} <ArrowRight size={16}/>
          </Link>}
          <ActivityFeed key={`${league.id}:${teamFilter}`} scope={teamFilter ? 'franchises' : 'leagues'} id={teamFilter ? Number(teamFilter) : league.id}/>
        </section>

        <details id="recap-archive" className="history-drawer surface-card" open={hash === '#recap-archive' || undefined}>
          <summary><span><span className="eyebrow">ARCHIVE</span><strong>Browse all league stories</strong></span><span className="status-pill">PAGE {offset / 20 + 1}</span></summary>
          <div className="archive-stories"><div className="recap-controls">
            <label>Season <input type="number" min={1} value={recapSeason} onChange={event => {setRecapSeason(event.target.value); setOffset(0)}} placeholder="All seasons"/></label>
            <label>Phase <select value={recapPhase} onChange={event => {setRecapPhase(event.target.value); setOffset(0)}}>
              <option value="">All stories</option><option value="regular">Regular season</option><option value="playoffs">Playoffs</option><option value="offseason">Offseason</option>
            </select></label>
          </div><State loading={archive.isPending} error={archive.error}>{archive.data?.length ? archive.data.map(story => <StoryCard key={story.id} story={story}/>) : <Empty title="No matching stories on this page">New reports appear here as league events are recorded and stories are approved.</Empty>}</State><Pagination offset={offset} count={archive.data?.length ?? 0} onChange={setOffset}/></div>
        </details>
      </>}
    </div>
  </State>
}
