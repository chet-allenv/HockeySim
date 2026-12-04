import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { seasonsAPI } from '../api/seasons'
import { managementAPI } from '../api/management'
import { jobsAPI } from '../api/jobs'
import { Empty, PageHeader, State, humanize } from '../components/ui'
import { useLeague } from '../hooks/useLeague'
import { ConferenceAssignments } from '../features/ConferenceAssignments'
import { SeasonCalendar } from '../features/SeasonCalendar'
import { PlayoffBracket } from '../features/PlayoffBracket'
import { Pagination } from '../components/Pagination'
import '../styles/season-center.css'

function MissingRosterBriefs({teams}: {teams: {id: number; name: string}[]}) {
  if (!teams.length) return null
  return <p className="form-error">{teams.length} active franchises have no roster identity brief, so AI only has their name and broad universe label. Add guidance before generating: {teams.map((team, index) => <span key={team.id}>{index ? ', ' : ''}<Link className="text-link" to={`/franchises/${team.id}`}>{team.name}</Link></span>)}.</p>
}

export function Season() {
  const {league, isPending, error} = useLeague()
  const cache = useQueryClient()
  const [view, setView] = useState<'overview' | 'calendar' | 'standings' | 'playoffs' | 'schedule' | 'players'>('overview')
  const [selected, setSelected] = useState<number>()
  const [competition, setCompetition] = useState('regular')
  const [leaderSearch, setLeaderSearch] = useState('')
  const [injurySearch, setInjurySearch] = useState('')
  const [injuryTeam, setInjuryTeam] = useState('')
  const [injuryOffset, setInjuryOffset] = useState(0)
  const [offset, setOffset] = useState(0)
  const [seed, setSeed] = useState(42)
  const jobs = useQuery({queryKey: ['jobs', league?.id], queryFn: () => jobsAPI.list(league!.id), enabled: !!league, refetchInterval: query => query.state.data?.some(job => ['queued', 'running'].includes(job.status)) ? 1000 : false})
  const phaseJobs = jobs.data?.filter(job => job.season === league?.current_season && ['regular', 'playoffs'].includes(job.kind)) ?? []
  const activeJob = jobs.data?.find(job => ['queued', 'running'].includes(job.status))
  const foundingJob = jobs.data?.find(job => job.kind === 'founding_rosters' && job.season === league?.current_season)
  const trackedJobs = jobs.data?.filter(job => job.season === league?.current_season)
  const previousJobState = useRef('')
  useEffect(() => {
    const state = (trackedJobs ?? []).map(job => `${job.id}:${job.status}`).join(',')
    if (previousJobState.current && previousJobState.current !== state) void cache.invalidateQueries({predicate: query => query.queryKey[0] !== 'jobs'})
    previousJobState.current = state
  }, [jobs.data, cache])
  const seasons = useQuery({queryKey: ['seasons', league?.id], queryFn: () => seasonsAPI.seasons(league!.id), enabled: !!league})
  const operations = useQuery({queryKey: ['operations', league?.id], queryFn: () => seasonsAPI.operations(league!.id), enabled: !!league, refetchInterval: activeJob ? 1000 : false})
  const teams = useQuery({queryKey: ['franchises', league?.id], queryFn: () => api.franchises(league!.id), enabled: !!league})
  const validation = useQuery({queryKey: ['validation', league?.id], queryFn: () => api.validation(league!.id), enabled: !!league})
  const players = useQuery({queryKey: ['players'], queryFn: api.players})
  const aiStatus = useQuery({queryKey: ['ai-status', league?.id], queryFn: () => managementAPI.aiStatus(league!.id), enabled: !!league})
  const season = seasons.data?.find(s => s.season === selected) ?? seasons.data?.[0]
  const currentSeason = seasons.data?.find(s => s.season === league?.current_season)
  const playoffsReady = !!currentSeason && ['regular_complete', 'playoffs_running'].includes(currentSeason.status)
  useEffect(() => {
    if (currentSeason?.status === 'regular_running') setView('calendar')
    if (currentSeason?.status === 'playoffs_running') setView('playoffs')
  }, [currentSeason?.status])
  const ranking = useQuery({queryKey: ['standings', league?.id, season?.season], queryFn: () => seasonsAPI.standings(league!.id, season!.season), enabled: !!season && !!league})
  const statistics = useQuery({queryKey: ['statistics', league?.id, season?.season, competition], queryFn: () => seasonsAPI.statistics(league!.id, season!.season, competition), enabled: !!season && !!league})
  const games = useQuery({queryKey: ['games', league?.id, season?.season, competition, offset], queryFn: () => seasonsAPI.games(league!.id, season!.season, competition, offset), enabled: !!season && !!league})
  const playoffs = useQuery({queryKey: ['playoffs', league?.id, season?.season], queryFn: () => seasonsAPI.playoffs(league!.id, season!.season), enabled: !!season && !!league})
  const injuries = useQuery({queryKey: ['injuries', league?.id], queryFn: () => seasonsAPI.injuries(league!.id), enabled: !!league})
  const goalieIds = new Set(players.data?.filter(player => player.primary_position === 'G').map(player => player.id) ?? [])
  const skaterLeaders = statistics.data?.filter(row => !goalieIds.has(row.player_id) && (players.data?.find(player => player.id === row.player_id)?.name ?? '').toLowerCase().includes(leaderSearch.toLowerCase())).slice(0, 10) ?? []
  const goalieLeaders = (statistics.data?.filter(row => goalieIds.has(row.player_id) && (players.data?.find(player => player.id === row.player_id)?.name ?? '').toLowerCase().includes(leaderSearch.toLowerCase())) ?? [])
    .sort((a, b) => b.save_percentage - a.save_percentage || b.wins - a.wins)
    .slice(0, 10)
  const filteredInjuries = (injuries.data ?? []).filter(injury => (players.data?.find(player => player.id === injury.player_id)?.name ?? '').toLowerCase().includes(injurySearch.toLowerCase()) && (!injuryTeam || String(injury.franchise_id) === injuryTeam))
  const injuryRows = filteredInjuries.slice(injuryOffset, injuryOffset + 10)
  const run = useMutation({mutationFn: (action: 'regular' | 'playoffs') => {
    if (!league) throw new Error('Create a league first.')
    const existing = phaseJobs.find(job => job.kind === action)
    if (existing?.can_resume) return jobsAPI.resume(league.id, existing.id)
    return jobsAPI.phase(league.id, action, league.current_season, seed, crypto.randomUUID())
  }, onSuccess: async () => {await cache.invalidateQueries()}})
  const jobAction = useMutation({mutationFn: ({id, action}: {id: number; action: 'resume' | 'cancel'}) => jobsAPI[action](league!.id, id), onSuccess: async () => {await cache.invalidateQueries()}})
  const activeTeams = teams.data?.filter(team => team.active) ?? []
  const teamsMissingRosterBriefs = activeTeams.filter(team => !team.description.trim())
  const foundingReady = activeTeams.length === 16 && activeTeams.every(team => team.roster_count >= 6 && !!team.general_manager_id)
  const emptyTeams = activeTeams.filter(team => team.roster_count === 0 && !team.general_manager_id)
  const nextTeam = emptyTeams[0]
  const needsFounding = league?.current_phase === 'setup' && activeTeams.length === 16 && !!nextTeam
  const draftKey = `hockeysim:founding-review:${league?.id}:${league?.current_season}:${nextTeam?.id}`
  const [savedDraft, setSavedDraft] = useState<{key: string; id: number}>()
  const [feedback, setFeedback] = useState('')
  const draftId = savedDraft?.key === draftKey ? savedDraft.id : Number(localStorage.getItem(draftKey))
  const draftQuery = useQuery({
    queryKey: ['founding-draft', league?.id, draftId],
    queryFn: () => managementAPI.savedAIRequest(league!.id, draftId),
    enabled: !!league && !!draftId && needsFounding,
  })
  const draft = draftQuery.data?.status === 'complete' && !draftQuery.data.result?.founding_approved ? draftQuery.data : undefined
  const pack = draft?.result?.founding_rosters?.find(item => item.franchise_id === nextTeam?.id)

  const generateFounding = useMutation({
    mutationFn: () => {
      if (!league || !nextTeam || activeJob) throw new Error('Wait for the active job to finish and select an empty founding team.')
      return managementAPI.aiGenerate(league.id, 'founding_rosters', nextTeam.id, feedback.trim())
    },
    onSuccess: async result => {
      localStorage.setItem(draftKey, String(result.usage_id))
      cache.setQueryData(['founding-draft', league?.id, result.usage_id], {
        id: result.usage_id, status: 'complete', result: result.content,
      })
      setSavedDraft({key: draftKey, id: result.usage_id})
      await cache.invalidateQueries({queryKey: ['ai-usage', league?.id]})
    },
  })
  const approveFounding = useMutation({
    mutationFn: (usageId: number) => managementAPI.approveFoundingRosters(league!.id, usageId),
    onSuccess: async () => {
      localStorage.removeItem(draftKey)
      setSavedDraft(undefined)
      setFeedback('')
      generateFounding.reset()
      await cache.invalidateQueries()
    },
  })
  const name = (id: number) => teams.data?.find(t => t.id === id)?.name ?? `Franchise ${id}`
  const phaseLabel = league ? humanize(league.current_phase) : 'League setup'
  const completedRosters = activeTeams.filter(team => team.roster_count >= 6 && !!team.general_manager_id).length
  const phase = league?.current_phase
  const validSeed = Number.isSafeInteger(seed) && seed >= 0
  const regularReady = validation.data?.ready && (phase !== 'offseason' || !currentSeason)
    && !['regular_complete', 'playoffs_running', 'playoffs_complete', 'offseason_running', 'offseason_complete'].includes(currentSeason?.status ?? '')
    && validSeed
  // Advancing the offseason increments current_season before a LeagueSeason
  // row exists for the new year. In that gap the league phase is still
  // "offseason", but the next action is to start the regular season.
  const offseasonReady = (!!currentSeason && phase === 'offseason')
    || ['playoffs_complete', 'offseason_running', 'offseason_complete'].includes(currentSeason?.status ?? '')
  const nextAction = offseasonReady
    ? <Link className="button primary" to="/offseason">Open offseason</Link>
    : activeJob
      ? <p role="status">{humanize(activeJob.kind)} is {humanize(activeJob.status).toLowerCase()}.</p>
        : phase === 'setup' && !foundingReady && !needsFounding && !validation.data?.ready
        ? <Link className="button primary" to="/franchises">Finish team setup</Link>
        : phase === 'setup' && needsFounding
          ? <a className="button primary" href="#founding-rosters">{pack ? 'Review founding roster' : 'Set up founding rosters'}</a>
          : phase === 'setup' && !validation.data?.ready
            ? <Link className="button primary" to="/rules">Review rules</Link>
            : playoffsReady
              ? <button className="button primary" onClick={() => setView('playoffs')}>Open playoff bracket</button>
              : phase === 'regular_season'
                ? <button className="button primary" onClick={() => setView('calendar')}>Open season calendar</button>
                : <button className="button primary" disabled={!regularReady} onClick={() => setView('calendar')}>{currentSeason ? 'Open season calendar' : 'Start season calendar'}</button>
  return <State loading={isPending || (!!league && seasons.isPending)} error={error || seasons.error || validation.error || teams.error}>
    <div className="sport-page season-page">
      {!league ? <Empty title="Your league comes first." action={<Link className="button primary" to="/settings">Create your league</Link>}>Set up your league before scheduling games.</Empty> : <>
        <PageHeader label={league.name} title={`Season ${league.current_season}`}>{phaseLabel}</PageHeader>
        <nav className="season-views" aria-label="Season views">
          {(['overview', 'calendar', 'standings', 'playoffs', 'schedule', 'players'] as const).map(item =>
            <button type="button" key={item} aria-pressed={view === item} onClick={() => setView(item)}>{humanize(item)}</button>
          )}
        </nav>
        {view === 'overview' && <>
          <section className="season-next surface-card">
            <div><h2>Next step</h2>{phase === 'setup' && <p>{completedRosters} of 16 teams have a roster and GM.</p>}</div>
            {nextAction}
          </section>
        {league.current_phase === 'setup' && <details className="surface-card season-setup-card"><summary>Conference alignment</summary>
          <div className="section-heading"><div><span className="eyebrow">LEAGUE SETUP</span><h2>Build your teams</h2><p>Set your conferences and review the founding rosters before the first season.</p></div><Link className="text-link" to="/franchises">Franchise directory →</Link></div>
          <ConferenceAssignments/>
        </details>}

        {needsFounding && nextTeam && <section className="surface-card founding-card" id="founding-rosters">
          <div className="section-heading"><div><h2>Founding rosters</h2><p>{16 - emptyTeams.length} of 16 teams have started setup. Next up: {nextTeam.name}.</p></div></div>
          <div className="management-body">
            <MissingRosterBriefs teams={teamsMissingRosterBriefs.filter(team => team.id === nextTeam.id)}/>
            {foundingJob?.can_cancel && activeJob?.id === foundingJob.id && <button className="button subtle" disabled={jobAction.isPending || foundingJob.cancel_requested} onClick={() => jobAction.mutate({id: foundingJob.id, action: 'cancel'})}>Cancel previous bulk generation</button>}
            {pack && draft && <>
              <h3>{nextTeam.name}</h3>
              <p>GM: {pack.general_manager.character_name} ? {pack.general_manager.archetype}</p>
              <div className="table-wrap"><table>
                <thead><tr><th>Slot</th><th>Player</th><th>Position</th><th>Overall</th><th>Potential</th></tr></thead>
                <tbody>{pack.players.map(player => <tr key={player.assigned_position}><td>{player.assigned_position}</td><td>{player.name}</td><td>{player.primary_position}</td><td>{player.overall_rating}</td><td>{player.potential_rating}</td></tr>)}</tbody>
              </table></div>
              <button className="button primary" disabled={approveFounding.isPending || generateFounding.isPending || !!activeJob} onClick={() => approveFounding.mutate(draft.id)}>Accept roster and GM</button>
              <label>What should change? <textarea maxLength={1000} value={feedback} onChange={event => setFeedback(event.target.value)} placeholder="Optional feedback for the next proposal"/></label>
            </>}
            <div className="management-actions">
              <button className={`button ${pack ? 'subtle' : 'primary'}`} disabled={!aiStatus.data?.configured || draftQuery.isFetching || generateFounding.isPending || approveFounding.isPending || !!activeJob} onClick={() => generateFounding.mutate()}>
                {generateFounding.isPending ? 'Generating?' : pack ? 'Regenerate this roster' : 'Generate founding roster'}
              </button>
              {!aiStatus.data?.configured && <Link className="text-link" to="/ai">Connect ChatGPT</Link>}
            </div>
            {(generateFounding.error || approveFounding.error || draftQuery.error) && <p role="alert" className="form-error">{(generateFounding.error ?? approveFounding.error ?? draftQuery.error)?.message}</p>}
          </div>
        </section>}

        <section className="surface-card season-controls-card">
          <div className="section-heading"><div><span className="eyebrow">SEASON MODE</span><h2>Season controls</h2><p>Regular-season games advance from the calendar. Playoffs remain a separate phase.</p></div><span className="status-pill">{phaseLabel}</span></div>
          <details className="season-options"><summary>Simulation settings</summary>
            <div className="management-actions season-control-actions">
              <label>Random seed<input type="number" min={0} max={Number.MAX_SAFE_INTEGER} value={seed} onChange={event => setSeed(Number(event.target.value))}/></label>
              <Link className="text-link" to="/rules">Rules & calibration</Link>
            </div>
          </details>
          {league.current_phase === 'setup' && !validation.data?.ready && <p className="muted">Before the first season, assign two conferences of eight, complete the rules review, and approve engine calibration.</p>}
          {run.isPending && <p role="status" className="simulation-status">Starting the saved playoff job. Progress remains available when you return.</p>}
          {run.error && <p role="alert" className="form-error">{run.error.message}</p>}
          <State loading={jobs.isPending} error={jobs.error}><div className="job-list">{phaseJobs.map(job => <article className="surface-card job-card" key={job.id}><div><span className="status-pill">{humanize(job.status)}</span><h3>{humanize(job.kind)}</h3><p role="status">{humanize(job.stage)} · {job.progress}%{job.cancel_requested ? ' · Cancelling at the next game boundary' : ''}</p><progress aria-label={`${humanize(job.kind)} progress`} value={job.progress} max={100}/>{job.error && <p role="alert" className="form-error">{job.error}</p>}</div><div className="management-actions">{job.can_resume && <button className="button primary" disabled={jobAction.isPending || !!activeJob} onClick={() => jobAction.mutate({id: job.id, action: 'resume'})}>Resume</button>}{job.can_cancel && <button className="button subtle" disabled={jobAction.isPending || job.cancel_requested} onClick={() => jobAction.mutate({id: job.id, action: 'cancel'})}>Cancel</button>}</div></article>)}</div></State>
          {jobAction.error && <p role="alert" className="form-error">{jobAction.error.message}</p>}
          <details className="operation-history"><summary>Recent commissioner actions</summary><State loading={operations.isPending} error={operations.error}><div className="operation-results">{operations.data?.slice(0, 4).map(op => <p key={op.id}><strong>Season {op.season} {op.action}: {op.status}</strong>{typeof op.result.message === 'string' && <span> · {op.result.message}</span>}</p>)}</div></State></details>
        </section>

        {currentSeason && ['regular_complete', 'playoffs_running', 'playoffs_complete', 'offseason_running', 'offseason_complete'].includes(currentSeason.status) && <section className="surface-card season-story-card">
          <div className="section-heading"><div><h2>Read the latest recap</h2><p>See the commentary and recorded results in the Newsroom.</p></div><Link className="button primary" to="/newsroom#headlines">View recaps</Link></div>
        </section>}

        </>}
        {view === 'calendar' && league && <>
          <SeasonCalendar leagueId={league.id} season={league.current_season} teams={activeTeams} seed={seed} currentDate={league.current_date ?? `${1999 + league.current_season}-09-01`} seasonExists={!!currentSeason} canAdvance={!!validation.data?.ready && !activeJob && ['setup', 'offseason', 'regular_season'].includes(phase ?? '') && (!currentSeason || currentSeason.status === 'regular_running')}/>
          {currentSeason?.status === 'regular_complete' && <section className="surface-card season-next"><div><span className="eyebrow">REGULAR SEASON COMPLETE</span><h2>Playoff time</h2><p>The field is set. Open the bracket to see the matchups.</p></div><button className="button primary" onClick={() => setView('playoffs')}>Open playoff bracket</button></section>}
        </>}
        {view !== 'overview' && view !== 'calendar' && (season ? <>
          <section className="season-browser surface-card"><div className="section-heading"><div><span className="eyebrow">LEAGUE ARCHIVE</span><h2>Season record</h2></div><div className="season-filters"><label>Season<select aria-label="Season" value={season.season} onChange={event => {setSelected(Number(event.target.value)); setOffset(0)}}>{seasons.data?.map(s => <option key={s.id} value={s.season}>Season {s.season} · {humanize(s.status)}</option>)}</select></label><label>Competition<select aria-label="Competition" value={competition} onChange={event => {setCompetition(event.target.value); setOffset(0)}}><option value="regular">Regular season</option><option value="playoffs">Playoffs</option></select></label><span className="status-pill">Seed {season.random_seed} · Engine {season.engine_version}</span></div></div>
            {season.champion_franchise_id && <div className="champion-card"><span className="eyebrow">SEASON {season.season} CHAMPION</span><h3>{name(season.champion_franchise_id)}</h3></div>}
          </section>
          {view === 'standings' && <section className="surface-card"><div className="section-heading"><div><span className="eyebrow">TABLES</span><h2>Standings</h2></div><span className="status-pill">EVENT-BASED</span></div><State loading={ranking.isPending || teams.isPending} error={ranking.error || teams.error}><div className="table-wrap"><table><thead><tr>{['Franchise', 'GP', 'W', 'L', 'OTL', 'PTS', 'GF', 'GA', 'DIFF'].map(h => <th key={h}>{h}</th>)}</tr></thead><tbody>{ranking.data?.map(row => <tr key={row.franchise_id}><td><Link to={`/franchises/${row.franchise_id}`}>{name(row.franchise_id)}</Link></td>{[row.games, row.wins, row.losses, row.overtime_losses, row.points, row.goals_for, row.goals_against, row.goal_difference].map((v, i) => <td key={i}>{v}</td>)}</tr>)}</tbody></table></div></State></section>}
          {view === 'playoffs' && <PlayoffBracket series={playoffs.data ?? []} teams={activeTeams} action={currentSeason?.status === 'regular_complete' ? <div className="bracket-start-action"><button className="button primary" disabled={run.isPending} onClick={() => run.mutate('playoffs')}>{run.isPending ? 'Preparing bracket…' : 'Set playoff bracket'}</button>{run.error && <p role="alert" className="form-error">{run.error.message}</p>}</div> : undefined}/>}
          {view === 'players' && <>
            <section className="surface-card"><label>Find a player<input aria-label="Filter season leaders by player" value={leaderSearch} onChange={event => setLeaderSearch(event.target.value)} placeholder="Search skater or goalie"/></label><p className="muted">Search within {humanize(competition)} stats for Season {season?.season}.</p></section>
            <section className="surface-card"><div className="section-heading"><div><span className="eyebrow">PLAYER LEADERS</span><h2>Top 10 skaters</h2></div><span className="status-pill">{humanize(competition)} · POINTS</span></div><State loading={statistics.isPending || players.isPending} error={statistics.error || players.error}>{skaterLeaders.length ? <div className="table-wrap"><table><thead><tr>{['Player', 'GP', 'G', 'A', 'PTS', 'SOG', 'PIM'].map(h => <th key={h}>{h}</th>)}</tr></thead><tbody>{skaterLeaders.map(row => <tr key={row.player_id}><td><Link to={`/players/${row.player_id}`}>{players.data?.find(p => p.id === row.player_id)?.name ?? `Player ${row.player_id}`}</Link></td>{[row.games, row.goals, row.assists, row.points, row.shots, row.penalty_minutes].map((v, i) => <td key={i}>{v}</td>)}</tr>)}</tbody></table></div> : <Empty title="No skater stats yet.">Totals appear after games are recorded.</Empty>}</State></section>
            <section className="surface-card"><div className="section-heading"><div><span className="eyebrow">GOALTENDING LEADERS</span><h2>Top 10 goalies</h2></div><span className="status-pill">{humanize(competition)} · SAVE %</span></div><State loading={statistics.isPending || players.isPending} error={statistics.error || players.error}>{goalieLeaders.length ? <div className="table-wrap"><table><thead><tr>{['Player', 'GP', 'W', 'SV', 'GA', 'SV%'].map(h => <th key={h}>{h}</th>)}</tr></thead><tbody>{goalieLeaders.map(row => <tr key={row.player_id}><td><Link to={`/players/${row.player_id}`}>{players.data?.find(p => p.id === row.player_id)?.name ?? `Player ${row.player_id}`}</Link></td>{[row.games, row.wins, row.saves, row.goals_allowed, row.shots_against ? row.save_percentage.toFixed(3) : '—'].map((v, i) => <td key={i}>{v}</td>)}</tr>)}</tbody></table></div> : <Empty title="No goalie stats yet.">Totals appear after games are recorded.</Empty>}</State></section>
          </>}
          {view === 'schedule' && <section className="surface-card"><div className="section-heading"><div><span className="eyebrow">GAME LOG</span><h2>Schedule & results</h2></div><span className="status-pill">{humanize(competition)}</span></div><State loading={games.isPending} error={games.error}><div className="game-scoreboard-list">{games.data?.map(game => <article className="game-scoreboard" key={game.id}><span className="eyebrow"><Link to={`/games/${game.id}`}>{game.scheduled_date ?? `GAME ${game.game_number}`}</Link></span><div className="team-identity"><span>{name(game.home_franchise_id)}</span><strong>{game.home_goals === null ? '—' : game.home_goals}</strong></div><div className="team-identity"><span>{name(game.away_franchise_id)}</span><strong>{game.away_goals === null ? '—' : game.away_goals}</strong></div><span className="status-pill">{game.decision ? humanize(game.decision) : game.home_goals === null ? 'Scheduled' : 'Final'}</span></article>)}</div>{!games.data?.length && <Empty title="No games on this page.">Select a season or competition to browse the league schedule.</Empty>}<div className="activity-pagination"><button className="button subtle" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 25))}>Previous</button><span>Page {offset / 25 + 1}</span><button className="button subtle" disabled={games.data?.length !== 25} onClick={() => setOffset(offset + 25)}>Next</button></div></State></section>}
        </> : <section className="surface-card"><Empty title="The season is waiting." action={<Link className="button subtle" to="/rules">Review proposed rules</Link>}>Complete your founding setup and approve the rules before starting a season.</Empty></section>)}

        {view === 'players' && <section className="surface-card"><div className="section-heading"><div><span className="eyebrow">PLAYER AVAILABILITY</span><h2>Injury report</h2><p>Recorded injuries and recovery status.</p></div></div><State loading={injuries.isPending || players.isPending} error={injuries.error || players.error}><div className="roster-browser-controls"><label>Find player<input value={injurySearch} onChange={event => {setInjurySearch(event.target.value); setInjuryOffset(0)}} placeholder="Search injury report"/></label><label>Team<select value={injuryTeam} onChange={event => {setInjuryTeam(event.target.value); setInjuryOffset(0)}}><option value="">All teams</option>{teams.data?.map(team => <option key={team.id} value={team.id}>{team.name}</option>)}</select></label></div>{injuryRows.length ? <div className="table-wrap"><table><thead><tr><th>Player</th><th>Season</th><th>Franchise</th><th>Recovery</th></tr></thead><tbody>{injuryRows.map(injury => <tr key={injury.id}><td><Link to={`/players/${injury.player_id}`}>{players.data?.find(p => p.id === injury.player_id)?.name ?? `Player ${injury.player_id}`}</Link></td><td>{injury.season}</td><td>{name(injury.franchise_id)}</td><td><div>{injury.remaining_games ? `${injury.remaining_games} team games` : 'Recovered'}</div>{injury.injured_reserve && <span className="status-pill">INJURED RESERVE</span>}{injury.replacement_player_id && <small className="muted">Replacement: {players.data?.find(player => player.id === injury.replacement_player_id)?.name ?? 'Called up'}</small>}</td></tr>)}</tbody></table></div> : <Empty title="No injury reports match these filters">Try another player name or team.</Empty>}<Pagination offset={injuryOffset} count={filteredInjuries.length - injuryOffset} pageSize={10} label="Injury report pages" onChange={setInjuryOffset}/></State></section>}
      </>}
    </div>
  </State>
}
