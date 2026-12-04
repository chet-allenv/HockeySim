import { Link } from 'react-router-dom'
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import { CreateButton, Empty, PageHeader, Panel, State, humanize } from '../components/ui'
import { CreateForm } from '../features/CreateForm'
import { useLeague } from '../hooks/useLeague'
import { ExportButton } from './Dashboard'
import { ActivityFeed } from '../features/ActivityFeed'
import { Checkpoints } from '../features/Checkpoints'
import { HistoricalRecords } from '../features/HistoricalRecords'
import { seasonsAPI } from '../api/seasons'

export function Settings() {
  const {league, isPending, error} = useLeague()
  const [create, setCreate] = useState(false)
  const validation = useQuery({queryKey: ['validation', league?.id], queryFn: () => api.validation(league!.id), enabled: !!league})
  const rules = useQuery({queryKey: ['rules', league?.id], queryFn: () => seasonsAPI.rules(league!.id), enabled: !!league})
  const activeRules = rules.data?.find(rule => rule.status === 'approved')
  const gamesPerTeam = Number(activeRules?.proposal.regular_games ?? 40)
  return <State loading={isPending || (!!league && rules.isPending)} error={error || rules.error}><PageHeader label="COMMISSIONER TOOLS" title="League settings" action={<CreateButton onClick={() => setCreate(true)}>Create league</CreateButton>}>The foundation of your hockey universe.</PageHeader>{league ? <Panel title={league.name} label="CURRENT LEAGUE"><dl className="info-list"><div><dt>Season</dt><dd>{league.current_season}</dd></div><div><dt>Phase</dt><dd>{humanize(league.current_phase)}</dd></div><div><dt>League format</dt><dd>16 franchises · 2 conferences · {gamesPerTeam} games per team</dd></div><div><dt>Playoffs</dt><dd>4 qualifiers per conference · 3 best-of-seven rounds</dd></div></dl><div className="panel-bottom"><ExportButton id={league.id}/></div></Panel> : <Empty title="Name your league." action={<CreateButton onClick={() => setCreate(true)}>Create first league</CreateButton>}>The database is ready for a new history. No franchises or players are created automatically.</Empty>}
    {league && <Panel title="Setup validation" label="BEFORE THE FIRST PUCK DROPS"><State loading={validation.isPending} error={validation.error}><ul className="validation-list">{validation.data?.issues.map((issue, index) => <li key={`${issue.code}-${index}`}><span className="validation-dot"/><div><strong>{humanize(issue.code)}</strong><p>{issue.message}</p></div></li>)}</ul></State></Panel>}
    {league && <Checkpoints leagueId={league.id}/>}<Panel title="Application information" label="LOCAL-FIRST COMMISSIONER APPLICATION"><dl className="info-list"><div><dt>Application</dt><dd>Crossover Hockey League 2.0 · v0.1.0</dd></div><div><dt>Database</dt><dd>SQLite · authoritative local storage</dd></div><div><dt>AI integration</dt><dd>Optional explicit requests · no API key required for league operations</dd></div><div><dt>Simulation</dt><dd>Versioned, seeded event engine · commissioner-approved rules</dd></div></dl></Panel>{create && <CreateForm kind="league" close={() => setCreate(false)}/>}</State>
}

export function LeagueHistory() {
  const {league, isPending, error} = useLeague()
  return <State loading={isPending} error={error}><PageHeader label="THE RECORD BOOK" title="League history" action={<Link className="button subtle" to="/newsroom#recap-archive">Recap archive</Link>}>Every season deserves to be remembered.</PageHeader>{league ? <><HistoricalRecords key={league.id} leagueId={league.id}/><Panel title="Commissioner activity" label={league.name}><ActivityFeed key={league.id} scope="leagues" id={league.id} paged/></Panel></> : <Empty title="Greatness needs a first chapter.">Create a league to begin a lasting history.</Empty>}</State>
}
