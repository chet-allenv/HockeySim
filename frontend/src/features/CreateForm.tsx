import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { X } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { managementAPI } from '../api/management'
import { useLeague } from '../hooks/useLeague'
import type { Attributes, GMAttributes, GoalieAttributes, PlayerInput, Position, Slot } from '../types'
import type { AIFranchise } from '../types/management'
import { humanize } from '../components/ui'

type Kind = 'league' | 'franchise' | 'player' | 'gm' | 'prospect'
const skaterKeys = ['skating', 'shooting', 'passing', 'defense', 'physicality', 'hockey_iq', 'stamina', 'discipline'] as const
const goalieKeys = ['reflexes', 'positioning', 'glove', 'blocking', 'rebound_control', 'movement', 'hockey_iq', 'stamina'] as const
const gmKeys = ['trading', 'drafting', 'player_development', 'negotiation', 'analytics', 'leadership', 'risk_management'] as const
const positions: Position[] = ['C', 'LW', 'RW', 'LD', 'RD', 'G']

function Field({name, label, type = 'text', required = true, ...props}: {name: string; label: string; type?: string; required?: boolean; min?: number; max?: number; maxLength?: number; defaultValue?: string | number; placeholder?: string; pattern?: string}) {
  return <label>{label}<input name={name} type={type} required={required} {...props}/></label>
}
function Ratings({keys, prefix = ''}: {keys: readonly string[]; prefix?: string}) {
  return <div className="ratings-inputs">{keys.map(key => <Field key={key} name={`${prefix}${key}`} label={humanize(key)} type="number" min={1} max={99}/>)}</div>
}

