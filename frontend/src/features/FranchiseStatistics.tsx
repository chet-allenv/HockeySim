import { useQuery } from '@tanstack/react-query'
import { seasonsAPI } from '../api/seasons'
import { Empty, Panel, State } from '../components/ui'

export function FranchiseStatistics({leagueId, franchiseId}: {leagueId: number; franchiseId: number}) {
  const seasons = useQuery({queryKey: ['seasons', leagueId], queryFn: () => seasonsAPI.seasons(leagueId)})
  const season = seasons.data?.[0]
  const ranking = useQuery({queryKey: ['standings', leagueId, season?.season], queryFn: () => seasonsAPI.standings(leagueId, season!.season), enabled: !!season})
  const row = ranking.data?.find(item => item.franchise_id === franchiseId)
  return <Panel title="Franchise statistics" label={season ? `LATEST RECORDED SEASON ${season.season}` : 'AWAITING THE FIRST SEASON'}><State loading={seasons.isPending || (!!season && ranking.isPending)} error={seasons.error || ranking.error}>{row ? <div className="metrics">{[['Games played', row.games, `${row.wins} W · ${row.losses} L · ${row.overtime_losses} OTL`], ['Standings points', row.points, `${row.goals_for} GF · ${row.goals_against} GA`], ['Goal difference', row.goal_difference, 'From recorded game events'], ['Championships', seasons.data?.filter(item => item.champion_franchise_id === franchiseId).length ?? 0, 'Across preserved seasons']].map(([label, value, detail]) => <div className="metric" key={String(label)}><span>{label}</span><strong>{value}</strong><small>{detail}</small></div>)}</div> : <Empty title="The record book is unwritten.">Statistics appear after the franchise enters a recorded season. No game results are created automatically.</Empty>}</State></Panel>
}
