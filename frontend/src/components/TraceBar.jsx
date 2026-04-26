function fmtMoney(n) {
  if (!n) return null
  if (n >= 1_000_000) return `$${(n / 1_000_000).toFixed(1)}M`
  if (n >= 1_000)     return `$${(n / 1_000).toFixed(0)}K`
  return `$${n}`
}

export default function TraceBar({ sourceNode, trails, loading, onCancel, onClear }) {
  // State 1: source selected, waiting for second node
  if (!trails && !loading) {
    return (
      <div className="trace-bar">
        <span className="trace-bar__label">
          Tracing from <span className="trace-bar__source">{sourceNode?.label || sourceNode?.name || '...'}</span>
          {' '}— click any other node to trace the money path
        </span>
        <button className="trace-bar__cancel" onClick={onCancel}>Cancel</button>
      </div>
    )
  }

  // State 1.5: loading
  if (loading) {
    return (
      <div className="trace-bar">
        <span className="trace-bar__label">Tracing path…</span>
        <button className="trace-bar__cancel" onClick={onCancel}>Cancel</button>
      </div>
    )
  }

  // State 2: no path found
  if (!trails || !trails.length) {
    return (
      <div className="trace-bar">
        <span className="trace-bar__label">No direct money trail found between these nodes.</span>
        <button className="trace-bar__clear" onClick={onClear}>Clear</button>
      </div>
    )
  }

  // State 3: path found — show best trail
  const trail = trails[0]
  const hops = trail.segments || []

  return (
    <div className="trace-bar">
      <div className="trace-result">
        {trail.labels?.map((label, i) => (
          <span key={i} className="trace-result__hop">
            <span className="trace-result__node">{label}</span>
            {i < (trail.labels.length - 1) && (
              <>
                {hops[i]?.amount && (
                  <span className="trace-result__amount">{fmtMoney(hops[i].amount)}</span>
                )}
                <span className="trace-result__arrow">→</span>
              </>
            )}
          </span>
        ))}
        <span className="trace-result__summary">
          {trail.hops} hop{trail.hops !== 1 ? 's' : ''}
          {trail.total_amount ? ` · ${fmtMoney(trail.total_amount)} weakest link` : ''}
          {trail.traceable_hops < trail.hops ? ` · ${trail.traceable_hops}/${trail.hops} traceable` : ''}
        </span>
      </div>
      <button className="trace-bar__clear" onClick={onClear}>Clear</button>
    </div>
  )
}
