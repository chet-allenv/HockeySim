import { useEffect, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { seasonsAPI } from '../api/seasons'
import { Empty } from '../components/ui'
import type { Franchise } from '../types'
import type { ScheduledGame } from '../types/seasons'

const dateAtNoon = (value: string) => new Date(`${value}T12:00:00`)
const monthEnd = (value: string) => {
  const [year, month] = value.split('-').map(Number)
  const day = new Date(year, month, 0, 12).getDate()
  return `${year}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`
}
const monthLabel = (value: string) => dateAtNoon(`${value}-01`).toLocaleDateString(undefined, {month: 'long', year: 'numeric'})
const keyForMonth = (value: string | null) => value?.slice(0, 7) ?? ''
const seasonMonths = (season: number) => Array.from({length: 7}, (_, index) => {
  const month = new Date(1999 + season, 8 + index, 1, 12)
  return `${month.getFullYear()}-${String(month.getMonth() + 1).padStart(2, '0')}`
})

export function SeasonCalendar({leagueId, season, teams, seed, currentDate, canAdvance, seasonExists}: {leagueId: number; season: number; teams: Franchise[]; seed: number; currentDate: string; canAdvance: boolean; seasonExists: boolean}) {
  const cache = useQueryClient()
  const calendar = useQuery({queryKey: ['calendar', leagueId, season], queryFn: () => seasonsAPI.calendar(leagueId, season), enabled: seasonExists})
  const [month, setMonth] = useState(currentDate.slice(0, 7))
  const [selectedDate, setSelectedDate] = useState('')
  const games = calendar.data?.games ?? []
  const displayDate = calendar.data?.current_date ?? currentDate
  const months = useMemo(() => [...new Set([...seasonMonths(season), ...games.map(game => keyForMonth(game.scheduled_date)).filter(Boolean)])].sort(), [games, season])
  const firstPending = games.find(game => !game.played_at && game.scheduled_date)
  useEffect(() => {
    setMonth(firstPending?.scheduled_date ? keyForMonth(firstPending.scheduled_date) : keyForMonth(displayDate))
  }, [firstPending?.scheduled_date, displayDate])
  const visibleMonth = months.includes(month) ? month : months[0] ?? keyForMonth(displayDate)
  const selectedGames = games.filter(game => game.scheduled_date === selectedDate)
  const monthGames = games.filter(game => keyForMonth(game.scheduled_date) === visibleMonth)
  const gamesByDate = useMemo(() => monthGames.reduce<Record<string, ScheduledGame[]>>((groups, game) => {
    if (game.scheduled_date) (groups[game.scheduled_date] ??= []).push(game)
    return groups
  }, {}), [monthGames])
  const cells = useMemo(() => {
    const [year, monthNumber] = visibleMonth.split('-').map(Number)
    const first = new Date(year, monthNumber - 1, 1, 12)
    const daysInMonth = new Date(year, monthNumber, 0, 12).getDate()
    const result: Array<{date: string; day: number} | null> = Array.from({length: first.getDay()}, () => null)
    for (let day = 1; day <= daysInMonth; day++) result.push({date: `${visibleMonth}-${String(day).padStart(2, '0')}`, day})
    while (result.length % 7) result.push(null)
    return result
  }, [visibleMonth])
  const advance = useMutation({mutationFn: (throughDate: string) => seasonsAPI.advanceCalendar(leagueId, season, seed, throughDate, firstPending?.schedule_round), onSuccess: async () => {
    setSelectedDate('')
    await cache.invalidateQueries()
  }})
  const teamName = (id: number) => teams.find(team => team.id === id)?.name ?? `Franchise ${id}`
  const nextDay = firstPending?.scheduled_date ?? ''
  const monthCanAdvance = canAdvance && (!seasonExists || (!!nextDay && nextDay <= monthEnd(visibleMonth)))
  const daysOfWeek = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']

  if (seasonExists && calendar.isPending) return <section className="surface-card season-calendar"><p className="muted">Loading the season calendar…</p></section>
  if (calendar.error) return <section className="surface-card season-calendar"><p role="alert" className="form-error">{calendar.error.message}</p></section>
  if (!games.length && !canAdvance) return <section className="surface-card season-calendar"><Empty title="The season calendar is not ready">Finish offseason setup and approve the next-season rules to begin scheduling.</Empty></section>

  return <section className="surface-card season-calendar">
    <header className="calendar-header">
      <div><span className="eyebrow">IN-GAME DATE · {dateAtNoon(displayDate).toLocaleDateString(undefined, {month: 'long', day: 'numeric', year: 'numeric'})}</span><h2>{monthLabel(visibleMonth)}</h2><p>Season 1 begins September 1, 2000. Play advances the league calendar, games, and injury recovery.</p><span className="status-pill">REGULAR SEASON · {games.length ? `${games.filter(game => game.played_at).length} / ${games.length} GAMES` : 'READY TO BEGIN'}</span></div>
      <div className="calendar-actions">
        <label>Month<select aria-label="Calendar month" value={visibleMonth} onChange={event => {setMonth(event.target.value); setSelectedDate('')}}>{months.map(value => <option key={value} value={value}>{monthLabel(value)}</option>)}</select></label>
        <button className="button subtle" disabled={!canAdvance || !nextDay || advance.isPending} onClick={() => advance.mutate(nextDay)}>Play next game day</button>
        <button className="button primary" disabled={!monthCanAdvance || advance.isPending} onClick={() => advance.mutate(monthEnd(visibleMonth))}>{advance.isPending ? 'Playing…' : `Play through ${monthLabel(visibleMonth)}`}</button>
      </div>
    </header>
    {advance.error && <p role="alert" className="form-error">{advance.error.message}</p>}
    <div className="calendar-grid" role="grid" aria-label={monthLabel(visibleMonth)}>
      {daysOfWeek.map(day => <div className="calendar-weekday" role="columnheader" key={day}>{day}</div>)}
      {cells.map((cell, index) => cell ? <button type="button" role="gridcell" aria-label={`${monthLabel(visibleMonth)} ${cell.day}${gamesByDate[cell.date] ? `, ${gamesByDate[cell.date].length} games` : ''}`} aria-pressed={selectedDate === cell.date} className={`calendar-day${gamesByDate[cell.date] ? ' has-games' : ''}${gamesByDate[cell.date]?.every(game => game.played_at) ? ' completed' : ''}`} key={cell.date} onClick={() => setSelectedDate(cell.date)}>
        <span className="calendar-day-number">{cell.day}</span>
        {gamesByDate[cell.date] && <><span className="calendar-day-count">{gamesByDate[cell.date].length} games</span><span className="calendar-day-preview">{gamesByDate[cell.date].filter(game => game.played_at).length ? 'Scores recorded' : 'Scheduled'}</span></>}
      </button> : <span className="calendar-day calendar-empty" key={`empty-${index}`} aria-hidden="true"/>)}
    </div>
    <div className="calendar-day-detail">
      <div className="section-heading"><div><span className="eyebrow">{selectedDate ? dateAtNoon(selectedDate).toLocaleDateString(undefined, {weekday: 'long', month: 'long', day: 'numeric'}) : 'SELECT A DATE'}</span><h3>{selectedDate ? 'Matchups' : 'Game day details'}</h3></div>{selectedDate && gamesByDate[selectedDate] && !gamesByDate[selectedDate].every(game => game.played_at) && <button className="button primary" disabled={!canAdvance || advance.isPending || selectedDate < nextDay} onClick={() => advance.mutate(selectedDate)}>Play through this date</button>}</div>
      {selectedDate && selectedGames.length ? <div className="calendar-matchups">{selectedGames.map(game => <CalendarMatchup key={game.id} game={game} home={teamName(game.home_franchise_id)} away={teamName(game.away_franchise_id)}/>)}</div> : <p className="muted">Select a marked date to see its matchups and scores.</p>}
    </div>
  </section>
}

function CalendarMatchup({game, home, away}: {game: ScheduledGame; home: string; away: string}) {
  return <article className={`calendar-matchup${game.played_at ? ' final' : ''}`}>
    <span className="calendar-matchup-date">{game.played_at ? 'FINAL' : `GAME ${game.game_number}`}</span>
    <div><strong>{home}</strong><b>{game.home_goals ?? '—'}</b></div>
    <div><strong>{away}</strong><b>{game.away_goals ?? '—'}</b></div>
    {game.decision && <span className="calendar-decision">{game.decision === 'regulation' ? '' : game.decision.toUpperCase()}</span>}
  </article>
}
