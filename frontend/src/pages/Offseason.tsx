import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { managementAPI } from '../api/management'
import { seasonsAPI } from '../api/seasons'
import { CreateButton, Empty, PageHeader, Panel, State } from '../components/ui'
import { CreateForm } from '../features/CreateForm'
import { useLeague } from '../hooks/useLeague'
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
  return <State loading={isPending || (!!league && teams.isPending)} error={error || teams.error}>
    <PageHeader label="FRANCHISE DEVELOPMENT" title="Offseason office">Review development, welcome the next draft class, and prepare the next season.</PageHeader>
    {!league ? <Empty title="Create a league first.">Offseason controls become available after a completed season and playoffs.</Empty> : <>
      <Panel title={`After season ${league.current_season}`} label={league.current_phase.toUpperCase()}><div className="management-body"><div className="management-actions"><button className="button primary" disabled={task.isPending || isOffseason} onClick={() => run(() => managementAPI.openOffseason(league.id, league.current_season))}>Open offseason</button><Link className="button subtle" to="/rules">Review next-season rules</Link><button className="button subtle" disabled={task.isPending || !isOffseason} onClick={() => run(() => managementAPI.prepareDevelopment(league.id))}>Prepare development proposals</button><button className="button primary" disabled={task.isPending || !isOffseason || reviews.data?.some(r => r.status !== 'approved') || draft.data?.selections.length !== 16 || operation?.result.stage === 'rules_review'} onClick={() => run(() => managementAPI.advance(league.id, league.current_season))}>Finish offseason & advance one season</button></div><p className="muted">Opening the offseason stops for rules review. Preparing development freezes that rules version. Advancement requires approved development, all sixteen draft selections, and complete next-season rosters and GMs.</p></div></Panel>
      {task.error && <p role="alert" className="form-error">{task.error.message}</p>}
      <Panel title="Development & retirement review" label="PROPOSALS · NOT YET APPLIED"><State loading={reviews.isPending || players.isPending} error={reviews.error || players.error}>{reviews.data?.length ? <div className="management-body"><div className="table-wrap"><table><thead><tr><th>Player</th><th>OVR</th><th>Next experience</th><th>Retirement decision</th><th>Review</th></tr></thead><tbody>{reviews.data.map(review => <tr key={review.id}><td><Link to={`/players/${review.player_id}`}>{playerName(review.player_id)}</Link><details><summary>Proposal details</summary><p className="review-rationale">{review.proposal.rationale}</p><pre className="calibration-result">{JSON.stringify(review.proposal, null, 2)}</pre></details></td><td>{review.proposal.previous_overall} → {review.proposal.overall_rating}</td><td>{review.proposal.league_experience}</td><td><label className="inline-check"><input type="checkbox" checked={decisions[review.id] ?? review.proposal.retire} disabled={review.status === 'approved' || task.isPending} onChange={event => {setDecisions({...decisions, [review.id]: event.target.checked}); setBatchReviewed(false)}}/>Retire permanently</label></td><td>{review.status === 'approved' ? 'Approved' : <button className="button subtle" disabled={task.isPending || !isOffseason} onClick={() => run(() => managementAPI.approveDevelopment(league.id, review.id, decisions[review.id] ?? review.proposal.retire))}>Approve decision</button>}</td></tr>)}</tbody></table></div><label className="inline-check batch-review"><input type="checkbox" checked={batchReviewed} onChange={event => setBatchReviewed(event.target.checked)}/>I reviewed all displayed ratings and retirement decisions, including the proposed formula transitions.</label><button className="button primary" disabled={!batchReviewed || task.isPending || !isOffseason || reviews.data.every(r => r.status === 'approved')} onClick={() => run(() => managementAPI.approveDevelopmentBatch(league.id, reviews.data!.map(review => ({review_id: review.id, retire: decisions[review.id] ?? review.proposal.retire}))))}>Approve reviewed batch</button></div> : <Empty title="Development is waiting for review.">After opening the offseason and reviewing its rules, prepare the experience-based proposals. Canonical character age is never used.</Empty>}</State></Panel>
      <Panel title={`Annual draft · entering season ${draft.data?.season ?? league.current_season + 1}`} label={pickNumber ? `PICK ${pickNumber} · ${pickingTeam ? name(pickingTeam) : 'AWAITING STANDINGS'}` : 'DRAFT COMPLETE'}><State loading={draft.isPending} error={draft.error}><div className="management-body"><div className="management-actions"><CreateButton onClick={() => setCreate(true)}>Propose prospect</CreateButton><button className="button subtle" disabled={!isOffseason || task.isPending || !pickingTeam} onClick={() => run(async () => {const result = await managementAPI.draftRecommendation(league.id); setRecommendation(`${result.rationale} Recommended: ${draft.data?.prospects.find(p => p.id === result.prospect_id)?.profile.name ?? `Prospect ${result.prospect_id}`}`); return result})}>Ask selecting GM for a recommendation</button></div>{recommendation && <p className="review-rationale">{recommendation}</p>}<p className="muted">Exactly one new character per franchise, in the reviewed reverse-standings order. Eligibility and ratings need explicit approval; making roster space may require releasing an established player.</p><div className="prospects-grid">{draft.data?.prospects.map(prospect => <ProspectCard key={prospect.id} prospect={prospect} busy={task.isPending || !isOffseason} onTask={run} pickNumber={prospect.eligible_franchise_id === pickingTeam ? pickNumber : null}/>)}</div>{!draft.data?.prospects.length && <Empty title="No draft class has been proposed.">Add eligible characters yourself, or explicitly request AI scouting and review its proposals before adding them.</Empty>}
        {!!draft.data?.selections.length && <div className="table-wrap"><table><thead><tr><th>Pick</th><th>Franchise</th><th>Player</th><th>OVR / POT at selection</th></tr></thead><tbody>{draft.data.selections.map(pick => <tr key={pick.id}><td>{pick.selection_number}</td><td>{name(pick.franchise_id)}</td><td><Link to={`/players/${pick.player_id}`}>{pick.ratings_at_selection.name}</Link></td><td>{pick.ratings_at_selection.overall_rating} / {pick.ratings_at_selection.potential_rating}</td></tr>)}</tbody></table></div>}
      </div></State></Panel>
      <Panel title="Established-player free agency" label="NO NEW CHARACTERS ENTER HERE"><div className="management-body"><div className="management-form"><label>Franchise<select value={teamId} onChange={event => setTeamId(event.target.value)}><option value="">Select franchise</option>{teams.data?.filter(t => t.active).map(t => <option key={t.id} value={t.id}>{t.name}</option>)}</select></label><label>Established free agent<select value={signPlayer} onChange={event => setSignPlayer(event.target.value)}><option value="">Select free agent</option>{agents.data?.map(p => <option key={p.id} value={p.id}>{p.name} · {p.primary_position} · {p.overall_rating} OVR</option>)}</select></label><label>Roster slot<select value={signSlot} onChange={event => setSignSlot(event.target.value as Slot)}>{['C', 'LW', 'RW', 'LD', 'RD', 'G', 'B1', 'B2', 'B3'].map(slot => <option key={slot}>{slot}</option>)}</select></label><button className="button primary" disabled={!isOffseason || !teamId || !signPlayer || task.isPending} onClick={() => run(() => managementAPI.sign(league.id, Number(signPlayer), Number(teamId), signSlot))}>Sign player</button></div><State loading={agents.isPending} error={agents.error}>{!agents.data?.length && <p className="muted">No established free agents are available.</p>}</State>
        {teamId && <State loading={roster.isPending} error={roster.error}><div className="release-list">{roster.data?.map(member => <div key={member.id}><Link to={`/players/${member.player_id}`}>{member.assigned_position} · {playerName(member.player_id)}</Link><button className="button subtle" disabled={!isOffseason || task.isPending} onClick={() => run(() => managementAPI.release(league.id, member.player_id, member.id))}>Release player</button></div>)}</div></State>}
      </div></Panel>
    </>}
    {create && <CreateForm kind="prospect" close={() => setCreate(false)}/>}
  </State>
}
