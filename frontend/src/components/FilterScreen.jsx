import { useMemo, useState } from 'react'

const CATEGORIES = [
  {
    id: 'dem',
    label: 'Democrats',
    sub: 'House & Senate (D)',
    color: '#3b82f6',
    icon: 'D',
    filter: n => n.type === 'representative' && (n.party === 'D' || n.data?.party === 'D'),
  },
  {
    id: 'rep',
    label: 'Republicans',
    sub: 'House & Senate (R)',
    color: '#ef4444',
    icon: 'R',
    filter: n => n.type === 'representative' && (n.party === 'R' || n.data?.party === 'R'),
  },
  {
    id: 'lobbyist',
    label: 'Lobbyists',
    sub: 'Registered lobbying firms',
    color: '#f87171',
    icon: 'L',
    filter: n => n.type === 'lobbyist',
  },
  {
    id: 'pac',
    label: 'PACs & Money',
    sub: 'Political action committees',
    color: '#fb923c',
    icon: '$',
    filter: n => n.type === 'pac',
  },
  {
    id: 'bills',
    label: 'Bills & Votes',
    sub: 'Legislation + voting records',
    color: '#4ade80',
    icon: 'B',
    filter: n => n.type === 'bill',
  },
  {
    id: 'orgs',
    label: 'Organizations',
    sub: 'Industry groups & corps',
    color: '#facc15',
    icon: 'O',
    filter: n => n.type === 'organization',
  },
  {
    id: 'shell',
    label: 'Shell Corps',
    sub: 'LLC ownership chains',
    color: '#94a3b8',
    icon: 'S',
    filter: n => n.type === 'shell_corp',
  },
  {
    id: 'all',
    label: 'Full Network',
    sub: 'Everything — all 3,400+ nodes',
    color: '#6ea8fe',
    icon: '∞',
    filter: () => true,
  },
]

export { CATEGORIES }

export default function FilterScreen({ nodes, loading, onExplore }) {
  const [selected, setSelected] = useState(new Set())

  const counts = useMemo(() => {
    const c = {}
    CATEGORIES.forEach(cat => {
      c[cat.id] = nodes.filter(cat.filter).length
    })
    return c
  }, [nodes])

  const toggle = (id) => {
    if (id === 'all') {
      setSelected(prev => prev.has('all') ? new Set() : new Set(['all']))
      return
    }
    setSelected(prev => {
      const next = new Set(prev)
      next.delete('all')
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const selectedCats = CATEGORIES.filter(c => selected.has(c.id))

  return (
    <div className="filter-screen">
      {/* ── Left sidebar panel ── */}
      <aside className="filter-sidebar">
        <div className="filter-sidebar-header">
          <div className="filter-sidebar-logo">LobbyTrace</div>
          <div className="filter-sidebar-tagline">Political Influence Tracker</div>
        </div>

        <div className="filter-sidebar-section-label">Filter Categories</div>

        <div className="filter-sidebar-list">
          {CATEGORIES.map(cat => {
            const isSelected = selected.has(cat.id)
            const count = counts[cat.id] ?? 0
            return (
              <button
                key={cat.id}
                className={`filter-sidebar-item${isSelected ? ' selected' : ''}`}
                style={{ '--cat-color': cat.color }}
                onClick={() => toggle(cat.id)}
                disabled={loading && count === 0}
              >
                <span className="filter-sidebar-icon">{cat.icon}</span>
                <div className="filter-sidebar-item-body">
                  <span className="filter-sidebar-item-label">{cat.label}</span>
                  <span className="filter-sidebar-item-sub">{cat.sub}</span>
                </div>
                <div className="filter-sidebar-item-right">
                  <span className="filter-sidebar-item-count">
                    {loading ? '…' : count.toLocaleString()}
                  </span>
                  {isSelected && <span className="filter-sidebar-check">✓</span>}
                </div>
              </button>
            )
          })}
        </div>

        <div className={`filter-sidebar-cta${selected.size > 0 ? ' visible' : ''}`}>
          {selectedCats.length > 0 && (
            <div className="filter-sidebar-tags">
              {selectedCats.map(c => (
                <span
                  key={c.id}
                  className="explore-tag"
                  style={{ color: c.color, borderColor: `${c.color}44`, background: `${c.color}18` }}
                >
                  {c.label}
                </span>
              ))}
            </div>
          )}
          <button
            className="explore-btn"
            onClick={() => onExplore(selectedCats)}
            disabled={selected.size === 0}
          >
            Explore Sphere →
          </button>
        </div>
      </aside>

      {/* ── Main content area ── */}
      <main className="filter-main">
        <div className="filter-hero">
          <div className="filter-hero-eyebrow">Political Influence Tracker</div>
          <h1 className="filter-hero-title">LobbyTrace</h1>
          <p className="filter-hero-sub">
            Map the hidden connections between politicians, lobbyists, PACs, and legislation.
            Select categories from the panel to build your sphere of influence.
          </p>
        </div>

        <div className="filter-main-instructions">
          <div className="filter-instruction-step">
            <span className="filter-instruction-num">1</span>
            <div>
              <strong>Choose categories</strong>
              <p>Select one or more filter categories from the left panel.</p>
            </div>
          </div>
          <div className="filter-instruction-step">
            <span className="filter-instruction-num">2</span>
            <div>
              <strong>Explore the sphere</strong>
              <p>Rotate, zoom, and click nodes to reveal connections.</p>
            </div>
          </div>
          <div className="filter-instruction-step">
            <span className="filter-instruction-num">3</span>
            <div>
              <strong>Dive into webs</strong>
              <p>Click any node to open its full network of influence.</p>
            </div>
          </div>
        </div>

        {selected.size === 0 && (
          <div className="filter-main-hint">
            ← Select filters from the panel to begin
          </div>
        )}
      </main>
    </div>
  )
}
