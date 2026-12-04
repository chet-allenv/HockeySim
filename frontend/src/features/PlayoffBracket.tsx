import type { CSSProperties } from 'react'
import type { ReactNode } from 'react'
import type { Franchise } from '../types'
import type { PlayoffSeries } from '../types/seasons'

export function PlayoffBracket({series, teams, action}: {series: PlayoffSeries[]; teams: Franchise[]; action?: ReactNode}) {
  if (!series.length) return <section className="surface-card playoff-bracket-empty"><span className="eyebrow">POSTSEASON</span><h2>Playoff bracket</h2><p>The bracket appears when the playoff field is set.</p>{action}</section>
  const conferenceNames = [...new Set(teams.filter(team => team.active).map(team => team.conference || 'Conference'))].sort()
  const team = (id: number) => teams.find(item => item.id === id)
  const roundOne = series.filter(item => item.round_number === 1)
  const roundTwo = series.filter(item => item.round_number === 2)
  const championship = series.find(item => item.round_number === 3)
  const finalsFor = (conference: string) => roundTwo.find(item => team(item.home_franchise_id)?.conference === conference || team(item.away_franchise_id)?.conference === conference)
  return <section className="surface-card playoff-bracket">
    <header className="playoff-bracket-header"><div><span className="eyebrow">FIRST TO FOUR WINS</span><h2>Road to the championship</h2><p>Four teams from each conference. Win three best-of-seven rounds to lift the cup.</p></div><span className="bracket-live-indicator">{championship?.winner_franchise_id ? 'CHAMPION CROWNED' : 'PLAYOFFS'}</span></header>
    <div className="bracket-layout">
      {conferenceNames.map((conference, index) => {
        const conferenceSeries = roundOne.filter(item => team(item.home_franchise_id)?.conference === conference || team(item.away_franchise_id)?.conference === conference).sort((a, b) => a.series_number - b.series_number)
        const final = finalsFor(conference)
        return <div className={`conference-bracket conference-${index === 0 ? 'left' : 'right'}`} key={conference}>
          <div className="conference-bracket-title"><span>{conference}</span><small>CONFERENCE SEMIFINALS</small></div>
          <div className="bracket-first-round">{conferenceSeries.map(item => <SeriesCard key={item.id} item={item} team={team}/>)}</div>
          <div className="bracket-connector" aria-hidden="true"><span/><span/></div>
          <div className="bracket-conference-final"><span className="round-label">CONFERENCE FINAL</span>{final ? <SeriesCard item={final} team={team}/> : <div className="bracket-placeholder">Semifinal winners meet here</div>}</div>
        </div>
      })}
      <div className="championship-bracket"><span className="round-label">CHAMPIONSHIP FINAL</span>{championship ? <SeriesCard item={championship} team={team} featured/> : <div className="bracket-placeholder">Conference champions meet for the title</div>}</div>
    </div>
    {championship?.winner_franchise_id && <div className="champion-reveal"><span className="champion-stars" aria-hidden="true">✦</span><div><span className="eyebrow">SEASON CHAMPION</span><strong>{team(championship.winner_franchise_id)?.name ?? 'Champion'}</strong></div><span className="champion-stars" aria-hidden="true">✦</span></div>}
  </section>
}

function SeriesCard({item, team, featured = false}: {item: PlayoffSeries; team: (id: number) => Franchise | undefined; featured?: boolean}) {
  const home = team(item.home_franchise_id)
  const away = team(item.away_franchise_id)
  const complete = !!item.winner_franchise_id
  return <article className={`bracket-series${featured ? ' featured' : ''}${complete ? ' series-complete' : ''}`}>
    <div className={`bracket-team${item.winner_franchise_id === item.home_franchise_id ? ' series-winner' : ''}`}>
      <span className="bracket-team-mark" style={{'--team-primary': home?.primary_color ?? '#34495e', '--team-secondary': home?.secondary_color ?? '#fff'} as CSSProperties}>{home?.logo_path ? <img src={home.logo_path} alt=""/> : home?.abbreviation?.slice(0, 3) ?? 'TBD'}</span>
      <strong>{home?.name ?? 'TBD'}</strong><b>{item.home_wins}</b>
    </div>
    <div className={`bracket-team${item.winner_franchise_id === item.away_franchise_id ? ' series-winner' : ''}`}>
      <span className="bracket-team-mark" style={{'--team-primary': away?.primary_color ?? '#34495e', '--team-secondary': away?.secondary_color ?? '#fff'} as CSSProperties}>{away?.logo_path ? <img src={away.logo_path} alt=""/> : away?.abbreviation?.slice(0, 3) ?? 'TBD'}</span>
      <strong>{away?.name ?? 'TBD'}</strong><b>{item.away_wins}</b>
    </div>
    <span className="bracket-series-status">{complete ? 'SERIES FINAL' : item.home_wins || item.away_wins ? 'IN PROGRESS' : 'UP NEXT'}</span>
    {!!item.games?.length && <div className="bracket-game-scores" aria-label="Game results">{item.games.map(game => <span key={game.id}>{game.scheduled_date ? `${game.scheduled_date} · ` : ''}G{game.game_number}: {team(game.home_franchise_id)?.abbreviation ?? 'HOME'} {game.home_goals}–{game.away_goals} {team(game.away_franchise_id)?.abbreviation ?? 'AWAY'}</span>)}</div>}
  </article>
}
