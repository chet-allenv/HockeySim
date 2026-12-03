import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, assetUrl } from '../api/client'
import { Empty, PageHeader, Panel, Portrait, State, humanize } from '../components/ui'
import { FoundingAssignment, LineupEditor, MembershipHistory, PlayerRosterControls } from '../features/RosterManagement'
import { GMManagement } from '../features/GMManagement'
import { ActivityFeed } from '../features/ActivityFeed'
import { PortraitEditor } from '../features/PortraitEditor'
import { PlayerCareer } from '../features/PlayerCareer'
import { FranchiseStatistics } from '../features/FranchiseStatistics'
import type { Franchise } from '../types'

function FranchiseIdentityBrief({team}: {team: Franchise}) {
  const cache = useQueryClient()
  const [editing, setEditing] = useState(false)
  const [brief, setBrief] = useState(team.description)
  const save = useMutation({
    mutationFn: () => api.patchFranchise(team.id, {description: brief.trim()}),
    onSuccess: async () => {
      await cache.invalidateQueries({queryKey: ['franchise', String(team.id)]})
      await cache.invalidateQueries({queryKey: ['franchises']})
      setEditing(false)
    },
  })
  return <Panel title="Roster identity brief" label="TEAM CREATION GUIDANCE">
    <div className="management-body">
      <p className="muted">Tell AI which characters and versions belong on this team, its theme or tone, and what to exclude. This brief is used for future roster and draft proposals. Existing proposals keep their original choices until you regenerate them.</p>
      {editing ? <form onSubmit={event => {event.preventDefault(); save.mutate()}}>
        <label>Eligible source, roster angle, and exclusions<textarea required maxLength={3000} value={brief} onChange={event => setBrief(event.target.value)} placeholder="For example: Mainline Harry Potter books and films only; favor Hogwarts students and staff with a Quidditch connection; exclude Fantastic Beasts characters."/></label>
        <div className="management-actions"><button className="button primary" disabled={save.isPending || !brief.trim()}>{save.isPending ? 'Saving brief…' : 'Save roster brief'}</button><button type="button" className="button subtle" disabled={save.isPending} onClick={() => {setBrief(team.description); setEditing(false)}}>Cancel</button></div>
      </form> : <><p>{team.description || 'No roster identity brief has been added. AI currently has only the franchise name and broad character universe to guide its choices.'}</p><button className="button subtle" onClick={() => setEditing(true)}>{team.description ? 'Edit roster brief' : 'Add roster brief'}</button></>}
      {save.error && <p role="alert" className="form-error">{save.error.message}</p>}
    </div>
  </Panel>
}

export function FranchiseDetails() {
  const {id = ''} = useParams()
  const [editing, setEditing] = useState(false)
  const [rosterSearch, setRosterSearch] = useState('')
  const [rosterPosition, setRosterPosition] = useState('')
  const team = useQuery({queryKey: ['franchise', id], queryFn: () => api.franchise(id)})
  const roster = useQuery({queryKey: ['roster', id], queryFn: () => api.roster(id)})
  const players = useQuery({queryKey: ['players'], queryFn: api.players})
  const leagues = useQuery({queryKey: ['leagues'], queryFn: api.leagues})
  const t = team.data
  const rosterRows = [...(roster.data ?? [])]
    .sort((a, b) => b.season - a.season || b.id - a.id)
    .filter((member, index, rows) => rows.findIndex(candidate => candidate.player_id === member.player_id) === index)
    .sort((a, b) => a.id - b.id)
  const visibleRosterRows = rosterRows.filter(member => {
    const player = players.data?.find(item => item.id === member.player_id)
    return `${player?.name ?? ''} ${player?.character_universe ?? ''}`.toLowerCase().includes(rosterSearch.toLowerCase())
      && (!rosterPosition || member.assigned_position === rosterPosition)
  }).slice(0, 10)
  const canEdit = !!t?.active
  const canFound = canEdit && leagues.data?.find(l => l.id === t?.league_id)?.current_phase === 'setup'
  return <State loading={team.isPending || roster.isPending || players.isPending || leagues.isPending} error={team.error || roster.error || players.error || leagues.error}>{t && <>
    <Link className="back-link" to="/franchises">← Franchise directory</Link><PageHeader label={`${t.conference ?? 'Conference pending'} / ${t.abbreviation}`} title={t.name}>{t.character_universe} · Founded in season {t.founding_season}</PageHeader>
    <div className="identity-banner" style={{borderLeftColor: t.primary_color}}><span className="team-monogram large" style={{background: t.primary_color, color: t.secondary_color}}>{t.logo_path ? <img src={assetUrl(t.logo_path)} alt={`${t.name} logo`}/> : t.abbreviation}</span><div><h2>{t.character_universe}</h2><p>{t.description || 'No franchise description has been added.'}</p><div className="color-chips"><span style={{background: t.primary_color}}/>{t.primary_color}<span style={{background: t.secondary_color}}/>{t.secondary_color}</div></div><div className="identity-gm"><span className="eyebrow">GENERAL MANAGER</span><h3>{t.general_manager_name ?? 'Awaiting appointment'}</h3></div></div>
    <FranchiseIdentityBrief team={t}/>
    <Panel title={`Active roster · ${rosterRows.length}/9`} label="TEAM PERSONNEL">{rosterRows.length ? <><div className="roster-browser-controls"><label>Find player<input aria-label="Filter team roster by player" value={rosterSearch} onChange={event => setRosterSearch(event.target.value)} placeholder="Search roster"/></label><label>Position<select aria-label="Filter team roster by position" value={rosterPosition} onChange={event => setRosterPosition(event.target.value)}><option value="">All positions</option>{['C', 'LW', 'RW', 'LD', 'RD', 'G', 'B1', 'B2', 'B3'].map(position => <option key={position}>{position}</option>)}</select></label></div>{visibleRosterRows.length ? <div className="lineup">{visibleRosterRows.map(member => {const p = players.data?.find(p => p.id === member.player_id); return <Link key={member.player_id} to={`/players/${member.player_id}`} className="lineup-row"><span className="position">{member.assigned_position}</span><Portrait src={p?.portrait_path} name={p?.name ?? 'Player'}/><strong>{p?.name ?? `Player ${member.player_id}`}</strong><span>{p?.archetype}</span><span className="rating">{p?.overall_rating}</span></Link>})}</div> : <p className="muted">No roster players match these filters.</p>}</> : <Empty title="Build a starting six.">Assign a C, LW, RW, LD, RD, and G when creating your founding players. Three bench places complete the roster.</Empty>}</Panel>
    {canEdit && <Panel title="Manage lineup" label="COMMISSIONER TOOLS">
      {editing ? <LineupEditor key={t.id} team={t} roster={rosterRows} players={players.data ?? []} close={() => setEditing(false)}/> : <><div className="panel-bottom"><button className="button subtle" disabled={!rosterRows.length} onClick={() => setEditing(true)}>Edit lineup</button></div>{canFound && <FoundingAssignment team={t} players={players.data ?? []}/>}</>}
    </Panel>}
    <MembershipHistory kind="franchises" id={id} players={players.data}/>
    <GMManagement key={t.id} team={t} canEdit={canEdit} canLeaveVacancy={['setup', 'offseason'].includes(leagues.data?.find(l => l.id === t.league_id)?.current_phase ?? '')}/>
    <Panel title="Franchise activity" label="COMMISSIONER RECORD"><ActivityFeed key={t.id} scope="franchises" id={t.id} paged/></Panel>
    <FranchiseStatistics leagueId={t.league_id} franchiseId={t.id}/>
  </>}</State>
}

