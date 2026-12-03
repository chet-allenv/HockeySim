import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { managementAPI } from '../api/management'
import { seasonsAPI } from '../api/seasons'
import { CreateButton, Empty, PageHeader, Panel, State } from '../components/ui'
import { CreateForm } from '../features/CreateForm'
import { ConferenceAssignments } from '../features/ConferenceAssignments'
import { OffseasonWorkflow } from '../features/OffseasonWorkflow'
import { useLeague } from '../hooks/useLeague'
import { Pagination } from '../components/Pagination'
import type { Slot } from '../types'
import type { Prospect } from '../types/management'

function ProspectCard({prospect, pickNumber, onTask, busy}: {prospect: Prospect; pickNumber: number | null; onTask: (task: () => Promise<unknown>) => void; busy: boolean}) {
  const {league} = useLeague()
  const [notes, setNotes] = useState(prospect.approval_notes ?? '')
  const [reviewed, setReviewed] = useState(false)
  const [position, setPosition] = useState<Slot>('B1')
  return <article className="prospect-card"><div><span className="eyebrow">{prospect.profile.character_universe} · {prospect.status}</span><h3>{prospect.profile.name}</h3><p>{prospect.profile.primary_position} · {prospect.profile.archetype} · {prospect.profile.overall_rating} OVR / {prospect.profile.potential_rating} POT</p></div>
    <details><summary>Review complete proposed ratings</summary><pre className="calibration-result">{JSON.stringify(prospect.profile, null, 2)}</pre></details>
    {prospect.status === 'proposed' && <><label>Eligibility and rating review notes<textarea maxLength={1000} value={notes} onChange={event => setNotes(event.target.value)}/></label><label className="inline-check"><input type="checkbox" checked={reviewed} onChange={event => setReviewed(event.target.checked)}/>I verified character eligibility, identity, franchise universe, and ratings. This is not a new professional hockey player.</label><button className="button subtle" disabled={busy || !reviewed || !notes.trim()} onClick={() => onTask(() => managementAPI.approveProspect(league!.id, prospect.id, notes))}>Approve prospect</button></>}
    {prospect.status === 'approved' && pickNumber && <div className="management-form"><label>Assign to roster slot<select value={position} onChange={event => setPosition(event.target.value as Slot)}>{[...new Set([prospect.profile.primary_position, ...prospect.profile.secondary_positions, 'B1', 'B2', 'B3'])].map(slot => <option key={slot}>{slot}</option>)}</select></label><button className="button primary" disabled={busy} onClick={() => onTask(() => managementAPI.draftPick(league!.id, prospect.id, pickNumber, position))}>Select at pick {pickNumber}</button></div>}
  </article>
}

