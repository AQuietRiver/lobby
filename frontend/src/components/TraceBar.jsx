function fmtMoney(n) {
  if (!n) return null
  if (n >= 1_000_000) return `$${(n / 1_000_000).toFixed(1)}M`
  if (n >= 1_000)     return `$${(n / 1_000).toFixed(0)}K`
  return `$${n}`
}

const EDGE_VERBS = {
  DONATED_TO:      (amt) => amt ? `donated ${fmtMoney(amt)} to` : 'donated to',
  CONTRIBUTES_TO:  (amt) => amt ? `contributed ${fmtMoney(amt)} to` : 'contributed to',
  PAID_TO_LOBBY:   (amt) => amt ? `paid ${fmtMoney(amt)} to lobby` : 'paid to lobby',
  LOBBIED_FOR:     ()    => 'lobbied for',
  VOTED_FOR:       ()    => 'voted FOR',
  VOTED_AGAINST:   ()    => 'voted AGAINST',
  VOTED_ABSTAINED: ()    => 'abstained on',
  VOTED_YEA:       ()    => 'voted YEA on',
  VOTED_NAY:       ()    => 'voted NAY on',
  INFLUENCES_BILL: ()    => 'influences',
  BACKS_BILL:      ()    => 'backs',
  OWNS:            ()    => 'owns',
  AFFILIATED_WITH: ()    => 'is affiliated with',
  FILED_BY:        ()    => 'was filed by',
  EMPLOYS:         ()    => 'employs',
  REPRESENTS:      ()    => 'represents',
}

function buildNarrative(segments, labels) {
  if (!segments?.length || !labels?.length) return null
  const parts = []
  for (let i = 0; i < segments.length; i++) {
    const seg = segments[i]
    const from = labels[i] || seg.source
    const to   = labels[i + 1] || seg.target
    const verbFn = EDGE_VERBS[seg.type] || (() => `connected to`)
    const verb = verbFn(seg.amount)
    if (i === 0) {
      parts.push(`${from} ${verb} ${to}`)
    } else {
      parts.push(`${verb} ${to}`)
    }
  }
  return parts.join(', who ')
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
          {trail.total_amount ? ` · ${fmtMoney(trail.total_amount)} total` : ''}
          {trail.traceable_hops < trail.hops ? ` · ${trail.traceable_hops}/${trail.hops} traceable` : ''}
        </span>
      </div>
      {buildNarrative(hops, trail.labels) && (
        <div className="trace-narrative">
          {buildNarrative(hops, trail.labels)}.
        </div>
      )}
      <button className="trace-bar__clear" onClick={onClear}>Clear</button>
    </div>
  )
}