export function CreateForm({kind, close}: {kind: Kind; close: () => void}) {
  const {league, choose} = useLeague()
  const isPlayer = kind === 'player' || kind === 'prospect'
  const cache = useQueryClient()
  const dialog = useRef<HTMLDialogElement>(null)
  const formRef = useRef<HTMLFormElement>(null)
  const [ideaPrompt, setIdeaPrompt] = useState('')
  const teams = useQuery({queryKey: ['franchises', league?.id], queryFn: () => api.franchises(league?.id), enabled: !!league})
  const aiStatus = useQuery({queryKey: ['ai-status', league?.id], queryFn: () => managementAPI.aiStatus(league!.id), enabled: kind === 'franchise' && !!league})
  const franchiseIdeas = useMutation({mutationFn: () => {
    if (!league) throw new Error('Create a league first.')
    return managementAPI.aiGenerate(league.id, 'franchise_ideas', null, ideaPrompt)
  }})
  const mutation = useMutation({
    mutationFn: async (form: FormData) => {
      const s = (key: string) => String(form.get(key) ?? '').trim()
      const n = (key: string) => Number(s(key))
      const ratings = (keys: readonly string[], prefix = '') => Object.fromEntries(keys.map(key => [key, n(prefix + key)]))
      if (kind === 'league') {
        const created = await api.createLeague({name: s('name'), current_season: n('current_season')})
        choose(created.id)
        return
      }
      if (kind === 'franchise') {
        if (!league) throw new Error('Create a league first.')
        await api.createFranchise({league_id: league.id, name: s('name'), abbreviation: s('abbreviation').toUpperCase(), conference: null, character_universe: s('character_universe'), description: s('description'), primary_color: s('primary_color'), secondary_color: s('secondary_color'), founding_season: league.current_season, active: true})
      }
      if (isPlayer) {
        const input: PlayerInput = {name: s('name'), character_universe: s('character_universe'), primary_position: s('primary_position') as Position, secondary_positions: form.getAll('secondary_positions').map(String) as Position[], archetype: s('archetype'), overall_rating: n('overall_rating'), potential_rating: n('potential_rating'), league_experience: kind === 'prospect' ? 0 : n('league_experience'), career_status: 'active', attributes: {season: league?.current_season ?? 1, ...ratings(skaterKeys)} as Attributes, goalie_attributes: s('primary_position') === 'G' ? {season: league?.current_season ?? 1, ...ratings(goalieKeys, 'g_')} as GoalieAttributes : null, franchise_id: kind === 'player' && s('franchise_id') ? n('franchise_id') : null, assigned_position: kind === 'player' && s('franchise_id') ? s('assigned_position') as Slot : null, portrait_path: s('portrait_path') || null, portrait_source: s('portrait_source') || null, portrait_license: s('portrait_license') || null}
        input.morale = n('morale')
        input.consistency = n('consistency')
        input.injury_proneness = n('injury_proneness')
        if (kind === 'prospect') {
          if (!league || !s('franchise_id')) throw new Error('Choose the prospectâ€™s eligible franchise.')
          await managementAPI.createProspect(league.id, n('franchise_id'), input)
        } else await api.createPlayer(input)
      }
      if (kind === 'gm') {
        await api.createGM({character_name: s('name'), character_universe: s('character_universe'), current_franchise_id: s('franchise_id') ? n('franchise_id') : null, former_player_id: s('former_player_id') ? n('former_player_id') : null, executive_experience: n('executive_experience'), archetype: s('archetype'), attributes: ratings(gmKeys) as unknown as GMAttributes})
      }
    },
    onSuccess: async () => { await cache.invalidateQueries(); close() },
  })
  useEffect(() => { dialog.current?.showModal() }, [])
  const submit = (event: FormEvent<HTMLFormElement>) => { event.preventDefault(); mutation.mutate(new FormData(event.currentTarget)) }
  const useFranchiseIdea = (idea: AIFranchise) => {
    const fields = {name: idea.name, abbreviation: idea.abbreviation, character_universe: idea.character_universe, description: idea.description, primary_color: idea.primary_color, secondary_color: idea.secondary_color}
    for (const [name, value] of Object.entries(fields)) {
      const field = formRef.current?.elements.namedItem(name)
      if (field instanceof HTMLInputElement || field instanceof HTMLTextAreaElement) field.value = value
    }
  }
  return <dialog ref={dialog} className="create-dialog" onCancel={event => { if (mutation.isPending || franchiseIdeas.isPending) event.preventDefault(); else close() }}>
    <form ref={formRef} onSubmit={submit}>
      <div className="dialog-header"><div><span className="eyebrow">COMMISSIONER TOOLS</span><h2>Create {kind === 'gm' ? 'general manager' : kind}</h2></div><button type="button" className="icon-button" aria-label="Close form" onClick={close} disabled={mutation.isPending || franchiseIdeas.isPending}><X/></button></div>
      <p className="muted">{kind === 'player' ? 'Founding players require commissioner-approved ratings. Enter every attribute explicitly.' : 'Add your approved league records. All changes are saved locally.'}</p>
      <div className="form-grid">
        <Field name="name" label={kind === 'gm' ? 'Character name' : 'Name'} maxLength={120}/>
        {kind === 'league' && <Field name="current_season" label="Starting season" type="number" min={1} defaultValue={1}/>}
        {kind !== 'league' && <Field name="character_universe" label="Character universe" maxLength={120}/>}
        {kind === 'franchise' && <>
          <Field name="abbreviation" label="Abbreviation" maxLength={5} pattern="[A-Z0-9]{2,5}" placeholder="2â€“5 uppercase letters"/>
          <Field name="primary_color" label="Primary color" type="color" defaultValue="#173B45"/>
          <Field name="secondary_color" label="Secondary color" type="color" defaultValue="#E5B65A"/>
          <label className="wide">Roster identity brief<textarea name="description" maxLength={3000} placeholder="Define eligible characters or source material, the team's angle, and anything to exclude. Example: Hogwarts students and staff from the original seven books; emphasize Quidditch; exclude Fantastic Beasts characters."/></label>
          <p className="muted wide">The AI uses this brief when proposing founding players and draft prospects. Be specific when a universe name covers multiple series or character groups.</p>
          <section className="wide"><h3>AI franchise ideas</h3><p className="muted">Enter the franchise universe or theme, such as Star Wars. AI will suggest names, abbreviations, descriptions, and colors. Conference assignment happens separately.</p><label>Franchise universe or theme<input value={ideaPrompt} onChange={event => setIdeaPrompt(event.target.value)} maxLength={1000} placeholder="Star Wars"/></label><div className="management-actions"><button type="button" className="button subtle" disabled={!aiStatus.data?.configured || franchiseIdeas.isPending || !ideaPrompt.trim()} onClick={() => franchiseIdeas.mutate()}>{franchiseIdeas.isPending ? 'Generating ideas...' : 'Generate franchise ideas'}</button>{!aiStatus.data?.configured && <Link className="text-link" to="/ai" onClick={close}>Connect ChatGPT in Scouting & stories</Link>}</div>{franchiseIdeas.error && <p role="alert" className="form-error">{franchiseIdeas.error.message}</p>}{franchiseIdeas.data?.content.proposed_franchises?.map((idea, index) => <article className="prospect-card" key={`${idea.abbreviation}-${index}`}><h4>{idea.name} <span className="eyebrow">{idea.abbreviation}</span></h4><p>{idea.character_universe} ? Conference pending</p><p>{idea.description}</p><div className="color-chips"><span style={{background: idea.primary_color}}/><code>{idea.primary_color}</code><span style={{background: idea.secondary_color}}/><code>{idea.secondary_color}</code></div><p className="review-rationale">{idea.rationale}</p><button type="button" className="button subtle" onClick={() => useFranchiseIdea(idea)}>Use this idea</button></article>)}</section>
        </>}
        {(isPlayer || kind === 'gm') && <>
          <Field name="archetype" label={kind === 'gm' ? 'Public philosophy' : 'Archetype'} maxLength={80}/>
          <label>Franchise<select name="franchise_id" defaultValue=""><option value="">Unassigned</option>{teams.data?.filter(t => t.active).map(t => <option key={t.id} value={t.id}>{t.name}</option>)}</select></label>
          {teams.isError && <p role="alert" className="form-error wide">Franchises could not be loaded: {teams.error.message}</p>}
        </>}
        {isPlayer && <>
          <label>Primary position<select name="primary_position" defaultValue="C">{positions.map(p => <option key={p}>{p}</option>)}</select></label>
          {kind === 'player' && <label>Roster slot (if assigned)<select name="assigned_position" defaultValue="B1">{[...positions, 'B1', 'B2', 'B3'].map(p => <option key={p}>{p}</option>)}</select></label>}
          <label>Secondary positions (optional)<select name="secondary_positions" multiple aria-label="Secondary positions">{positions.map(p => <option key={p}>{p}</option>)}</select></label>
          <Field name="overall_rating" label="Overall rating" type="number" min={1} max={99}/>
          <Field name="potential_rating" label="Potential rating" type="number" min={1} max={99}/>
          {kind === 'player' && <Field name="league_experience" label="Seasons played" type="number" min={0} defaultValue={0}/>}
          <Field name="morale" label="Morale (neutral 50)" type="number" min={1} max={99} defaultValue={50}/>
          <Field name="consistency" label="Consistency" type="number" min={1} max={99} defaultValue={50}/>
          <Field name="injury_proneness" label="Injury proneness" type="number" min={1} max={99} defaultValue={50}/>
        </>}
        {kind === 'gm' && <><Field name="executive_experience" label="Executive experience" type="number" min={0} defaultValue={0}/><Field name="former_player_id" label="Former player ID (optional)" type="number" min={1} required={false}/></>}
      </div>
      {isPlayer && <>
        <h3>Player attributes Â· 1â€“99</h3><Ratings keys={skaterKeys}/>
        <details><summary>Goalie attributes (required for goalies)</summary><p className="muted">Fill all eight when primary position is G.</p><div className="ratings-inputs">{goalieKeys.map(key => <Field key={key} name={`g_${key}`} label={humanize(key)} type="number" min={1} max={99} required={false}/>)}</div></details>
        <details><summary>Approved portrait reference</summary><div className="form-grid"><Field name="portrait_path" label="Approved URL or /portraits/filename" required={false} maxLength={500}/><Field name="portrait_source" label="Source / attribution" required={false} maxLength={300}/><Field name="portrait_license" label="License / permission" required={false} maxLength={300}/></div></details>
      </>}
      {kind === 'gm' && <><h3>Public attributes Â· 1â€“99</h3><Ratings keys={gmKeys}/></>}
      {mutation.error && <p role="alert" className="form-error">{mutation.error.message}</p>}
      <footer className="dialog-footer"><button type="button" className="button subtle" onClick={close} disabled={mutation.isPending || franchiseIdeas.isPending}>Cancel</button><button className="button primary" type="submit" disabled={mutation.isPending || franchiseIdeas.isPending}>{mutation.isPending ? 'Savingâ€¦' : `Create ${kind === 'gm' ? 'GM' : kind}`}</button></footer>
    </form>
  </dialog>
}