export function PlayerDetails() {
  const {id = ''} = useParams()
  const query = useQuery({queryKey: ['player', id], queryFn: () => api.player(id)})
  const p = query.data
  const attributes = p?.primary_position === 'G' ? p.goalie_attributes.at(-1) : p?.attributes.at(-1)
  return <State loading={query.isPending} error={query.error}>{p && <><Link className="back-link" to="/players">← Player directory</Link><PageHeader label="PLAYER PROFILE" title={p.name}>{p.character_universe} · {p.current_franchise_name ?? 'Unassigned'}</PageHeader><div className="player-profile">
    <section className="player-card" aria-label={`${p.name} player card`}><div className="card-heading"><div><strong>{p.overall_rating}</strong><span>OVR · {p.primary_position}</span></div><span>CHL<br/>2.0</span></div><Portrait src={p.portrait_path} name={p.name} className="card-portrait"/><h2>{p.name}</h2><p>{p.archetype}</p><div className="card-footer"><div><strong>{p.potential_rating}</strong><span>POTENTIAL</span></div><div><strong>{p.league_experience}</strong><span>SEASONS</span></div><div><strong>{p.primary_position}</strong><span>POSITION</span></div></div></section>
    <div><Panel title={p.primary_position === 'G' ? 'Goalie attributes' : 'Player attributes'} label={`SEASON ${attributes?.season ?? '—'} RATINGS`}><div className="attribute-list">{Object.entries(attributes ?? {}).filter(([key]) => !['season', 'overall_rating', 'potential_rating', 'morale', 'consistency', 'injury_proneness'].includes(key)).map(([key, value]) => <div className="attribute-row" key={key}><span>{humanize(key)}</span><div className="attribute-track"><span style={{width: `${Number(value) / 99 * 100}%`}}/></div><strong>{value}</strong></div>)}</div></Panel><Panel title="Character information" label="THE PERSON BEHIND THE PLAYER"><dl className="info-list"><div><dt>Universe</dt><dd>{p.character_universe}</dd></div><div><dt>Career status</dt><dd>{humanize(p.career_status)}</dd></div><div><dt>Secondary positions</dt><dd>{p.secondary_positions.join(', ') || 'None'}</dd></div><div><dt>Portrait source</dt><dd>{p.portrait_source ?? 'Placeholder silhouette'}</dd></div><div><dt>Portrait permission</dt><dd>{p.portrait_license ?? 'No artwork attached'}</dd></div></dl></Panel></div>
  </div><Panel title="Season traits" label="SEPARATE FROM TECHNICAL ATTRIBUTES"><dl className="info-list"><div><dt>Morale</dt><dd>{p.morale}</dd></div><div><dt>Consistency</dt><dd>{p.consistency} · higher means less game-to-game variance</dd></div><div><dt>Injury proneness</dt><dd>{p.injury_proneness} · higher means greater injury risk</dd></div></dl></Panel><PlayerCareer playerId={p.id}/><PlayerRosterControls key={p.id} player={p}/><PortraitEditor key={`portrait-${p.id}`} player={p}/><MembershipHistory kind="players" id={id}/><Panel title="Ratings history" label="PRESERVED BY SEASON"><div className="table-wrap"><table><thead><tr><th>Season</th><th>Overall</th><th>Potential</th><th>Morale</th><th>Consistency</th><th>Injury proneness</th></tr></thead><tbody>{p.attributes.map(a => <tr key={a.season}><td>{a.season}</td><td>{a.overall_rating}</td><td>{a.potential_rating}</td><td>{a.morale}</td><td>{a.consistency}</td><td>{a.injury_proneness}</td></tr>)}</tbody></table></div></Panel></>}</State>
}
