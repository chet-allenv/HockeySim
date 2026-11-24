import { useQuery } from '@tanstack/react-query'
import { request } from '../api/client'
import { Empty, Panel, State, humanize } from '../components/ui'
import type { PlayerStatistics } from '../types/seasons'

interface CareerHistory { player_id: number; seasons: (PlayerStatistics & {league_id: number; season: number; competition: string})[]; career: {regular: Omit<PlayerStatistics, 'player_id'>; playoffs: Omit<PlayerStatistics, 'player_id'>}; executive_roles: {gm_id: number; name: string; executive_experience: number; current_franchise_id: number | null; job_status: string}[] }

export function PlayerCareer({playerId}: {playerId: number}) {
  const history = useQuery({queryKey: ['player-history', playerId], queryFn: () => request<CareerHistory>(`/players/${playerId}/history`)})
  return <Panel title="Playing career" label="STABLE IDENTITY · EVERY RECORDED SEASON"><State loading={history.isPending} error={history.error}>{history.data?.seasons.length ? <><div className="career-totals">{(['regular', 'playoffs'] as const).map(competition => <div key={competition}><span className="eyebrow">{humanize(competition)}</span><strong>{history.data!.career[competition].points} points</strong><small>{history.data!.career[competition].goals} goals · {history.data!.career[competition].assists} assists · {history.data!.career[competition].games} GP</small></div>)}</div><div className="table-wrap"><table><thead><tr>{['League ID', 'Season', 'Competition', 'GP', 'G', 'A', 'PTS', 'Saves', 'GA', 'Goalie W'].map(h => <th key={h}>{h}</th>)}</tr></thead><tbody>{history.data.seasons.map(row => <tr key={`${row.league_id}-${row.season}-${row.competition}`}><td>{row.league_id}</td><td>{row.season}</td><td>{humanize(row.competition)}</td>{[row.games, row.goals, row.assists, row.points, row.saves, row.goals_allowed, row.wins].map((value, index) => <td key={index}>{value}</td>)}</tr>)}</tbody></table></div></> : <Empty title="No game appearances recorded.">Season and career totals will be derived from actual recorded events.</Empty>}
    {!!history.data?.executive_roles.length && <div className="management-body"><h3>Executive career</h3>{history.data.executive_roles.map(role => <p className="review-rationale" key={role.gm_id}>{role.name} · {role.executive_experience} executive seasons · {humanize(role.job_status)}</p>)}</div>}
  </State></Panel>
}
