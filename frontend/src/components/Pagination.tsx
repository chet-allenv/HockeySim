export function Pagination({offset, count, onChange}: {offset: number; count: number; onChange: (value: number) => void}) {
  return <nav className="management-actions" aria-label="History pages"><button className="button subtle" disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - 20))}>Previous</button><span className="muted">Page {offset / 20 + 1}</span><button className="button subtle" disabled={count < 20} onClick={() => onChange(offset + 20)}>Next</button></nav>
}
