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
  const [characterSearch, setCharacterSearch] = useState('')
  const [characterPosition, setCharacterPosition] = useState('')
  const [characterOffset, setCharacterOffset] = useState(0)
  const task = useMutation({mutationFn: (action: () => Promise<unknown>) => action(), onSuccess: async () => {await cache.invalidateQueries()}})
  const filteredCharacters = content.proposed_characters.filter(character => `${character.name} ${character.character_universe}`.toLowerCase().includes(characterSearch.toLowerCase()) && (!characterPosition || character.primary_position === characterPosition))
  const visibleCharacters = filteredCharacters.slice(characterOffset, characterOffset + 10)
  return <Panel title="Review the AI draft" label="NO LEAGUE RECORDS CHANGE UNTIL THEIR OWN REVIEWED WORKFLOWS"><div className="management-body"><label>Title<input maxLength={200} value={title} onChange={event => setTitle(event.target.value)} disabled={alreadyArchived}/></label><label>Story or explanation<textarea className="story-editor" maxLength={6000} value={body} onChange={event => setBody(event.target.value)} disabled={alreadyArchived}/></label><details><summary>Review stated facts and game references</summary><ul>{content.facts.map((fact, index) => <li key={index}>{fact}</li>)}</ul><div className="management-actions">{content.source_game_ids.map(id => <Link key={id} className="text-link" to={`/games/${id}`}>Recorded game #{id}</Link>)}</div></details><label className="inline-check"><input type="checkbox" checked={reviewed} onChange={event => setReviewed(event.target.checked)} disabled={alreadyArchived}/>I reviewed the text and checked its facts against league records.</label><button className="button primary" disabled={!reviewed || task.isPending || alreadyArchived || !title.trim() || !body.trim()} onClick={() => task.mutate(() => managementAPI.approveStory(league!.id, usageId, title, body))}>{alreadyArchived ? 'Saved in local news archive' : 'Accept reviewed text into local archive'}</button>
    {!!content.proposed_characters.length && <><h3 className="section-subtitle">Proposed characters · require separate eligibility and rating review</h3><div className="roster-browser-controls"><label>Find character<input value={characterSearch} onChange={event => {setCharacterSearch(event.target.value); setCharacterOffset(0)}} placeholder="Search name or universe"/></label><label>Position<select value={characterPosition} onChange={event => {setCharacterPosition(event.target.value); setCharacterOffset(0)}}><option value="">All positions</option>{['C', 'LW', 'RW', 'LD', 'RD', 'G'].map(position => <option key={position}>{position}</option>)}</select></label><span className="muted">{filteredCharacters.length} characters · 10 per page</span></div>{visibleCharacters.map((character, index) => <article className="prospect-card" key={`${character.name}-${character.character_universe}-${index}`}><h3>{character.name}</h3><p>{character.character_universe} · {character.primary_position} · {character.overall_rating} OVR / {character.potential_rating} POT</p><p className="review-rationale">{character.rationale}</p><details><summary>Inspect suggested attributes</summary><pre className="calibration-result">{JSON.stringify(character, null, 2)}</pre></details><button className="button subtle" disabled={task.isPending || !franchiseId || league?.current_phase !== 'offseason'} onClick={() => task.mutate(() => {
      const profile: PlayerInput = {name: character.name, character_universe: character.character_universe, primary_position: character.primary_position, secondary_positions: [], archetype: character.archetype, overall_rating: character.overall_rating, potential_rating: character.potential_rating, league_experience: 0, career_status: 'active', attributes: {season: league!.current_season + 1, ...Object.fromEntries(character.attributes.map(a => [a.attribute, a.value]))} as Attributes, goalie_attributes: character.primary_position === 'G' ? {season: league!.current_season + 1, ...Object.fromEntries(character.goalie_attributes.map(a => [a.attribute, a.value]))} as GoalieAttributes : null, franchise_id: null, assigned_position: null}
      return managementAPI.createProspect(league!.id, franchiseId!, profile)
    })}>Add to proposed draft pool</button></article>)}{!filteredCharacters.length && <Empty title="No characters match those filters">Search a different name or select another position.</Empty>}<Pagination offset={characterOffset} count={filteredCharacters.length - characterOffset} pageSize={10} label="Proposed character pages" onChange={setCharacterOffset}/></>}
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
  const selected = usage.data?.find(item => item.id === selectedUsage && item.status === 'complete')
  const connected = !!status.data?.chatgpt.session.sharing
  const ready = !!status.data?.configured

  return <State loading={isPending || (!!league && status.isPending)} error={error || status.error}>
    <div className="sport-page ai-studio-page">
      <PageHeader label="SCOUTING & MEDIA" title="AI studio">Connect, make one request, and review the result. Nothing enters league records without its own approval.</PageHeader>
      {!league ? <Empty title="Create a league first.">Optional AI requests use a selected league's public context.</Empty> : <>
        <section className="hero-card ai-hero">
          <div><span className="eyebrow">OPTIONAL ASSISTANCE</span><h2>{ready ? 'Your scouting desk is ready.' : 'Connect your scouting desk.'}</h2><p>AI can draft ideas and stories from league context. Ratings, standings, and game results remain controlled by HockeySim.</p></div>
          <span className={`status-pill ${ready ? 'ready' : 'warning'}`}>{ready ? (connected ? 'CHATGPT CONNECTED' : 'AI READY') : 'NOT CONNECTED'}</span>
        </section>

        <div className="dashboard-grid ai-workflow-grid">
          <section className="surface-card ai-connect-card">
            <header className="card-heading"><span className="step-number">01</span><div><span className="eyebrow">CONNECTION</span><h2>Connect ChatGPT</h2></div></header>
            <div className="management-body"><p>{connected ? 'ChatGPT plan usage is available for requests you start.' : ready ? 'AI is configured. You can optionally connect ChatGPT for plan usage.' : 'Sign in locally and choose whether to share ChatGPT plan usage.'}</p>
            <div className="management-actions">{connected ? <button className="button subtle" disabled={disconnect.isPending} onClick={() => disconnect.mutate()}>{disconnect.isPending ? 'Disconnecting…' : 'Disconnect ChatGPT'}</button> : <button className="button primary" disabled={connect.isPending || status.data?.chatgpt.session.status === 'unavailable'} onClick={() => connect.mutate()}>{connect.isPending ? 'Waiting for browser sign-in…' : 'Continue with ChatGPT'}</button>}<a className="text-link" href="https://chatgpt.com/settings/usage" target="_blank" rel="noreferrer">Usage settings</a></div>
            {(connect.error || disconnect.error) && <p role="alert" className="form-error">{connect.error?.message ?? disconnect.error?.message}</p>}</div>
          </section>

          <section className="surface-card ai-request-card">
            <header className="card-heading"><span className="step-number">02</span><div><span className="eyebrow">NEW REQUEST</span><h2>Ask for a draft</h2></div></header>
            <div className="management-body">
            {ready ? <>
              <div className="stat-strip ai-usage-strip"><div className="metric"><span>Requests today</span><strong>{status.data?.daily_calls ?? 0}<small> / {status.data?.daily_call_limit ?? 0}</small></strong></div><div className="metric"><span>Reserved usage</span><strong>{status.data?.reserved_tokens_today ?? 0}<small> / {status.data?.daily_token_budget ?? 0}</small></strong></div></div>
              <form className="ai-request-form" onSubmit={event => {event.preventDefault(); generate.mutate()}}>
                <div className="management-form"><label>What do you need?<select value={purpose} onChange={event => setPurpose(event.target.value)}>{purposes.map(item => <option key={item} value={item}>{humanize(item)}</option>)}</select></label><label>Team<select value={franchise} onChange={event => setFranchise(event.target.value)}><option value="">League-wide</option>{teams.data?.map(team => <option key={team.id} value={team.id}>{team.name}</option>)}</select></label></div>
                <label>Direction for the AI<textarea maxLength={1000} value={notes} onChange={event => setNotes(event.target.value)} placeholder="Optional: focus, tone, or questions for this request"/></label>
                <button className="button primary action-card" disabled={generate.isPending}>{generate.isPending ? 'Preparing your draft…' : 'Generate draft'}</button>
              </form>
            </> : <div className="empty-connection"><p>Connect ChatGPT above or configure an OpenAI API key in the backend. Requests only run when you press Generate draft.</p><Link className="text-link" to="/settings">View app settings</Link></div>}
            {generate.error && <p role="alert" className="form-error">{generate.error.message}</p>}
            </div>
          </section>
        </div>

        {selected?.result && <div className="ai-review-stage">
          <header className="card-heading"><span className="step-number">03</span><div><span className="eyebrow">COMMISSIONER REVIEW</span><h2>Review this draft</h2></div></header>
          {selected.purpose === 'franchise_ideas' ? <ReviewFranchiseIdeas key={selected.id} content={selected.result}/> : <ReviewDraft key={selected.id} usageId={selected.id} content={selected.result} franchiseId={franchise ? Number(franchise) : null} alreadyArchived={selected.story_id !== null}/>}
        </div>}

        <details className="archive-drawer">
          <summary>Past requests and usage</summary>
          <Panel title="Request history" label="BOUNDED, LOGGED REQUESTS"><State loading={usage.isPending} error={usage.error}>{usage.data?.length ? <div className="game-scoreboard"><table><thead><tr><th>Season</th><th>Purpose</th><th>Model</th><th>Input / output</th><th>Reserved budget</th><th>Result</th></tr></thead><tbody>{usage.data.map(item => <tr key={item.id}><td>{item.season}</td><td>{humanize(item.purpose)}</td><td>{item.model}</td><td>{item.input_tokens} / {item.output_tokens}</td><td>{item.reserved_tokens}</td><td>{item.status === 'complete' && item.result ? <button className="button subtle" onClick={() => setSelectedUsage(item.id)}>Review draft</button> : humanize(item.status)}</td></tr>)}</tbody></table><Pagination offset={usageOffset} count={usage.data.length} onChange={value => {setUsageOffset(value); setSelectedUsage(undefined)}}/></div> : <Empty title="No AI requests have been made.">Nothing runs automatically when a page opens or a season advances.</Empty>}</State></Panel>
          <Panel title="Local league news archive" label="COMMISSIONER-REVIEWED TEXT"><State loading={stories.isPending} error={stories.error}>{stories.data?.length ? <div className="story-list">{stories.data.map(story => <article key={story.id}><span className="eyebrow">SEASON {story.season} · {story.source}</span><h2>{story.title}</h2><p>{story.body}</p></article>)}<Pagination offset={storyOffset} count={stories.data.length} onChange={setStoryOffset}/></div> : <Empty title="No reviewed stories yet.">Generated drafts appear here only after explicit commissioner review.</Empty>}</State></Panel>
        </details>
      </>}
    </div>
  </State>
}
