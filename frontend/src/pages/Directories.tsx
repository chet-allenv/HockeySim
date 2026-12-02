import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { ArrowUpRight, Search } from 'lucide-react'
import { api } from '../api/client'
import { useLeague } from '../hooks/useLeague'
import { GMHistory } from '../features/GMHistory'
import { CreateForm } from '../features/CreateForm'
import { ConferenceAssignments } from '../features/ConferenceAssignments'
import { CreateButton, Empty, PageHeader, Portrait, State, humanize } from '../components/ui'

export function Franchises() {
  const {league, isPending, error} = useLeague()
  const cache = useQueryClient()
  const [create, setCreate] = useState(false)
  const teams = useQuery({queryKey: ['franchises', league?.id], queryFn: () => api.franchises(league!.id), enabled: !!league})
  const remove = useMutation({mutationFn: (id: number) => api.deleteFranchise(id), onSuccess: async () => {await cache.invalidateQueries()}})
  return <State loading={isPending || (!!league && teams.isPending)} error={error || teams.error}><PageHeader label="THE LEAGUE" title="Franchises" action={league && <CreateButton onClick={() => setCreate(true)}>Add franchise</CreateButton>}>Sixteen identities. Two conferences. One championship.</PageHeader>
    {!league ? <Empty title="Establish your league first." action={<Link className="button primary" to="/settings">Go to settings</Link>}>Create a league before choosing its franchises.</Empty> : <><ConferenceAssignments/>{teams.data?.length ? <div className="franchise-grid">{teams.data.map(team => <article className="franchise-tile" key={team.id} style={{borderTopColor: team.primary_color}}><Link to={`/franchises/${team.id}`}><div className="tile-top"><span className="team-monogram large" style={{background: team.primary_color, color: team.secondary_color}}>{team.abbreviation}</span><ArrowUpRight size={20}/></div><span className="eyebrow">{team.conference ?? 'Conference pending'}</span><h2>{team.name}</h2><p>{team.character_universe}</p><div className="tile-stats"><div><strong>{team.roster_count}<small> / 9</small></strong><span>Active roster</span></div><div><strong className="gm-name">{team.general_manager_name ?? 'Unassigned'}</strong><span>General manager</span></div></div></Link>{['setup', 'offseason'].includes(league.current_phase) && <button className="button subtle" disabled={remove.isPending} onClick={() => {if (window.confirm(`Delete ${team.name}? This is only allowed before the franchise has roster, career, transaction, or competition history.`)) remove.mutate(team.id)}}>Delete franchise</button>}</article>)}</div> : <Empty title="Choose your founding franchises." action={<CreateButton onClick={() => setCreate(true)}>Add first franchise</CreateButton>}>Add franchise names and universes. Conference alignment is handled separately.</Empty>}{remove.error && <p role="alert" className="form-error">{remove.error.message}</p>}</>}
    {create && <CreateForm kind="franchise" close={() => setCreate(false)}/>}
  </State>
}

export function Players() {
  const [create, setCreate] = useState(false)
  const [search, setSearch] = useState('')
  const [position, setPosition] = useState('')
  const [status, setStatus] = useState('')
  const players = useQuery({queryKey: ['players'], queryFn: api.players})
  const filtered = players.data?.filter(p => `${p.name} ${p.character_universe}`.toLowerCase().includes(search.toLowerCase()) && (!position || p.primary_position === position) && (!status || p.career_status === status)) ?? []
  return <><PageHeader label="SCOUTING & PERSONNEL" title="Player directory" action={<CreateButton onClick={() => setCreate(true)}>Add founding player</CreateButton>}>One identity. A career that lasts across seasons.</PageHeader><State loading={players.isPending} error={players.error}>
    <div className="filters"><label className="search"><Search size={17}/><input aria-label="Search players" value={search} onChange={e => setSearch(e.target.value)} placeholder="Search characters or universes…"/></label><select aria-label="Filter position" value={position} onChange={e => setPosition(e.target.value)}><option value="">All positions</option>{['C', 'LW', 'RW', 'LD', 'RD', 'G'].map(p => <option key={p}>{p}</option>)}</select><select aria-label="Filter status" value={status} onChange={e => setStatus(e.target.value)}><option value="">All careers</option><option value="active">Active</option><option value="retired">Retired</option></select><span className="result-count">{filtered.length} players</span></div>
    {filtered.length ? <div className="table-wrap"><table><thead><tr>{['Player', 'Position', 'OVR', 'POT', 'Franchise', 'Experience', 'Status'].map(h => <th key={h}>{h}</th>)}</tr></thead><tbody>{filtered.map(p => <tr key={p.id}><td><Link className="person" to={`/players/${p.id}`}><Portrait src={p.portrait_path} name={p.name}/><span><strong>{p.name}</strong><small>{p.character_universe}</small></span></Link></td><td><span className="position">{p.primary_position}</span></td><td><span className="rating">{p.overall_rating}</span></td><td>{p.potential_rating}</td><td>{p.current_franchise_name ?? 'Unassigned'}</td><td>{p.league_experience} seasons</td><td><span className="badge">{humanize(p.career_status)}</span></td></tr>)}</tbody></table></div> : <Empty title={players.data?.length ? 'No players match your filters.' : 'The next legends are waiting.'}>{players.data?.length ? 'Try another name, position, or career status.' : 'Add commissioner-approved founding players with their character identity and ratings.'}</Empty>}
  </State>{create && <CreateForm kind="player" close={() => setCreate(false)}/>}</>
}

export function GeneralManagers() {
  const [create, setCreate] = useState(false)
  const gms = useQuery({queryKey: ['gms'], queryFn: api.gms})
  const teams = useQuery({queryKey: ['all-franchises'], queryFn: () => api.franchises()})
  return <><PageHeader label="FRONT OFFICE" title="General managers" action={<CreateButton onClick={() => setCreate(true)}>Appoint GM</CreateButton>}>Character, philosophy, and a vision for the franchise.</PageHeader><State loading={gms.isPending || teams.isPending} error={gms.error || teams.error}>{gms.data?.length ? <div className="gm-grid">{gms.data.map(gm => <section className="panel gm-card" key={gm.id}><div className="person"><Portrait name={gm.character_name}/><div><h2>{gm.character_name}</h2><p>{gm.character_universe}</p></div></div><div className="gm-assignment"><span className="eyebrow">{teams.data?.find(t => t.id === gm.current_franchise_id)?.name ?? 'Unassigned'}</span><h3>{gm.archetype}</h3><p>{gm.executive_experience} seasons in the front office</p></div><dl className="gm-ratings">{Object.entries(gm.attributes).map(([key, value]) => <div key={key}><dt>{humanize(key)}</dt><dd>{value}</dd></div>)}</dl><GMHistory id={gm.id}/></section>)}</div> : <Empty title="Every franchise needs a vision.">Appoint an eligible character or retired player and enter their approved public ratings and philosophy.</Empty>}</State>{create && <CreateForm kind="gm" close={() => setCreate(false)}/>}</>
}
