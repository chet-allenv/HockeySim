import { useState, type ReactNode } from 'react'
import { UserRound, AlertCircle, Plus, ArrowUpRight } from 'lucide-react'
import { Link } from 'react-router-dom'
import { assetUrl } from '../api/client'

export function Portrait({src, name, className = ''}: {src?: string | null; name: string; className?: string}) {
  const [failed, setFailed] = useState<string | null>(null)
  return <span className={`portrait ${className}`}>
    {src && failed !== src ? <img src={assetUrl(src)} alt={name} onError={() => setFailed(src)} loading="lazy"/> : <UserRound aria-label={`${name} portrait placeholder`} strokeWidth={1.25}/>}
  </span>
}
export function State({loading, error, children}: {loading?: boolean; error?: Error | null; children: ReactNode}) {
  if (loading) return <div role="status" className="state">Loading league records…</div>
  if (error) return <div role="alert" className="error"><AlertCircle size={20}/><div><strong>Unable to load records</strong><p>{error.message}</p><button className="button subtle" onClick={() => window.location.reload()}>Try again</button></div></div>
  return <>{children}</>
}
export function Empty({title, children, action}: {title: string; children: ReactNode; action?: ReactNode}) {
  return <div className="empty"><span className="eyebrow">THE NEXT CHAPTER</span><h2>{title}</h2><p>{children}</p>{action}</div>
}
export function PageHeader({label, title, children, action}: {label: string; title: string; children?: ReactNode; action?: ReactNode}) {
  return <header className="page-header"><div><span className="eyebrow">{label}</span><h1>{title}</h1>{children && <p>{children}</p>}</div>{action}</header>
}
export function CreateButton({onClick, children, disabled = false}: {onClick: () => void; children: ReactNode; disabled?: boolean}) {
  return <button className="button primary" onClick={onClick} disabled={disabled}><Plus size={16}/>{children}</button>
}
export function Panel({title, label, children, to}: {title: string; label?: string; children: ReactNode; to?: string}) {
  return <section className="panel"><div className="panel-heading"><div>{label && <span className="eyebrow">{label}</span>}<h2>{title}</h2></div>{to && <Link className="text-link" to={to}>View all <ArrowUpRight size={15}/></Link>}</div>{children}</section>
}
export const humanize = (value: string) => value.replaceAll('_', ' ').replace(/\b\w/g, s => s.toUpperCase())
