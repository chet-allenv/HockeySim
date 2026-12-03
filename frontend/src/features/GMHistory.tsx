import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { Empty, State, humanize } from '../components/ui'

export function GMHistory({id}: {id: number}) {
  const [open, setOpen] = useState(false)
  const history = useQuery({queryKey: ['gm-tenures', id], queryFn: () => api.gmTenures(id), enabled: open})
  const teams = useQuery({queryKey: ['all-franchises'], queryFn: () => api.franchises(), enabled: open})
  return <div className="management-body"><button className="button subtle" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? 'Close executive history' : 'View executive history'}</button>{open && <State loading={history.isPending || teams.isPending} error={history.error || teams.error}>{history.data?.length ? <ul>{history.data.map(tenure => <li key={tenure.id}><Link className="text-link" to={`/franchises/${tenure.franchise_id}`}>{teams.data?.find(team => team.id === tenure.franchise_id)?.name ?? `Franchise ${tenure.franchise_id}`}</Link><p>Season {tenure.started_season} – {tenure.ended_season ?? 'present'} · {humanize(tenure.end_reason ?? 'active')}{tenure.contracted_through_season != null ? ` ? Contract through Season ${tenure.contracted_through_season}` : ''}{tenure.record_source === 'migration_snapshot' ? ' · existing appointment snapshot' : ''}</p></li>)}</ul> : <Empty title="No executive appointments recorded.">An appointment begins this GM's tenure history.</Empty>}</State>}</div>
}
