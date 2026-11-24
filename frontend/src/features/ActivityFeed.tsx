import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { Empty, State, humanize } from '../components/ui'

function timestamp(value: string) {
  // SQLite returns UTC timestamps without an offset. Interpret them explicitly.
  return new Date(/[zZ]$|[+-]\d\d:\d\d$/.test(value) ? value : value + 'Z').toLocaleString()
}

export function ActivityFeed({scope, id, paged = false}: {scope: 'leagues' | 'franchises'; id: number; paged?: boolean}) {
  const [offset, setOffset] = useState(0)
  const limit = paged ? 20 : 5
  const activity = useQuery({queryKey: ['activity', scope, id, offset, limit], queryFn: () => api.activity(scope, id, offset, limit)})
  return <State loading={activity.isPending} error={activity.error}>
    {activity.data?.length ? <ol className="activity-feed">{activity.data.map(event => <li key={event.id}><span className="activity-marker"/><div><span className="eyebrow">{humanize(event.event_type)}{event.season ? ` · Season ${event.season}` : ''}</span><p>{event.summary}</p><time dateTime={event.created_at}>{timestamp(event.created_at)}</time><div className="activity-links">{scope !== 'franchises' && event.franchise_id && <Link to={`/franchises/${event.franchise_id}`}>View franchise</Link>}{event.player_id && <Link to={`/players/${event.player_id}`}>View player</Link>}</div></div></li>)}</ol> : <Empty title={offset ? 'You’ve reached the beginning.' : 'History starts here.'}>Recorded commissioner actions will appear here. Earlier activity is not reconstructed from existing records.</Empty>}
    {paged && <div className="activity-pagination"><button className="button subtle" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - limit))}>Newer</button><span>Page {offset / limit + 1}</span><button className="button subtle" disabled={!activity.data || activity.data.length < limit} onClick={() => setOffset(offset + limit)}>Older</button></div>}
  </State>
}
