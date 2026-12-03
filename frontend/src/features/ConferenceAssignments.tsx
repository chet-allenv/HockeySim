import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'
import { Empty, State } from '../components/ui'
import { useLeague } from '../hooks/useLeague'
import '../styles/conferences.css'

export function ConferenceAssignments() {
  const {league} = useLeague()
  const cache = useQueryClient()
  const [drafts, setDrafts] = useState<Record<number, string>>({})
  const teams = useQuery({queryKey: ['franchises', league?.id], queryFn: () => api.franchises(league!.id), enabled: !!league})
  const mutation = useMutation({mutationFn: ({id, conference}: {id: number; conference: string}) => api.patchFranchise(id, {conference}), onSuccess: async () => {await cache.invalidateQueries()}})
  const defaults = useMutation({mutationFn: () => api.assignDefaultConferences(league!.id), onSuccess: async () => {await cache.invalidateQueries()}})
  useEffect(() => {if (teams.data) setDrafts(Object.fromEntries(teams.data.map(team => [team.id, team.conference ?? ''])))}, [teams.data])
  if (!league || !['setup', 'offseason'].includes(league.current_phase)) return null
  const active = teams.data?.filter(team => team.active) ?? []
  const conferences = [...new Set(active.flatMap(team => team.conference ? [team.conference] : []))]
  const unassigned = active.filter(team => !team.conference)
  const groups = conferences.map(name => ({name, members: active.filter(team => team.conference === name)}))
  if (unassigned.length) groups.push({name: 'Unassigned', members: unassigned})
  const busy = mutation.isPending || defaults.isPending

  return <section className="conference-board" aria-label="Conference assignments">
    <header>
      <p>{active.length - unassigned.length} of {active.length} teams assigned. Each conference holds up to eight teams.</p>
      {unassigned.length > 0 && <button className="button subtle" disabled={busy || active.length !== 16} onClick={() => defaults.mutate()}>
        {defaults.isPending ? 'Balancing?' : 'Balance unassigned teams'}
      </button>}
    </header>
    {(mutation.error || defaults.error) && <p role="alert" className="form-error">{mutation.error?.message ?? defaults.error?.message}</p>}
    <State loading={teams.isPending} error={teams.error}>
      {active.length === 0 ? <Empty title="Create teams first">Conference assignments will appear here.</Empty> : <div className="conference-columns">
        {groups.map(({name, members}, index) => <section className="conference-group" key={index}>
          <h3>{name}<small>{members.length} teams</small></h3>
          <ul>{members.map(team => {
            const value = drafts[team.id] ?? team.conference ?? ''
            return <li key={team.id}>
              <details>
                <summary><span className="team-monogram" style={{background: team.primary_color, color: team.secondary_color}}>{team.abbreviation}</span><strong>{team.name}</strong><span className="conference-edit" aria-label={`Edit conference for ${team.name}`}>Edit</span></summary>
                <form onSubmit={event => {event.preventDefault(); if (!busy && value.trim() && value.trim() !== team.conference) mutation.mutate({id: team.id, conference: value.trim()})}}>
                  <label>Conference<input aria-label={`${team.name} conference`} list={`conference-options-${league.id}`} value={value} maxLength={60} placeholder="e.g. East" onChange={event => setDrafts(previous => ({...previous, [team.id]: event.target.value}))}/></label>
                  <button className="button subtle" disabled={busy || !value.trim() || value.trim() === team.conference}>Save</button>
                </form>
              </details>
            </li>
          })}</ul>
        </section>)}
      </div>}
    </State>
    <datalist id={`conference-options-${league.id}`}>{conferences.map(name => <option key={name} value={name}/>)}</datalist>
  </section>
}
