import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'
import { Empty, Panel } from '../components/ui'
import { useLeague } from '../hooks/useLeague'

export function ConferenceAssignments() {
  const {league} = useLeague()
  const cache = useQueryClient()
  const [drafts, setDrafts] = useState<Record<number, string>>({})
  const teams = useQuery({queryKey: ['franchises', league?.id], queryFn: () => api.franchises(league!.id), enabled: !!league})
  const mutation = useMutation({mutationFn: ({id, conference}: {id: number; conference: string}) => api.patchFranchise(id, {conference}), onSuccess: async () => {await cache.invalidateQueries()}})
  const defaults = useMutation({mutationFn: () => api.assignDefaultConferences(league!.id), onSuccess: async () => {await cache.invalidateQueries()}})
  useEffect(() => {if (teams.data) setDrafts(Object.fromEntries(teams.data.map(team => [team.id, team.conference ?? ''])))}, [teams.data])
  if (!league || !['setup', 'offseason'].includes(league.current_phase)) return null
  const assigned = teams.data?.filter(team => team.active && team.conference) ?? []
  const conferences = [...new Set(assigned.map(team => team.conference!))]
  return <Panel title="Conference alignment" label={league.current_phase === 'offseason' ? 'NEXT SEASON' : 'SETUP'}><div className="management-body"><p className="muted">Assign franchises after creating them. Use two conference names with up to eight active franchises each. The first season needs an approved alignment; later changes belong in the offseason.</p>{conferences.length < 2 && <p className="muted">Current conference names: {conferences.join(', ') || 'none yet'}. You can enter the names you want, such as East and West.</p>}{teams.data?.length ? <><div className="management-actions">{teams.data.filter(team => team.active && !team.conference).length > 0 && <button className="button subtle" disabled={defaults.isPending || mutation.isPending || teams.data.filter(team => team.active).length !== 16} onClick={() => defaults.mutate()}>{defaults.isPending ? 'Balancing conferences…' : 'Fill balanced conference defaults'}</button>}</div><p className="muted">Defaults preserve existing assignments and fill the remaining places evenly, using East and West when no conference names exist. You can edit any assignment below.</p><div className="conference-assignment-list">{teams.data.filter(team => team.active).map(team => {const value = drafts[team.id] ?? team.conference ?? ''; return <div className="conference-assignment-row" key={team.id}><span className="team-monogram" style={{background: team.primary_color, color: team.secondary_color}}>{team.abbreviation}</span><strong>{team.name}</strong><input aria-label={`${team.name} conference`} list="conference-options" value={value} maxLength={60} placeholder="Conference name" onChange={event => setDrafts({...drafts, [team.id]: event.target.value})}/><button className="button subtle" disabled={mutation.isPending || defaults.isPending || !value.trim() || value.trim() === (team.conference ?? '')} onClick={() => mutation.mutate({id: team.id, conference: value.trim()})}>Assign</button></div>})}<datalist id="conference-options">{conferences.map(conference => <option key={conference} value={conference}/>)}</datalist></div></> : <Empty title="Create franchises first.">Their conference assignments will appear here.</Empty>}{(mutation.error || defaults.error) && <p role="alert" className="form-error">{mutation.error?.message ?? defaults.error?.message}</p>}</div></Panel>
}
