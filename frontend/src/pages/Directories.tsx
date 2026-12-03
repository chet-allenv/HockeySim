import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { ArrowUpRight, Search } from 'lucide-react'
import { api, assetUrl } from '../api/client'
import { useLeague } from '../hooks/useLeague'
import { GMHistory } from '../features/GMHistory'
import { CreateForm } from '../features/CreateForm'
import { ConferenceAssignments } from '../features/ConferenceAssignments'
import { CreateButton, Empty, PageHeader, Portrait, State, humanize } from '../components/ui'
import { Pagination } from '../components/Pagination'
import type { Franchise } from '../types'
import '../styles/team-directory.css'

function TeamMark({team}: {team: Franchise}) {
  const [broken, setBroken] = useState(false)
  return <span className="directory-team-mark" style={{backgroundColor: team.primary_color, borderColor: team.secondary_color}} aria-hidden="true">
    {team.logo_path && !broken
      ? <img src={assetUrl(team.logo_path)} alt="" onError={() => setBroken(true)}/>
      : team.abbreviation}
  </span>
}

export function Franchises() {
  const {league, isPending, error} = useLeague()
  const cache = useQueryClient()
  const [create, setCreate] = useState(false)
  const teams = useQuery({queryKey: ['franchises', league?.id], queryFn: () => api.franchises(league!.id), enabled: !!league})
  const remove = useMutation({mutationFn: (id: number) => api.deleteFranchise(id), onSuccess: async () => {await cache.invalidateQueries()}})
  const activeTeams = teams.data?.filter(team => team.active) ?? []
  return <div className="sport-page teams-directory">
    <State loading={isPending || (!!league && teams.isPending)} error={error || teams.error}>
      <header className="page-header">
        <div>
          <h1>Teams</h1>
          {league && <p>{activeTeams.length} of 16 active teams</p>}
        </div>
        {league && <CreateButton onClick={() => setCreate(true)}>Add team</CreateButton>}
      </header>
      {!league ? <section className="surface-card"><Empty title="Start with a league" action={<Link className="button primary" to="/settings">Open league settings</Link>}>Create a league before choosing its franchises.</Empty></section> : <>
        <details className="directory-team-settings">
          <summary>Conference setup</summary>
          <ConferenceAssignments/>
        </details>
        {teams.data?.length ? <section className="directory-team-grid" aria-label="Franchises">{teams.data.map(team => <article className="directory-team" key={team.id}>
          <Link className="directory-team-link" to={`/franchises/${team.id}`}>
            <TeamMark key={team.logo_path ?? ''} team={team}/>
            <div className="directory-team-name">
              <h2>{team.name}</h2>
              <p>{team.character_universe}</p>
            </div>
            <ArrowUpRight size={17} aria-hidden="true"/>
            <div className="directory-team-meta">
              <span>{team.active ? (team.conference ?? 'Conference pending') : 'Inactive'}</span>
              <span>{team.roster_count}/9 players</span>
              <span>{team.general_manager_name ? `GM: ${team.general_manager_name}` : 'GM unassigned'}</span>
            </div>
          </Link>
          {['setup', 'offseason'].includes(league.current_phase) && <details className="directory-team-options">
            <summary>Team options</summary>
            <button className="button subtle" disabled={remove.isPending} onClick={() => {
              if (window.confirm(`Delete ${team.name}? This is only allowed before the franchise has roster, career, transaction, or competition history.`)) remove.mutate(team.id)
            }}>Delete franchise</button>
          </details>}
        </article>)}</section> : <section className="surface-card"><Empty title="No teams yet" action={<CreateButton onClick={() => setCreate(true)}>Add the first team</CreateButton>}>Create franchise identities, then assign conferences when you are ready.</Empty></section>}
        {remove.error && <p role="alert" className="form-error">{remove.error.message}</p>}
      </>}
      {create && <CreateForm kind="franchise" close={() => setCreate(false)}/>}
    </State>
  </div>
}

