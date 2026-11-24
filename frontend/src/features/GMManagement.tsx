import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { Empty, Panel, State, humanize } from '../components/ui'
import type { Franchise } from '../types'

export function GMManagement({team, canEdit, canLeaveVacancy = true}: {team: Franchise; canEdit: boolean; canLeaveVacancy?: boolean}) {
  const cache = useQueryClient()
  const history = useQuery({queryKey: ['gm-history', team.id], queryFn: () => api.gmHistory(team.id)})
  const gms = useQuery({queryKey: ['gms'], queryFn: api.gms})
  const rosterHistory = useQuery({queryKey: ['roster-history', 'franchises', String(team.id)], queryFn: () => api.rosterHistory('franchises', String(team.id))})
  const [selected, setSelected] = useState('')
  const [dismissalReview, setDismissalReview] = useState(false)
  const current = history.data?.find(t => !t.ended_at)
  const incumbent = gms.data?.find(gm => gm.id === current?.gm_id)
  const formerPlayers = new Set(rosterHistory.data?.map(m => m.player_id))
  const candidates = gms.data?.filter(gm => gm.job_status === 'unassigned' && (gm.character_universe.toLowerCase() === team.character_universe.toLowerCase() || (gm.former_player_id != null && formerPlayers.has(gm.former_player_id)))) ?? []
  const mutation = useMutation({
    mutationFn: (gmId: number | null) => api.appointGM(team.id, {gm_id: gmId, expected_tenure_id: current?.id ?? null}),
    onSuccess: async () => {setSelected(''); setDismissalReview(false); await cache.invalidateQueries()},
  })
  return <Panel title="General manager appointments" label="FRONT OFFICE HISTORY"><State loading={history.isPending || gms.isPending || rosterHistory.isPending} error={history.error || gms.error || rosterHistory.error}>
    <div className="gm-office"><span className="eyebrow">CURRENT GENERAL MANAGER</span><h3>{incumbent?.character_name ?? 'Awaiting appointment'}</h3><p>{incumbent ? `${incumbent.archetype} · ${incumbent.executive_experience} executive seasons` : 'An operational franchise needs one active GM.'}</p>
      {canEdit && <>
        <form className="gm-appointment-form" onSubmit={event => {event.preventDefault(); mutation.mutate(Number(selected))}}>
          <label>Eligible unassigned GM<select aria-label="Eligible unassigned GM" required value={selected} disabled={mutation.isPending} onChange={event => {setSelected(event.target.value); mutation.reset(); setDismissalReview(false)}}><option value="">Choose a general manager</option>{candidates.map(gm => <option key={gm.id} value={gm.id}>{gm.character_name} · {gm.character_universe}</option>)}</select></label>
          <button className="button primary" type="submit" disabled={!selected || mutation.isPending}>{mutation.isPending ? 'Saving…' : current ? 'Replace GM' : 'Appoint GM'}</button>
        </form>
        {!!current && !!selected && <p className="muted">Replacing {incumbent?.character_name ?? 'the current GM'} closes their tenure and returns them to the unassigned directory.</p>}
        {!candidates.length && <p className="muted">Register an eligible unassigned GM in the <Link className="text-link" to="/general-managers">GM directory</Link> to make an appointment.</p>}
        {current && canLeaveVacancy && <div className="gm-dismissal">{dismissalReview ? <><p>Dismiss {incumbent?.character_name ?? 'this GM'}? Their tenure stays in the record. The franchise will need a new appointment.</p><div className="roster-actions"><button className="button subtle" disabled={mutation.isPending} onClick={() => setDismissalReview(false)}>Keep GM</button><button className="button danger" disabled={mutation.isPending} onClick={() => mutation.mutate(null)}>Confirm dismissal</button></div></> : <button className="button subtle" disabled={mutation.isPending} onClick={() => setDismissalReview(true)}>Review dismissal</button>}</div>}
      </>}
      {mutation.error && <div role="alert" className="form-error">{mutation.error.message}<div><button type="button" className="button subtle" onClick={async () => {await cache.invalidateQueries(); mutation.reset(); setSelected(''); setDismissalReview(false)}}>Refresh appointments</button></div></div>}
    </div>
    {history.data?.length ? <div className="table-wrap"><table><thead><tr><th>General manager</th><th>First recorded</th><th>Last recorded</th><th>Outcome</th></tr></thead><tbody>{history.data.map(tenure => <tr key={tenure.id}><td>{gms.data?.find(gm => gm.id === tenure.gm_id)?.character_name ?? `GM ${tenure.gm_id}`}</td><td>Season {tenure.started_season}<small className="tenure-note">{tenure.started_at.slice(0, 10)}{tenure.record_source === 'migration_snapshot' && ' · Existing appointment snapshot'}</small></td><td>{tenure.ended_season ? `Season ${tenure.ended_season}` : 'Current'}{tenure.ended_at && <small className="tenure-note">{tenure.ended_at.slice(0, 10)}</small>}</td><td>{tenure.end_reason ? humanize(tenure.end_reason) : 'Active'}</td></tr>)}</tbody></table></div> : <Empty title="No appointments recorded.">Appoint a general manager during setup to begin this franchise’s executive history.</Empty>}
  </State></Panel>
}
