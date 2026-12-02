import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { managementAPI } from '../api/management'
import { Empty, PageHeader, Panel, State, humanize } from '../components/ui'
import { useLeague } from '../hooks/useLeague'
import type { Attributes, FranchiseInput, GoalieAttributes, PlayerInput } from '../types'
import type { AIContent, AIFranchise } from '../types/management'
import { Pagination } from '../components/Pagination'

const purposes = ['season_recap', 'hockey_news', 'gm_dialogue', 'strategy_explanation', 'character_scouting', 'draft_prospects']

function ReviewDraft({usageId, content, franchiseId, alreadyArchived}: {usageId: number; content: AIContent; franchiseId: number | null; alreadyArchived: boolean}) {
  const {league} = useLeague()
  const cache = useQueryClient()
  const [title, setTitle] = useState(content.title)
  const [body, setBody] = useState(content.body)
  const [reviewed, setReviewed] = useState(false)
  const task = useMutation({mutationFn: (action: () => Promise<unknown>) => action(), onSuccess: async () => {await cache.invalidateQueries()}})
  return <Panel title="Review the AI draft" label="NO LEAGUE RECORDS CHANGE UNTIL THEIR OWN REVIEWED WORKFLOWS"><div className="management-body"><label>Title<input maxLength={200} value={title} onChange={event => setTitle(event.target.value)} disabled={alreadyArchived}/></label><label>Story or explanation<textarea className="story-editor" maxLength={6000} value={body} onChange={event => setBody(event.target.value)} disabled={alreadyArchived}/></label><details><summary>Review stated facts and game references</summary><ul>{content.facts.map((fact, index) => <li key={index}>{fact}</li>)}</ul><div className="management-actions">{content.source_game_ids.map(id => <Link key={id} className="text-link" to={`/games/${id}`}>Recorded game #{id}</Link>)}</div></details><label className="inline-check"><input type="checkbox" checked={reviewed} onChange={event => setReviewed(event.target.checked)} disabled={alreadyArchived}/>I reviewed the text and checked its facts against league records.</label><button className="button primary" disabled={!reviewed || task.isPending || alreadyArchived || !title.trim() || !body.trim()} onClick={() => task.mutate(() => managementAPI.approveStory(league!.id, usageId, title, body))}>{alreadyArchived ? 'Saved in local news archive' : 'Accept reviewed text into local archive'}</button>
    {!!content.proposed_characters.length && <><h3 className="section-subtitle">Proposed characters · require separate eligibility and rating review</h3>{content.proposed_characters.map((character, index) => <article className="prospect-card" key={index}><h3>{character.name}</h3><p>{character.character_universe} · {character.primary_position} · {character.overall_rating} OVR / {character.potential_rating} POT</p><p className="review-rationale">{character.rationale}</p><details><summary>Inspect suggested attributes</summary><pre className="calibration-result">{JSON.stringify(character, null, 2)}</pre></details><button className="button subtle" disabled={task.isPending || !franchiseId || league?.current_phase !== 'offseason'} onClick={() => task.mutate(() => {
      const profile: PlayerInput = {name: character.name, character_universe: character.character_universe, primary_position: character.primary_position, secondary_positions: [], archetype: character.archetype, overall_rating: character.overall_rating, potential_rating: character.potential_rating, league_experience: 0, career_status: 'active', attributes: {season: league!.current_season + 1, ...Object.fromEntries(character.attributes.map(a => [a.attribute, a.value]))} as Attributes, goalie_attributes: character.primary_position === 'G' ? {season: league!.current_season + 1, ...Object.fromEntries(character.goalie_attributes.map(a => [a.attribute, a.value]))} as GoalieAttributes : null, franchise_id: null, assigned_position: null}
      return managementAPI.createProspect(league!.id, franchiseId!, profile)
    })}>Add to proposed draft pool</button></article>)}</>}
    {task.error && <p role="alert" className="form-error">{task.error.message}</p>}
  </div></Panel>
}

function ReviewFranchiseIdeas({content}: {content: AIContent}) {
  const {league} = useLeague()
  const cache = useQueryClient()
  const task = useMutation({mutationFn: (idea: AIFranchise) => {
    const franchise: FranchiseInput = {league_id: league!.id, name: idea.name, abbreviation: idea.abbreviation, conference: null, character_universe: idea.character_universe, description: idea.description, primary_color: idea.primary_color, secondary_color: idea.secondary_color, founding_season: league!.current_season, active: true}
    return api.createFranchise(franchise)
  }, onSuccess: async () => {await cache.invalidateQueries()}})
  return <Panel title="Review franchise ideas" label="AI SUGGESTIONS NEVER CHANGE THE LEAGUE ON THEIR OWN"><div className="management-body"><p className="muted">Choose an idea to create it, or open Add franchise to edit its details first. Assign conferences separately during setup or the offseason.</p>{(content.proposed_franchises ?? []).map((idea, index) => <article className="prospect-card" key={`${idea.abbreviation}-${index}`}><h3>{idea.name} <span className="eyebrow">{idea.abbreviation}</span></h3><p>{idea.character_universe} · Conference pending</p><p>{idea.description}</p><div className="color-chips"><span style={{background: idea.primary_color}}/><code>{idea.primary_color}</code><span style={{background: idea.secondary_color}}/><code>{idea.secondary_color}</code></div><p className="review-rationale">{idea.rationale}</p><button className="button subtle" disabled={task.isPending} onClick={() => task.mutate(idea)}>Create this franchise</button></article>)}{task.error && <p role="alert" className="form-error">{task.error.message}</p>}</div></Panel>
}

export function AIStudio() {
  const {league, isPending, error} = useLeague()
  const cache = useQueryClient()
  const [purpose, setPurpose] = useState('season_recap')
  const [franchise, setFranchise] = useState('')
  const [notes, setNotes] = useState('')
  const [selectedUsage, setSelectedUsage] = useState<number>()
  const [usageOffset, setUsageOffset] = useState(0)
  const [storyOffset, setStoryOffset] = useState(0)
  const status = useQuery({queryKey: ['ai-status', league?.id], queryFn: () => managementAPI.aiStatus(league!.id), enabled: !!league})
  const teams = useQuery({queryKey: ['franchises', league?.id], queryFn: () => api.franchises(league!.id), enabled: !!league})
  const usage = useQuery({queryKey: ['ai-usage', league?.id, usageOffset], queryFn: () => managementAPI.aiUsage(league!.id, usageOffset), enabled: !!league})
  const stories = useQuery({queryKey: ['stories', league?.id, storyOffset], queryFn: () => managementAPI.stories(league!.id, storyOffset), enabled: !!league})
  const generate = useMutation({mutationFn: () => managementAPI.aiGenerate(league!.id, purpose, franchise ? Number(franchise) : null, notes), onSuccess: async result => {setUsageOffset(0); await cache.invalidateQueries(); setSelectedUsage(result.usage_id)}})
  const connect = useMutation({mutationFn: () => managementAPI.chatgptAction(league!.id, 'sign-in'), onSuccess: async () => {await cache.invalidateQueries({queryKey: ['ai-status', league?.id]})}})
  const disconnect = useMutation({mutationFn: () => managementAPI.chatgptAction(league!.id, 'disconnect'), onSuccess: async () => {await cache.invalidateQueries({queryKey: ['ai-status', league?.id]})}})
  const selected = usage.data?.find(item => item.id === selectedUsage)
  return <State loading={isPending || (!!league && status.isPending)} error={error || status.error}>
    <PageHeader label="OPTIONAL EDITORIAL ASSISTANCE" title="Scouting & stories">AI can propose and explain. League rules, calculations, and records stay in the deterministic backend.</PageHeader>
    {!league ? <Empty title="Create a league first.">Optional AI requests use a selected league's public context.</Empty> : <>
      <Panel title="ChatGPT plan connection" label="LOCAL SIGN-IN · NO API KEY"><div className="management-body"><p className="muted">{status.data?.chatgpt.session.sharing ? `Connected${status.data.chatgpt.session.identity?.email ? ` as ${status.data.chatgpt.session.identity.email}` : ''}. AI requests can use your ChatGPT plan allowance.` : 'Connect your ChatGPT account. You can choose whether to share plan usage in the authorization flow.'}</p><div className="management-actions">{status.data?.chatgpt.session.sharing ? <button className="button subtle" disabled={disconnect.isPending} onClick={() => disconnect.mutate()}>Disconnect ChatGPT</button> : <button className="button primary" disabled={connect.isPending || status.data?.chatgpt.session.status === 'unavailable'} onClick={() => connect.mutate()}>{connect.isPending ? 'Waiting for browser sign-in…' : 'Continue with ChatGPT'}</button>}<a className="text-link" href="https://chatgpt.com/settings/usage" target="_blank" rel="noreferrer">Manage ChatGPT usage</a></div>{(connect.error || disconnect.error) && <p role="alert" className="form-error">{connect.error?.message ?? disconnect.error?.message}</p>}</div></Panel>
      <Panel title={status.data?.configured ? `Explicit AI request · ${status.data.provider}` : 'AI is unconfigured'} label="THE LEAGUE RUNS WITHOUT AI"><div className="management-body"><p className="muted">{status.data?.configured ? `${status.data.daily_calls}/${status.data.daily_call_limit} daily requests · ${status.data.reserved_tokens_today}/${status.data.daily_token_budget} reserved. ${status.data.note}` : 'Connect ChatGPT above, or configure OPENAI_API_KEY and CHL_AI_MODEL in backend/.env.'}</p><form className="ai-request-form" onSubmit={event => {event.preventDefault(); generate.mutate()}}><div className="management-form"><label>Purpose<select value={purpose} onChange={event => setPurpose(event.target.value)}>{purposes.map(item => <option key={item} value={item}>{humanize(item)}</option>)}</select></label><label>Franchise context<select value={franchise} onChange={event => setFranchise(event.target.value)}><option value="">League-wide</option>{teams.data?.map(team => <option key={team.id} value={team.id}>{team.name}</option>)}</select></label></div><label>Commissioner notes<textarea maxLength={1000} value={notes} onChange={event => setNotes(event.target.value)} placeholder="Optional direction for this explicit request"/></label><button className="button primary" disabled={!status.data?.configured || generate.isPending}>{generate.isPending ? 'Generating structured draft…' : 'Generate draft'}</button></form>{generate.error && <p role="alert" className="form-error">{generate.error.message}</p>}</div></Panel>
      {selected?.result && (selected.purpose === 'franchise_ideas' ? <ReviewFranchiseIdeas key={selected.id} content={selected.result}/> : <ReviewDraft key={selected.id} usageId={selected.id} content={selected.result} franchiseId={franchise ? Number(franchise) : null} alreadyArchived={selected.story_id !== null}/>)}
      <Panel title="Request history & usage" label="BOUNDED, LOGGED REQUESTS"><State loading={usage.isPending} error={usage.error}>{usage.data?.length ? <div className="table-wrap"><table><thead><tr><th>Season</th><th>Purpose</th><th>Model</th><th>Input / output</th><th>Reserved budget</th><th>Result</th></tr></thead><tbody>{usage.data.map(item => <tr key={item.id}><td>{item.season}</td><td>{humanize(item.purpose)}</td><td>{item.model}</td><td>{item.input_tokens} / {item.output_tokens}</td><td>{item.reserved_tokens}</td><td>{item.result ? <button className="button subtle" onClick={() => setSelectedUsage(item.id)}>Review draft</button> : humanize(item.status)}</td></tr>)}</tbody></table></div> : <Empty title="No AI requests have been made.">Nothing runs automatically when a page opens or a season advances.</Empty>}</State></Panel>
      <Panel title="Local league news archive" label="COMMISSIONER-REVIEWED TEXT"><State loading={stories.isPending} error={stories.error}>{stories.data?.length ? <div className="story-list">{stories.data.map(story => <article key={story.id}><span className="eyebrow">SEASON {story.season} · {story.source}</span><h2>{story.title}</h2><p>{story.body}</p></article>)}</div> : <Empty title="No reviewed stories yet.">Generated drafts appear here only after explicit commissioner review.</Empty>}</State></Panel>
      <Panel title="Browse the archives" label="PRESERVED ACROSS SEASONS"><div className="management-body"><p>AI request history</p><Pagination offset={usageOffset} count={usage.data?.length ?? 0} onChange={value => {setUsageOffset(value); setSelectedUsage(undefined)}}/><p>Reviewed stories</p><Pagination offset={storyOffset} count={stories.data?.length ?? 0} onChange={setStoryOffset}/></div></Panel>
    </>}
  </State>
}