export function Offseason() {
  const {league, isPending, error} = useLeague()
  const cache = useQueryClient()
  const [create, setCreate] = useState(false)
  const [teamId, setTeamId] = useState('')
  const [signPlayer, setSignPlayer] = useState('')
  const [signSlot, setSignSlot] = useState<Slot>('B1')
  const [decisions, setDecisions] = useState<Record<number, boolean>>({})
  const [batchReviewed, setBatchReviewed] = useState(false)
  const [recommendation, setRecommendation] = useState('')
  const [reviewSearch, setReviewSearch] = useState('')
  const [reviewTeam, setReviewTeam] = useState('')
  const [reviewOffset, setReviewOffset] = useState(0)
  const [prospectSearch, setProspectSearch] = useState('')
  const [prospectPosition, setProspectPosition] = useState('')
  const [prospectOffset, setProspectOffset] = useState(0)
  const [pickSearch, setPickSearch] = useState('')
  const [pickOffset, setPickOffset] = useState(0)
  const [freeAgentSearch, setFreeAgentSearch] = useState('')
  const [freeAgentPosition, setFreeAgentPosition] = useState('')
  const [releaseSearch, setReleaseSearch] = useState('')
  const teams = useQuery({queryKey: ['franchises', league?.id], queryFn: () => api.franchises(league!.id), enabled: !!league})
  const players = useQuery({queryKey: ['players'], queryFn: api.players})
  const reviews = useQuery({queryKey: ['development', league?.id, league?.current_season], queryFn: () => managementAPI.development(league!.id), enabled: !!league})
  const draft = useQuery({queryKey: ['draft', league?.id, league?.current_season], queryFn: () => managementAPI.draft(league!.id), enabled: !!league})
  const agents = useQuery({queryKey: ['free-agents', league?.id], queryFn: () => managementAPI.freeAgents(league!.id), enabled: !!league})
  const roster = useQuery({queryKey: ['roster', teamId], queryFn: () => api.roster(teamId), enabled: !!teamId})
  const operations = useQuery({queryKey: ['operations', league?.id], queryFn: () => seasonsAPI.operations(league!.id), enabled: !!league})
  const task = useMutation({mutationFn: (action: () => Promise<unknown>) => action(), onSuccess: async () => {setBatchReviewed(false); await cache.invalidateQueries()}})
  const run = (action: () => Promise<unknown>) => task.mutate(action)
  const isOffseason = league?.current_phase === 'offseason'
  const operation = operations.data?.find(op => op.action === 'offseason' && op.season === league?.current_season)
  const pickNumber = draft.data?.next_selection_number ?? null
  const pickingTeam = pickNumber ? draft.data?.order[pickNumber - 1] : undefined
  const name = (id: number) => teams.data?.find(t => t.id === id)?.name ?? `Franchise ${id}`
  const playerName = (id: number) => players.data?.find(p => p.id === id)?.name ?? `Player ${id}`
  const filteredReviews = (reviews.data ?? []).filter(review => {
    const player = players.data?.find(item => item.id === review.player_id)
    return `${player?.name ?? ''} ${player?.character_universe ?? ''}`.toLowerCase().includes(reviewSearch.toLowerCase())
      && (!reviewTeam || String(player?.current_franchise_id ?? '') === reviewTeam)
  })
  const reviewRows = filteredReviews.slice(reviewOffset, reviewOffset + 10)
  const filteredProspects = (draft.data?.prospects ?? []).filter(prospect =>
    `${prospect.profile.name} ${prospect.profile.character_universe}`.toLowerCase().includes(prospectSearch.toLowerCase())
      && (!prospectPosition || prospect.profile.primary_position === prospectPosition)
  )
  const prospectRows = filteredProspects.slice(prospectOffset, prospectOffset + 10)
  const filteredPicks = (draft.data?.selections ?? []).filter(pick => pick.ratings_at_selection.name.toLowerCase().includes(pickSearch.toLowerCase()))
  const pickRows = filteredPicks.slice(pickOffset, pickOffset + 10)
  const freeAgentOptions = (agents.data ?? []).filter(player => `${player.name} ${player.character_universe}`.toLowerCase().includes(freeAgentSearch.toLowerCase()) && (!freeAgentPosition || player.primary_position === freeAgentPosition)).slice(0, 10)
  return <State loading={isPending || (!!league && teams.isPending)} error={error || teams.error}>
    {!league ? <div className="sport-page"><PageHeader label="FRONT OFFICE" title="Offseason center"/><Empty title="Create a league first">Development, the draft, and free agency become available after the first season and playoffs.</Empty></div> : <div className="sport-page offseason-page">
      <PageHeader label="FRONT OFFICE" title="Offseason center">One stop for development, the draft, and next-season preparation.</PageHeader>
      <section className="hero-card offseason-hero">
        <div><span className="status-pill">SEASON {league.current_season} · {isOffseason ? 'OFFSEASON OPEN' : 'OFFSEASON CLOSED'}</span><h2>{isOffseason ? 'Build next season’s roster' : 'Prepare the next season'}</h2><p>{isOffseason ? 'Review development, complete the draft, then finish any roster moves before advancing.' : 'The offseason workflow opens after the playoffs. Your approved records stay unchanged until you take each step.'}</p></div>
        <Link className="action-card" to="/trades">GM trade desk</Link>
      </section>
      <OffseasonWorkflow leagueId={league.id} season={league.current_season} phase={league.current_phase}/>
      {task.error && <p role="alert" className="form-error">{task.error.message}</p>}

      <section className="surface-card">
        <div className="section-heading"><div><span className="eyebrow">PLAYER DEVELOPMENT</span><h2>Review player changes</h2><p>Ratings, experience, and retirement decisions remain proposals until you approve them.</p></div><span className="status-pill">{reviews.data?.filter(review => review.status !== 'approved').length ?? 0} TO REVIEW</span></div>
        <State loading={reviews.isPending || players.isPending} error={reviews.error || players.error}>{reviews.data?.length ? <div className="management-body"><div className="roster-browser-controls"><label>Find player<input value={reviewSearch} onChange={event => {setReviewSearch(event.target.value); setReviewOffset(0)}} placeholder="Search name or universe"/></label><label>Team<select value={reviewTeam} onChange={event => {setReviewTeam(event.target.value); setReviewOffset(0)}}><option value="">All teams</option>{teams.data?.map(team => <option key={team.id} value={team.id}>{team.name}</option>)}</select></label><span className="muted">{filteredReviews.length} matching proposals · 10 per page</span></div>{reviewRows.length ? <div className="table-wrap"><table><thead><tr><th>Player</th><th>OVR</th><th>Next experience</th><th>Retirement</th><th>Review</th></tr></thead><tbody>{reviewRows.map(review => <tr key={review.id}><td><Link to={`/players/${review.player_id}`}>{playerName(review.player_id)}</Link><details><summary>Why this proposal?</summary><p className="review-rationale">{review.proposal.rationale}</p><pre className="calibration-result">{JSON.stringify(review.proposal, null, 2)}</pre></details></td><td>{review.proposal.previous_overall} → {review.proposal.overall_rating}</td><td>{review.proposal.league_experience}</td><td><label className="inline-check"><input type="checkbox" checked={decisions[review.id] ?? review.proposal.retire} disabled={review.status === 'approved' || task.isPending} onChange={event => {setDecisions({...decisions, [review.id]: event.target.checked}); setBatchReviewed(false)}}/>Retire</label></td><td>{review.status === 'approved' ? <span className="status-pill">Approved</span> : <button className="button subtle" disabled={task.isPending || !isOffseason} onClick={() => run(() => managementAPI.approveDevelopment(league.id, review.id, decisions[review.id] ?? review.proposal.retire))}>Approve</button>}</td></tr>)}</tbody></table></div> : <Empty title="No players match these filters">Try another player name or team.</Empty>}<Pagination offset={reviewOffset} count={filteredReviews.length - reviewOffset} pageSize={10} label="Development review pages" onChange={setReviewOffset}/><label className="inline-check batch-review"><input type="checkbox" checked={batchReviewed} onChange={event => setBatchReviewed(event.target.checked)}/>I reviewed every proposal across the filters and pages.</label><button className="button primary" disabled={!batchReviewed || task.isPending || !isOffseason || reviews.data.every(review => review.status === 'approved')} onClick={() => run(() => managementAPI.approveDevelopmentBatch(league.id, reviews.data!.map(review => ({review_id: review.id, retire: decisions[review.id] ?? review.proposal.retire}))))}>Approve reviewed changes</button></div> : <Empty title="No development proposals">Open the offseason and prepare development proposals to review ratings and retirement decisions.</Empty>}</State>
      </section>

      <section className="surface-card">
        <div className="section-heading"><div><span className="eyebrow">ANNUAL DRAFT · SEASON {draft.data?.season ?? league.current_season + 1}</span><h2>{pickNumber ? `Pick ${pickNumber} · ${pickingTeam ? name(pickingTeam) : 'On the clock'}` : 'Draft board'}</h2><p>Review each prospect before adding them. Each franchise receives one pick in reverse standings order.</p></div>{pickNumber ? <span className="status-pill">{name(pickingTeam!)}</span> : <span className="status-pill">{draft.data?.selections.length ?? 0}/16 PICKS</span>}</div>
        <State loading={draft.isPending} error={draft.error}><div className="management-body"><div className="management-actions"><CreateButton onClick={() => setCreate(true)}>Add prospect</CreateButton><button className="button subtle" disabled={!isOffseason || task.isPending || !pickingTeam} onClick={() => run(async () => {const result = await managementAPI.draftRecommendation(league.id); setRecommendation(`${result.rationale} Recommended: ${draft.data?.prospects.find(prospect => prospect.id === result.prospect_id)?.profile.name ?? `Prospect ${result.prospect_id}`}`); return result})}>Get GM recommendation</button></div>{recommendation && <p className="review-rationale">{recommendation}</p>}<div className="roster-browser-controls"><label>Find prospect<input value={prospectSearch} onChange={event => {setProspectSearch(event.target.value); setProspectOffset(0)}} placeholder="Search name or universe"/></label><label>Position<select value={prospectPosition} onChange={event => {setProspectPosition(event.target.value); setProspectOffset(0)}}><option value="">All positions</option>{['C', 'LW', 'RW', 'LD', 'RD', 'G'].map(position => <option key={position}>{position}</option>)}</select></label><span className="muted">{filteredProspects.length} matching prospects · 10 per page</span></div><div className="prospects-grid">{prospectRows.map(prospect => <ProspectCard key={prospect.id} prospect={prospect} busy={task.isPending || !isOffseason} onTask={run} pickNumber={prospect.eligible_franchise_id === pickingTeam ? pickNumber : null}/>)}</div>{!filteredProspects.length && <Empty title={draft.data?.prospects.length ? 'No prospects match these filters' : 'No prospects on the board'}>Try another name or position, or add a prospect from a franchise universe.</Empty>}<Pagination offset={prospectOffset} count={filteredProspects.length - prospectOffset} pageSize={10} label="Draft prospect pages" onChange={setProspectOffset}/>{!!draft.data?.selections.length && <details className="draft-selection-history"><summary>Completed picks · {draft.data.selections.length}</summary><label>Find a drafted player<input value={pickSearch} onChange={event => {setPickSearch(event.target.value); setPickOffset(0)}} placeholder="Search drafted player"/></label><div className="table-wrap"><table><thead><tr><th>Pick</th><th>Team</th><th>Player</th><th>OVR / POT</th></tr></thead><tbody>{pickRows.map(pick => <tr key={pick.id}><td>{pick.selection_number}</td><td>{name(pick.franchise_id)}</td><td><Link to={`/players/${pick.player_id}`}>{pick.ratings_at_selection.name}</Link></td><td>{pick.ratings_at_selection.overall_rating} / {pick.ratings_at_selection.potential_rating}</td></tr>)}</tbody></table></div><Pagination offset={pickOffset} count={filteredPicks.length - pickOffset} pageSize={10} label="Draft history pages" onChange={setPickOffset}/></details>}</div></State>
      </section>

      <section className="surface-card">
        <div className="section-heading"><div><span className="eyebrow">FREE AGENCY</span><h2>Move established players</h2><p>Only players already in league history can be signed or released here.</p></div><span className="status-pill">{agents.data?.length ?? 0} AVAILABLE</span></div>
        <div className="management-body"><div className="management-form"><label>Franchise<select value={teamId} onChange={event => setTeamId(event.target.value)}><option value="">Select franchise</option>{teams.data?.filter(team => team.active).map(team => <option key={team.id} value={team.id}>{team.name}</option>)}</select></label><label>Find free agent<input value={freeAgentSearch} onChange={event => setFreeAgentSearch(event.target.value)} placeholder="Search player name or universe"/></label><label>Position<select value={freeAgentPosition} onChange={event => setFreeAgentPosition(event.target.value)}><option value="">All positions</option>{['C', 'LW', 'RW', 'LD', 'RD', 'G'].map(position => <option key={position}>{position}</option>)}</select></label><label>Free agent<select value={signPlayer} onChange={event => setSignPlayer(event.target.value)}><option value="">Select free agent</option>{freeAgentOptions.map(player => <option key={player.id} value={player.id}>{player.name} · {player.primary_position} · {player.overall_rating} OVR</option>)}</select><small className="muted">Showing up to 10 matches from {agents.data?.length ?? 0} free agents.</small></label><label>Roster slot<select value={signSlot} onChange={event => setSignSlot(event.target.value as Slot)}>{['C', 'LW', 'RW', 'LD', 'RD', 'B1', 'B2', 'B3'].map(slot => <option key={slot}>{slot}</option>)}</select></label><button className="button primary" disabled={!isOffseason || !teamId || !signPlayer || task.isPending} onClick={() => run(() => managementAPI.sign(league.id, Number(signPlayer), Number(teamId), signSlot))}>Sign player</button></div><State loading={agents.isPending} error={agents.error}>{!agents.data?.length && <p className="muted">No established free agents are available.</p>}</State>
          {teamId && <State loading={roster.isPending} error={roster.error}><label>Filter roster<input value={releaseSearch} onChange={event => setReleaseSearch(event.target.value)} placeholder="Search player name"/></label><div className="release-list">{roster.data?.filter(member => playerName(member.player_id).toLowerCase().includes(releaseSearch.toLowerCase())).slice(0, 10).map(member => <div key={member.id}><Link to={`/players/${member.player_id}`}>{member.assigned_position} · {playerName(member.player_id)}</Link><button className="button subtle" disabled={!isOffseason || task.isPending} onClick={() => run(() => managementAPI.release(league.id, member.player_id, member.id))}>Release</button></div>)}</div></State>}
        </div>
      </section>

      <details className="advanced-controls"><summary>Advanced controls</summary><ConferenceAssignments/><Panel title="Manual offseason actions" label="OPTIONAL COMMISSIONER OVERRIDES"><div className="management-body"><p className="muted">Use these only when you want to manually control the standard workflow.</p><div className="management-actions"><button className="button subtle" disabled={task.isPending || isOffseason} onClick={() => run(() => managementAPI.openOffseason(league.id, league.current_season))}>Open offseason</button><button className="button subtle" disabled={task.isPending || !isOffseason} onClick={() => run(() => managementAPI.prepareDevelopment(league.id))}>Prepare development proposals</button><button className="button subtle" disabled={task.isPending || !isOffseason || reviews.data?.some(review => review.status !== 'approved') || draft.data?.selections.length !== 16 || operation?.result.stage === 'rules_review'} onClick={() => run(() => managementAPI.advance(league.id, league.current_season))}>Finish and advance season</button></div></div></Panel></details>
    </div>}
    {create && <CreateForm kind="prospect" close={() => setCreate(false)}/>}
  </State>
}
