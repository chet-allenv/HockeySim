import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { jobsAPI } from '../api/jobs'
import { managementAPI } from '../api/management'
import { Panel, humanize } from '../components/ui'

export function OffseasonWorkflow({leagueId, season, phase}: {leagueId: number; season: number; phase: string}) {
  const cache = useQueryClient()
  const [mode, setMode] = useState<'reviewed' | 'ai'>('reviewed')
  const [aiStrategy, setAIStrategy] = useState(false)
  const jobs = useQuery({queryKey: ['jobs', leagueId], queryFn: () => jobsAPI.list(leagueId), refetchInterval: query => query.state.data?.some(job => ['queued', 'running'].includes(job.status)) ? 1500 : 5000})
  const ai = useQuery({queryKey: ['ai-status', leagueId], queryFn: () => managementAPI.aiStatus(leagueId)})
  const job = jobs.data?.find(item => item.kind === 'offseason' && item.season === season) ?? jobs.data?.find(item => item.kind === 'offseason')
  const current = job?.season === season ? job : undefined
  const active = jobs.data?.some(item => ['queued', 'running'].includes(item.status))
  const task = useMutation({mutationFn: (action: () => Promise<unknown>) => action(), onSuccess: async () => {await cache.invalidateQueries()}})
  useEffect(() => {
    if (job?.status === 'complete') void cache.invalidateQueries()
  }, [job?.status, cache])
  const start = () => {
    // A lost HTTP response or repeated click retains the same submission key.
    const storageKey = `hockeysim-offseason-${leagueId}-${season}`
    let key = localStorage.getItem(storageKey)
    if (!key) {key = crypto.randomUUID(); localStorage.setItem(storageKey, key)}
    task.mutate(() => jobsAPI.offseason(leagueId, season, mode, key!, aiStrategy))
  }
  return <Panel title={`Offseason · season ${season}`} label="AUTONOMOUS LEAGUE MANAGEMENT"><div className="management-body">
    <p>Run development, retirement decisions, the annual draft, GM trades, established-player signings and legal lineups, then advance one season. Progress is saved in SQLite. You can leave this page and return.</p>
    <div className="management-actions"><label>Prospect source<select value={current?.configuration?.generation_mode ?? mode} disabled={active || task.isPending || !!current} onChange={event => setMode(event.target.value as 'reviewed' | 'ai')}><option value="reviewed">Commissioner-approved prospects · no AI calls</option><option value="ai">Generate eligible draft classes with AI</option></select></label>
      <button className="button primary" disabled={task.isPending || active || !!current || !['offseason', 'playoffs'].includes(phase) || ((mode === 'ai' || aiStrategy) && !ai.data?.configured)} onClick={start}>Run coordinated offseason</button>
      <Link className="text-link" to="/rules">Review next-season rules</Link>
    </div>
    <label className="inline-check"><input type="checkbox" checked={current?.configuration?.ai_strategy ?? aiStrategy} disabled={active || task.isPending || !!current || !ai.data?.configured} onChange={event => setAIStrategy(event.target.checked)}/>Use bounded AI strategy decisions for franchise GMs. Requests may use provider allowance; deterministic fallback is recorded explicitly.</label>
    <p className="muted">Reviewed mode uses existing approved prospects. Missing eligible characters or an impossible legal lineup stops the job with an actionable error. AI mode makes explicit provider requests and retains successful franchise results for retry.</p>
    {job && <section aria-label="Offseason progress"><p role="status"><strong>Season {job.season}: {humanize(job.status)}</strong> · {humanize(job.stage)} · {job.completed_stages} of {job.total_stages} stages</p><progress aria-label="Offseason completion" max={100} value={job.progress}/><ol>{job.stages.map((stage, index) => <li key={stage}>{humanize(stage)} — {index < job.completed_stages ? 'complete' : index === job.completed_stages ? humanize(job.status) : 'waiting'}</li>)}</ol>
      {job.error && <p role="alert" className="form-error">{job.error}</p>}
      {job.cancel_requested && job.status === 'running' && <p role="status">Cancellation requested. The current stage will finish before stopping.</p>}
      <div className="management-actions">{job.can_resume && <button className="button primary" disabled={task.isPending} onClick={() => task.mutate(() => jobsAPI.resume(leagueId, job.id))}>Resume saved offseason</button>}{job.can_resume && job.status === 'blocked' && job.stage === 'draft' && job.configuration?.generation_mode === 'reviewed' && ai.data?.configured && <button className="button subtle" disabled={task.isPending} onClick={() => task.mutate(() => jobsAPI.restartWithAI(leagueId, job.id))}>Restart draft with AI prospects</button>}{job.can_cancel && <button className="button subtle" disabled={task.isPending || job.cancel_requested} onClick={() => task.mutate(() => jobsAPI.cancel(leagueId, job.id))}>Cancel at next safe boundary</button>}</div>
      {job.status === 'complete' && <p>Season {String(job.result.advanced_to_season)} is ready. The offseason checkpoint is verified.</p>}
    </section>}
    {(task.error || jobs.error) && <p role="alert" className="form-error">{(task.error || jobs.error)?.message}</p>}
  </div></Panel>
}
