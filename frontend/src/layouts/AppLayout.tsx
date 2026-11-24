import { NavLink, Outlet } from 'react-router-dom'
import { LayoutDashboard, Shield, UsersRound, BriefcaseBusiness, History, Settings, ArrowUpRight } from 'lucide-react'
import { useLeague } from '../hooks/useLeague'

const navigation = [
  ['/', 'Overview', LayoutDashboard], ['/franchises', 'Franchises', Shield], ['/players', 'Players', UsersRound],
  ['/general-managers', 'General managers', BriefcaseBusiness], ['/rules', 'Rules & ratings', Settings], ['/season', 'Season centre', LayoutDashboard], ['/offseason', 'Offseason & draft', UsersRound], ['/trades', 'Trades & GM decisions', BriefcaseBusiness], ['/ai', 'Scouting & stories', History], ['/history', 'League history', History], ['/settings', 'Settings', Settings],
] as const

export function AppLayout() {
  const {league, leagues, choose} = useLeague()
  return <div className="app-shell">
    <aside className="sidebar">
      <NavLink to="/" className="brand"><span className="brand-mark">CH<span>L</span></span><span>CROSSOVER<br/><strong>HOCKEY LEAGUE</strong></span></NavLink>
      <div className="workspace-label">COMMISSIONER WORKSPACE</div>
      <nav aria-label="Main navigation">{navigation.map(([to, label, Icon]) => <NavLink key={to} to={to} end={to === '/'} className={({isActive}) => isActive ? 'nav-link selected' : 'nav-link'}><Icon size={18} strokeWidth={1.6}/>{label}</NavLink>)}</nav>
      <div className="sidebar-footer"><span className="local-dot"/> Local workspace<p>Your league. Your universe.</p><span className="version">COMMISSIONER / 0.1.0</span></div>
    </aside>
    <div className="workspace">
      <div className="topbar"><span className="breadcrumb">League office <span>/</span> Commissioner</span><div className="topbar-right">{leagues.length > 1 && <select aria-label="Selected league" value={league?.id ?? ''} onChange={e => choose(Number(e.target.value))}>{leagues.map(l => <option key={l.id} value={l.id}>{l.name}</option>)}</select>}<span className="badge">{league ? `SEASON ${String(league.current_season).padStart(2, '0')}` : 'NEW LEAGUE'}</span><span className="avatar">CO</span></div></div>
      <main id="main"><Outlet/></main>
      <footer className="workspace-footer"><span>Crossover Hockey League 2.0</span><a href="http://127.0.0.1:8000/docs" target="_blank" rel="noreferrer">API reference <ArrowUpRight size={13}/></a></footer>
    </div>
  </div>
}