export function Players() {
  const [create, setCreate] = useState(false)
  const [search, setSearch] = useState('')
  const [position, setPosition] = useState('')
  const [status, setStatus] = useState('')
  const [franchiseId, setFranchiseId] = useState('')
  const [offset, setOffset] = useState(0)
  const players = useQuery({queryKey: ['players'], queryFn: api.players})
  const teams = useQuery({queryKey: ['all-franchises'], queryFn: () => api.franchises()})
  const filtered = players.data?.filter(player => `${player.name} ${player.character_universe}`.toLowerCase().includes(search.toLowerCase()) && (!position || player.primary_position === position) && (!status || player.career_status === status) && (!franchiseId || String(player.current_franchise_id ?? '') === franchiseId)) ?? []
  const visiblePlayers = filtered.slice(offset, offset + 10)
  const active = players.data?.filter(player => player.career_status === 'active').length ?? 0
  const goalies = players.data?.filter(player => player.primary_position === 'G' && player.career_status === 'active').length ?? 0
  return <div className="sport-page">
    <PageHeader label="PLAYER ROSTER" title="Players" action={<CreateButton onClick={() => setCreate(true)}>Add player</CreateButton>}>Find a player, check their role, or open their career card.</PageHeader>
    <section className="stat-strip" aria-label="Player directory overview">
      <article><span>Players in league</span><strong>{players.data?.length ?? '—'}</strong></article>
      <article><span>Active</span><strong>{active}</strong></article>
      <article><span>Goalies</span><strong>{goalies}</strong></article>
      <article><span>Matches</span><strong>{filtered.length}</strong></article>
    </section>
    <State loading={players.isPending || teams.isPending} error={players.error || teams.error}>
      <section className="surface-card roster-browser">
        <div className="roster-browser-controls"><label className="search"><Search size={17}/><input aria-label="Search players" value={search} onChange={event => {setSearch(event.target.value); setOffset(0)}} placeholder="Search a player or universe"/></label><select aria-label="Filter position" value={position} onChange={event => {setPosition(event.target.value); setOffset(0)}}><option value="">All positions</option>{['C', 'LW', 'RW', 'LD', 'RD', 'G'].map(value => <option key={value}>{value}</option>)}</select><select aria-label="Filter status" value={status} onChange={event => {setStatus(event.target.value); setOffset(0)}}><option value="">All careers</option><option value="active">Active</option><option value="retired">Retired</option></select><select aria-label="Filter team" value={franchiseId} onChange={event => {setFranchiseId(event.target.value); setOffset(0)}}><option value="">All teams</option>{teams.data?.map(team => <option key={team.id} value={team.id}>{team.name}</option>)}</select></div>
        {visiblePlayers.length ? <div className="player-card-grid">{visiblePlayers.map(player => <Link className="player-roster-card" to={`/players/${player.id}`} key={player.id}>
          <div className="player-card-top"><span className="position">{player.primary_position}</span><span className="badge">{humanize(player.career_status)}</span></div>
          <div className="player-card-person"><Portrait src={player.portrait_path} name={player.name}/><div><strong>{player.name}</strong><small>{player.character_universe}</small></div></div>
          <div className="player-card-ratings"><span><strong className="rating">{player.overall_rating}</strong><small>OVR</small></span><span><strong>{player.potential_rating}</strong><small>POT</small></span><span><strong>{player.league_experience}</strong><small>SEASONS</small></span></div>
          <div className="player-card-team">{player.current_franchise_name ?? 'Unassigned'} <ArrowUpRight size={14}/></div>
        </Link>)}</div> : <Empty title={players.data?.length ? 'No players match' : 'No players yet'}>{players.data?.length ? 'Try a different name, position, team, or career status.' : 'Commissioner-approved founding players will appear here.'}</Empty>}
        <Pagination offset={offset} count={filtered.length - offset} pageSize={10} label="Player directory pages" onChange={setOffset}/>
      </section>
    </State>
    {create && <CreateForm kind="player" close={() => setCreate(false)}/>}
  </div>
}

export function GeneralManagers() {
  const [create, setCreate] = useState(false)
  const gms = useQuery({queryKey: ['gms'], queryFn: api.gms})
  const teams = useQuery({queryKey: ['all-franchises'], queryFn: () => api.franchises()})
  const assigned = gms.data?.filter(gm => !!gm.current_franchise_id).length ?? 0
  return <div className="sport-page">
    <PageHeader label="FRONT OFFICE" title="General managers" action={<CreateButton onClick={() => setCreate(true)}>Appoint GM</CreateButton>}>The people building each team's future.</PageHeader>
    <section className="stat-strip" aria-label="Front office overview"><article><span>GMs</span><strong>{gms.data?.length ?? '—'}</strong></article><article><span>Assigned</span><strong>{assigned}</strong></article><article><span>Available</span><strong>{Math.max(0, (gms.data?.length ?? 0) - assigned)}</strong></article><article><span>League teams</span><strong>{teams.data?.length ?? '—'}</strong></article></section>
    <State loading={gms.isPending || teams.isPending} error={gms.error || teams.error}>{gms.data?.length ? <div className="gm-grid">{gms.data.map(gm => <section className="surface-card gm-card" key={gm.id}>
      <header className="gm-card-heading"><div className="person"><Portrait name={gm.character_name}/><div><span className="eyebrow">{teams.data?.find(team => team.id === gm.current_franchise_id)?.name ?? 'Unassigned'}</span><h2><Link to={`/general-managers/${gm.id}`}>{gm.character_name}</Link></h2><p>{gm.character_universe}</p></div></div><ArrowUpRight size={17}/></header>
      <div className="gm-assignment"><strong>{gm.archetype}</strong><span>{gm.executive_experience} seasons in the front office</span></div>
      <details><summary>View public ratings</summary><dl className="gm-ratings">{Object.entries(gm.attributes).map(([key, value]) => <div key={key}><dt>{humanize(key)}</dt><dd>{value}</dd></div>)}</dl></details>
      <GMHistory id={gm.id}/>
    </section>)}</div> : <section className="surface-card"><Empty title="No general managers yet">Appoint a character or retired player, then set their public ratings and philosophy.</Empty></section>}</State>
    {create && <CreateForm kind="gm" close={() => setCreate(false)}/>}
  </div>
}
