import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { ArrowRight, Check, Download } from 'lucide-react'
import { api, downloadExport } from '../api/client'
import { useLeague } from '../hooks/useLeague'
import { CreateForm } from '../features/CreateForm'
import { ActivityFeed } from '../features/ActivityFeed'
import { CreateButton, Empty, PageHeader, Panel, State, humanize } from '../components/ui'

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
  const steps = [
    {title: 'Establish the league', detail: 'Name your league and open the commissioner office.', done: !!league, to: '/settings'},
    {title: 'Choose your sixteen franchises', detail: 'Two conferences. Eight franchises each.', done: summary.data?.franchise_count === 16, to: '/franchises'},
    {title: 'Appoint the general managers', detail: 'Give every franchise a character and a philosophy.', done: summary.data?.assigned_gm_count === 16, to: '/general-managers'},
    {title: 'Build the founding rosters', detail: 'Six starting positions, with room for three on the bench.', done: !!validation.data && !!teams.data?.length && !validation.data.issues.some(i => i.code === 'starting_lineup'), to: '/players'},
  ]
  return <State loading={isPending} error={error}>
    <PageHeader label="THE COMMISSIONER'S DESK" title="League overview" action={league ? <ExportButton id={league.id}/> : <CreateButton onClick={() => setCreate(true)}>Create league</CreateButton>}>A new era of hockey starts in your office.</PageHeader>
    <section className="league-banner"><div><span className="eyebrow">CROSSOVER HOCKEY LEAGUE / 2.0</span><h2>{league?.name ?? 'Every universe. One league.'}</h2><p>{league ? `Season ${league.current_season} · ${humanize(league.current_phase)} phase` : 'Build a league with the characters and worlds you choose.'}</p><span className="phase-pill"><span/>{league ? humanize(league.current_phase) : 'Ready to begin'}</span></div><div className="rink" aria-hidden="true"><div className="rink-center"/><div className="rink-circle left"/><div className="rink-circle right"/><span>CHL</span></div></section>
    {league && <State loading={summary.isPending} error={summary.error}><div className="metrics">{[
      ['Franchises', summary.data?.franchise_count, 'of 16 league places'], ['Active players', summary.data?.active_player_count, 'currently on league rosters'], ['General managers', summary.data?.assigned_gm_count, 'assigned to franchises'], ['Current season', league.current_season, `${humanize(league.current_phase)} phase`],
    ].map(([title, value, detail]) => <div className="metric" key={String(title)}><span>{title}</span><strong>{value ?? '—'}</strong><small>{detail}</small></div>)}</div></State>}
    <div className="dashboard-grid"><Panel title="Build your league" label="FOUNDING CHECKLIST"><div className="checklist">{steps.map((step, index) => <Link to={step.to} key={step.title} className="checklist-row"><span className={`step ${step.done ? 'done' : ''}`}>{step.done ? <Check size={16}/> : `0${index + 1}`}</span><div><h3>{step.title}</h3><p>{step.detail}</p></div><ArrowRight size={16}/></Link>)}</div>{!league && <div className="panel-bottom"><CreateButton onClick={() => setCreate(true)}>Establish your league</CreateButton></div>}</Panel>
      <Panel title="Setup status" label="LEAGUE READINESS"><State loading={!!league && validation.isPending} error={validation.error}><div className="readiness"><span className="status-label">{!league ? 'AWAITING FOUNDATION' : validation.data?.ready ? 'READY FOR THE NEXT PHASE' : 'REVIEW REQUIRED'}</span><h3>{league ? humanize(league.current_phase) : 'A blank scoresheet.'}</h3><p>{league ? 'Review league readiness, then open the Season Centre or offseason workspace to continue.' : 'Create your league to begin adding franchises, players, and general managers.'}</p>{league && <><div className="validation-count"><strong>{validation.data?.issues.length ?? '—'}</strong><span>setup items to review</span></div><Link to="/settings" className="text-link">Review validation <ArrowRight size={15}/></Link><Link to={league.current_phase === 'offseason' ? '/offseason' : '/season'} className="text-link">Open phase controls <ArrowRight size={15}/></Link></>}</div></State></Panel>
    </div>
    <div className="dashboard-grid"><Panel title="Franchise directory" label="THE LEAGUE" to="/franchises"><State loading={!!league && teams.isPending} error={teams.error}>{teams.data?.length ? <div className="mini-teams">{teams.data.slice(0, 4).map(team => <Link to={`/franchises/${team.id}`} key={team.id}><span className="team-monogram" style={{background: team.primary_color, color: team.secondary_color}}>{team.abbreviation}</span><div><strong>{team.name}</strong><small>{team.conference} · {team.character_universe}</small></div><ArrowRight size={15}/></Link>)}</div> : <Empty title="The ice is open.">Your commissioner-approved franchises will appear here.</Empty>}</State></Panel>
      <Panel title="Recent activity" label="FROM THE LEAGUE OFFICE" to={league ? '/history' : undefined}>{league ? <ActivityFeed key={league.id} scope="leagues" id={league.id}/> : <Empty title="History starts here.">Create a league to begin recording commissioner activity.</Empty>}</Panel></div>
    {create && <CreateForm kind="league" close={() => setCreate(false)}/>}
  </State>
}
