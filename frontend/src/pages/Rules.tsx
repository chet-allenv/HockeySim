import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { seasonsAPI } from '../api/seasons'
import { Empty, PageHeader, Panel, State } from '../components/ui'
import { useLeague } from '../hooks/useLeague'

export function Rules() {
  const {league, isPending, error} = useLeague()
  const cache = useQueryClient()
  const defaults = useQuery({queryKey: ['rules-defaults'], queryFn: seasonsAPI.defaults})
  const rules = useQuery({queryKey: ['rules', league?.id], queryFn: () => seasonsAPI.rules(league!.id), enabled: !!league})
  const [draft, setDraft] = useState<string>()
  const [checks, setChecks] = useState<boolean[]>([false, false, false, false])
  const [inputError, setInputError] = useState('')
  const latest = rules.data?.[0]
  const text = draft ?? JSON.stringify(latest?.proposal ?? defaults.data?.proposal ?? {}, null, 2)
  const mutation = useMutation({mutationFn: async (action: 'propose' | 'calibrate' | 'approve') => {
    if (!league) throw new Error('Create a league first.')
    if (action === 'propose') return seasonsAPI.propose(league.id, JSON.parse(text) as Record<string, unknown>)
    if (!latest) throw new Error('Save a rules proposal first.')
    return action === 'calibrate' ? seasonsAPI.calibrate(league.id, latest) : seasonsAPI.approve(league.id, latest)
  }, onSuccess: async () => {setDraft(undefined); setChecks([false, false, false, false]); await cache.invalidateQueries()}})
  const defaultsMutation = useMutation({mutationFn: async () => {
    if (!league || !defaults.data) throw new Error('League defaults are still loading.')
    const proposal = await seasonsAPI.propose(league.id, defaults.data.proposal)
    return seasonsAPI.calibrate(league.id, proposal)
  }, onSuccess: async () => {setDraft(undefined); await cache.invalidateQueries()}})
  const canPropose = league?.current_phase === 'setup' || league?.current_phase === 'offseason'
  return <State loading={isPending || defaults.isPending || (!!league && rules.isPending)} error={error || defaults.error || rules.error}>
    <PageHeader label="COMMISSIONER REVIEW" title="Rules & ratings">Proposals become league policy only after explicit review and approval.</PageHeader>
    {!league ? <Empty title="Create your league first.">Rules are versioned separately for each league.</Empty> : <>
      <Panel title="Proposed simulation rules" label={latest ? `LATEST VERSION ${latest.version} · ${latest.status.toUpperCase()}` : 'NOT YET ADOPTED'}>
        <div className="rules-review"><ul>{defaults.data?.notes.map(note => <li key={note}>{note}</li>)}</ul>{canPropose && (!latest || latest.status === 'approved') && <><p className="muted">A new approved rules version applies to future seasons only. Recorded seasons keep their original schedule and engine.</p><button className="button subtle" disabled={defaultsMutation.isPending || !defaults.data} onClick={() => defaultsMutation.mutate()}>{defaultsMutation.isPending ? 'Saving and calibrating defaults…' : rules.data?.some(rule => rule.status === 'approved') ? 'Propose 40-game season defaults' : 'Use sensible defaults & run calibration'}</button></>}<label>Complete rules proposal, including position-weighted rating formulas<textarea aria-label="Rules proposal JSON" className="rules-json" value={text} disabled={!canPropose || mutation.isPending || defaultsMutation.isPending} onChange={event => {setDraft(event.target.value); setInputError('')}} spellCheck={false}/></label>
          <button className="button primary" disabled={!canPropose || mutation.isPending} onClick={() => {try {JSON.parse(text); setInputError(''); mutation.mutate('propose')} catch {setInputError('Enter valid JSON before saving.')}}}>Save as new proposal</button>
          {inputError && <p role="alert" className="form-error">{inputError}</p>}
        </div>
      </Panel>
      {latest && <Panel title="Calibration & approval" label={`VERSION ${latest.version} · ${latest.fingerprint.slice(0, 12)}`}><div className="rules-review">
        <p>A synthetic run sized to this proposal checks the schedule, event accounting, and scoring environment without creating fictional league records. Injury availability and database integration are handled separately.</p>
        <button className="button subtle" disabled={mutation.isPending || latest.status === 'approved'} onClick={() => mutation.mutate('calibrate')}>{mutation.isPending ? 'Working…' : 'Run synthetic engine calibration'}</button>
        {latest.calibration_report && <pre className="calibration-result">{JSON.stringify(latest.calibration_report, null, 2)}</pre>}
        {latest.status !== 'approved' && <><div className="approval-checks">{['I reviewed the sixteen franchises and conference alignment.', 'I approved the characters, founding rosters, and GM identities.', 'I approved the ratings and the position-weighted formulas above.', 'I reviewed a successful test-season/calibration report and its limits.'].map((label, index) => <label key={label}><input type="checkbox" checked={checks[index]} disabled={mutation.isPending} onChange={event => setChecks(checks.map((value, i) => i === index ? event.target.checked : value))}/>{label}</label>)}</div><button className="button primary" disabled={!canPropose || mutation.isPending || !checks.every(Boolean) || !latest.calibration_report?.valid || draft !== undefined} onClick={() => mutation.mutate('approve')}>Approve saved rules and setup review</button></>}
        {latest.status === 'approved' && <p className="approval-status">This version is approved. It remains immutable for seasons that use it.</p>}
      </div></Panel>}
      <Panel title="Rules history" label="PRESERVED VERSIONS"><div className="rules-review">{rules.data?.map(rule => <details key={rule.id}><summary>Version {rule.version} · {rule.status} · {rule.fingerprint.slice(0, 12)}</summary><pre className="calibration-result">{JSON.stringify(rule.proposal, null, 2)}</pre></details>)}</div></Panel>
    </>}
    {(mutation.error || defaultsMutation.error) && <p role="alert" className="form-error">{mutation.error?.message ?? defaultsMutation.error?.message}</p>}
  </State>
}
