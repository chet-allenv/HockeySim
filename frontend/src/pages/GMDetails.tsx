import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { api, request } from '../api/client'
import { Empty, PageHeader, Panel, Portrait, State, humanize } from '../components/ui'
import { Pagination } from '../components/Pagination'
import type { Activity, GM } from '../types'

export function GMDetails() {
  const {id = ''} = useParams()
  const [offset, setOffset] = useState(0)
  const gm = useQuery({queryKey: ['gm', id], queryFn: () => request<GM>(`/general-managers/${id}`)})
  const tenures = useQuery({queryKey: ['gm-tenures', Number(id)], queryFn: () => api.gmTenures(Number(id))})
  const teams = useQuery({queryKey: ['all-franchises'], queryFn: () => api.franchises()})
  const activity = useQuery({queryKey: ['gm-activity', id, offset], queryFn: () => request<Activity[]>(`/general-managers/${id}/activity?offset=${offset}&limit=20`)})
  const former = useQuery({queryKey: ['player', String(gm.data?.former_player_id)], queryFn: () => api.player(String(gm.data!.former_player_id)), enabled: !!gm.data?.former_player_id})
  const teamName = (team: number) => teams.data?.find(item => item.id === team)?.name ?? `Franchise ${team}`
  const person = gm.data
  return <State loading={gm.isPending} error={gm.error}>{person && <>
    <Link className="back-link" to="/general-managers">← General manager directory</Link>
    <PageHeader title={person.character_name} label="EXECUTIVE PROFILE">{person.character_universe} · {humanize(person.job_status)}</PageHeader>
    <div className="identity-banner"><Portrait name={person.character_name} src={former.data?.portrait_path}/><div><h2>{person.archetype}</h2><p>{person.executive_experience} recorded executive seasons</p>{person.current_franchise_id && <Link to={`/franchises/${person.current_franchise_id}`}>{teamName(person.current_franchise_id)}</Link>}{person.former_player_id && <p><Link to={`/players/${person.former_player_id}`}>Explore the permanent playing career</Link></p>}</div></div>
    <Panel title="Public management ratings" label="FRONT OFFICE SKILLS"><dl className="gm-ratings">{Object.entries(person.attributes).map(([key, value]) => <div key={key}><dt>{humanize(key)}</dt><dd>{value}</dd></div>)}</dl></Panel>
    <Panel title="Employment history" label="PRESERVED APPOINTMENTS"><State loading={tenures.isPending || teams.isPending} error={tenures.error || teams.error}>{tenures.data?.length ? <div className="table-wrap"><table><thead><tr><th>Franchise</th><th>First season</th><th>Last season</th><th>Outcome</th></tr></thead><tbody>{tenures.data.map(tenure => <tr key={tenure.id}><td><Link to={`/franchises/${tenure.franchise_id}`}>{teamName(tenure.franchise_id)}</Link></td><td>{tenure.started_season}</td><td>{tenure.ended_season ?? 'Present'}</td><td>{humanize(tenure.end_reason ?? 'Active')}{tenure.record_source === 'migration_snapshot' && ' · existing appointment snapshot'}</td></tr>)}</tbody></table></div> : <Empty title="No appointments recorded.">An eligible appointment begins this executive's employment history.</Empty>}</State></Panel>
    <Panel title="Decisions & career activity" label="PUBLIC LEAGUE RECORD"><State loading={activity.isPending} error={activity.error}>{activity.data?.length ? <ol className="activity-feed">{activity.data.map(event => <li key={event.id}><div><span className="eyebrow">{humanize(event.event_type)} · Season {event.season}</span><p>{event.summary}</p>{event.franchise_id && <Link to={`/franchises/${event.franchise_id}`}>{teamName(event.franchise_id)}</Link>}{event.player_id && <p><Link to={`/players/${event.player_id}`}>Player career</Link></p>}</div></li>)}</ol> : <Empty title="The next decision is ahead.">Recorded appointments, strategies, selections and roster decisions appear here.</Empty>}</State><Pagination offset={offset} count={activity.data?.length ?? 0} onChange={setOffset}/></Panel>
  </>}</State>
}
