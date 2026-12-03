import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { Activity, ArrowUpRight, BarChart3, BriefcaseBusiness, CalendarDays, ClipboardList, House, Newspaper, Radio, Settings, Shield, UserRound, UsersRound } from 'lucide-react'
import { useLeague } from '../hooks/useLeague'

const primaryNavigation = [
  ['/', 'Newsroom', Newspaper], ['/season', 'Season', CalendarDays], ['/franchises', 'Teams', Shield],
] as const

const navigationGroups = [
  {label: 'Front office', icon: BriefcaseBusiness, items: [
    ['/offseason', 'Offseason', Activity], ['/trades', 'Trades', UsersRound],
    ['/players', 'Players', UserRound], ['/general-managers', 'General managers', BriefcaseBusiness],
  ]},
  {label: 'League tools', icon: ClipboardList, items: [
    ['/rules', 'Rules & ratings', Settings],
    ['/ai', 'Scouting & stories', Radio], ['/history', 'League history', BarChart3], ['/settings', 'Settings', ClipboardList],
  ]},
] as const

function RouteLink({to, label, Icon}: {to: string; label: string; Icon: typeof House}) {
  return <NavLink to={to} end={to === '/'} aria-label={label} className={({isActive}) => isActive ? 'nav-link selected' : 'nav-link'}>
    <Icon size={17} strokeWidth={1.8} aria-hidden="true"/><span>{label}</span>
  </NavLink>
}

export function AppLayout() {
  const {league, leagues, choose} = useLeague()
  const location = useLocation()
  return <div className="app-shell">
    <aside className="sidebar">
      <NavLink to="/" className="brand"><span className="brand-mark"><span>CHL</span><small>PRO</small></span><span className="brand-name">CROSSOVER<br/><strong>HOCKEY LEAGUE</strong></span></NavLink>
      <nav aria-label="Main navigation" className="primary-nav">
        {primaryNavigation.map(([to, label, Icon]) => <RouteLink key={to} to={to} label={label} Icon={Icon}/>)}
      </nav>
      <div className="nav-divider"/>
      <div className="nav-groups">{navigationGroups.map(group => {
        const GroupIcon = group.icon
        const isCurrentGroup = group.items.some(([to]) => location.pathname === to || location.pathname.startsWith(`${to}/`))
        return <details className="nav-group" key={group.label} open={isCurrentGroup}>
          <summary><GroupIcon size={15}/><span>{group.label}</span><span className="nav-caret">⌄</span></summary>
          <div className="nav-group-items">{group.items.map(([to, label, Icon]) => <RouteLink key={to} to={to} label={label} Icon={Icon}/>)}</div>
        </details>
      })}</div>
      <div className="sidebar-footer"><span className="local-dot"/> Local league<br/><small>Saved on this computer</small></div>
    </aside>
    <div className="workspace">
      <header className="topbar">
        <div className="topbar-league"><strong>{league?.name ?? 'Set up your league'}</strong></div>
        <div className="topbar-right">
          {leagues.length > 1 && <select aria-label="Selected league" value={league?.id ?? ''} onChange={e => choose(Number(e.target.value))}>{leagues.map(l => <option key={l.id} value={l.id}>{l.name}</option>)}</select>}
          <span className="topbar-season"><span className="season-light"/>{league ? `SEASON ${String(league.current_season).padStart(2, '0')}` : 'NEW LEAGUE'}</span>
        </div>
      </header>
      <main id="main"><Outlet/></main>
      <footer className="workspace-footer"><span>Crossover Hockey League 2.0 · Local commissioner mode</span><a href="http://127.0.0.1:8000/docs" target="_blank" rel="noreferrer">API reference <ArrowUpRight size={13}/></a></footer>
    </div>
  </div>
}
