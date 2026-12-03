export function Pagination({offset, count, onChange, pageSize = 20, label = 'List pages'}: {offset: number; count: number; onChange: (value: number) => void; pageSize?: number; label?: string}) {
  return <nav className="management-actions" aria-label={label}><button className="button subtle" disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - pageSize))}>Previous</button><span className="muted">Page {Math.floor(offset / pageSize) + 1}</span><button className="button subtle" disabled={count < pageSize} onClick={() => onChange(offset + pageSize)}>Next</button></nav>
}
