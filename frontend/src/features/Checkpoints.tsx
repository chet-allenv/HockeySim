import { useMutation, useQuery } from '@tanstack/react-query'
import { managementAPI } from '../api/management'
import { Empty, Panel, State, humanize } from '../components/ui'

export function Checkpoints({leagueId}: {leagueId: number}) {
  const checkpoints = useQuery({queryKey: ['checkpoints', leagueId], queryFn: () => managementAPI.checkpoints(leagueId)})
  const restore = useMutation({mutationFn: (id: number) => managementAPI.restoreCopy(leagueId, id)})
  return <Panel title="Historical checkpoints" label="VERIFIED SQLITE BACKUPS & MATCHING EXCEL EXPORTS"><State loading={checkpoints.isPending} error={checkpoints.error}>{checkpoints.data?.length ? <div className="table-wrap"><table><thead><tr><th>Season</th><th>Boundary</th><th>Engine</th><th>Validation</th><th>Restore</th></tr></thead><tbody>{checkpoints.data.map(item => <tr key={item.id}><td>{item.season}</td><td>{humanize(item.phase)}</td><td>{item.engine_version}</td><td>{item.validation_status}</td><td><button className="button subtle" disabled={item.validation_status !== 'verified' || restore.isPending} onClick={() => restore.mutate(item.id)}>Create validated restore copy</button></td></tr>)}</tbody></table></div> : <Empty title="No checkpoints recorded.">Automatic verified copies are created at founding and the ends of the regular season, playoffs, and offseason.</Empty>}</State>{restore.data && <div role="status" className="management-body"><strong>{restore.data.validation.valid ? 'Restore copy verified' : 'Review restore validation'}</strong><p>Saved as {restore.data.folder}/{restore.data.restored_filename} in your configured data directory.</p><p className="review-rationale">{restore.data.activation}</p></div>}{restore.error && <p role="alert" className="form-error">{restore.error.message}</p>}</Panel>
}
