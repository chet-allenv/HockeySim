import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { Empty, State, humanize } from '../components/ui'

function inGameDate(value: string | null) {
  if (!value) return ''
  return new Date(`${value}T12:00:00`).toLocaleDateString(undefined, {month: 'long', day: 'numeric', year: 'numeric'})
}

export function ActivityFeed({scope, id, paged = false}: {scope: 'leagues' | 'franchises'; id: number; paged?: boolean}) {
  const [offset, setOffset] = useState(0)
  const limit = paged ? 20 : 5
  const activity = useQuery({queryKey: ['activity', scope, id, offset, limit], queryFn: () => api.activity(scope, id, offset, limit)})
  return <State loading={activity.isPending} error={activity.error}>
    {activity.data?.length ? <ol className="activity-feed">{activity.data.map(event => <li key={event.id}><span className="activity-marker"/><div><span className="eyebrow">{humanize(event.event_type)}{event.season ? ` · Season ${event.season}` : ''}</span><p>{event.summary}</p>{event.event_date && <time dateTime={event.event_date}>{inGameDate(event.event_date)}</time>}<div className="activity-links">{scope !== 'franchises' && event.franchise_id && <Link to={`/franchises/${event.franchise_id}`}>View franchise</Link>}{event.player_id && <Link to={`/players/${event.player_id}`}>View player</Link>}</div></div></li>)}</ol> : <Empty title={offset ? 'You’ve reached the beginning.' : 'History starts here.'}>Recorded commissioner actions will appear here. Earlier activity is not reconstructed from existing records.</Empty>}
    {paged && <div className="activity-pagination"><button className="button subtle" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - limit))}>Newer</button><span>Page {offset / limit + 1}</span><button className="button subtle" disabled={!activity.data || activity.data.length < limit} onClick={() => setOffset(offset + limit)}>Older</button></div>}
  </State>
}
