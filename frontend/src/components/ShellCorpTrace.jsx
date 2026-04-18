import axios from 'axios'
import { useEffect, useState } from 'react'

const USE_MOCK = import.meta.env.VITE_USE_MOCK !== 'false'

// Derived from mock_data.py ownership chain: o2 → o5 → o6 → o7
const MOCK_CHAINS = [
  {
    path: ['o2', 'o5', 'o6', 'o7'],
    labels: ['EnergyGiant LLC', 'Global Energy Partners', 'Meridian Capital LLC', 'Summit Resources LLC'],
    hops: 3,
    suspicion_score: 0.94,
  },
  {
    path: ['o2', 'o5', 'o6'],
    labels: ['EnergyGiant LLC', 'Global Energy Partners', 'Meridian Capital LLC'],
    hops: 2,
    suspicion_score: 0.77,
  },
  {
    path: ['o4', 'o6', 'o7'],
    labels: ['TechHoldings LLC', 'Meridian Capital LLC', 'Summit Resources LLC'],
    hops: 2,
    suspicion_score: 0.68,
  },
]

/**
 * Shell corp ownership chain visualization panel.
 * Lists detected chains sorted by suspicion score.
 * Clicking a chain calls onHighlight with the path node IDs
 * so the network graph can highlight them.
 */
export default function ShellCorpTrace({ onHighlight }) {
  const [chains, setChains]   = useState(MOCK_CHAINS)
  const [loading, setLoading] = useState(!USE_MOCK)
  const [active, setActive]   = useState(null)

  useEffect(() => {
    if (USE_MOCK) return
    setLoading(true)
    axios.get('/api/graph/shell-corps')
      .then((r) => setChains(r.data))
      .catch(() => setChains(MOCK_CHAINS))
      .finally(() => setLoading(false))
  }, [])

  const handleClick = (chain, idx) => {
    if (active === idx) {
      setActive(null)
      onHighlight?.([])
    } else {
      setActive(idx)
      onHighlight?.(chain.path)
    }
  }

  return (
    <div style={{ padding: 16 }}>
      <div style={{ marginBottom: 12 }}>
        <div className="section-title">Shell Corp Chains</div>
        <p style={{ fontSize: 12, color: 'var(--text-muted)', lineHeight: 1.5 }}>
          Ownership chains flagged by LLC density and hop count.
          Click to highlight in the graph.
        </p>
      </div>

      {loading && (
        <div style={{ color: 'var(--text-muted)', fontSize: 13 }}>Tracing chains…</div>
      )}

      <div className="chain-list">
        {chains.map((chain, idx) => {
          const isActive = active === idx
          const sc = chain.suspicion_score
          const color = sc >= 0.85 ? 'var(--danger)' : sc >= 0.65 ? 'var(--warning)' : 'var(--success)'

          return (
            <div
              key={idx}
              className="chain-item"
              style={{
                cursor: 'pointer',
                border: isActive ? `1px solid ${color}` : undefined,
                transition: 'border-color 0.15s',
              }}
              onClick={() => handleClick(chain, idx)}
            >
              <div className="chain-path">
                {chain.labels.map((label, i) => (
                  <span key={i} style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                    {i > 0 && <span className="chain-arrow">→</span>}
                    <span className="chain-node">{label}</span>
                  </span>
                ))}
              </div>
              <div className="chain-meta">
                <span>{chain.hops} hop{chain.hops !== 1 ? 's' : ''}</span>
                <span style={{ color }}>
                  {Math.round(sc * 100)}% suspicious
                </span>
                <span style={{ marginLeft: 'auto', fontSize: 10, color: 'var(--text-muted)' }}>
                  {isActive ? 'Click to clear ↑' : 'Click to highlight →'}
                </span>
              </div>
            </div>
          )
        })}
      </div>

      {/* Explanation */}
      <div style={{ marginTop: 16, padding: 12, background: 'var(--bg-elevated)',
        border: '1px solid var(--border)', borderRadius: 'var(--radius)', fontSize: 12,
        color: 'var(--text-muted)', lineHeight: 1.6 }}>
        <strong style={{ color: 'var(--text-secondary)' }}>Scoring:</strong> Suspicion score is
        weighted 50% by hop count (more hops = higher) and 50% by LLC density
        (more LLCs in chain = higher). Paths with 3+ hops and all-LLC intermediaries
        score ≥ 0.85.
      </div>
    </div>
  )
}
