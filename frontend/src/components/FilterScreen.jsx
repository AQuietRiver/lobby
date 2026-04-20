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
      // "all" is exclusive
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
      <div className="filter-screen-inner">
        <div className="filter-hero">
          <div className="filter-hero-eyebrow">Political Influence Tracker</div>
          <h1 className="filter-hero-title">LobbyTrace</h1>
          <p className="filter-hero-sub">
            Select one or more categories to build your sphere of influence.
          </p>
        </div>

        <div className="category-grid">
          {CATEGORIES.map(cat => {
            const isSelected = selected.has(cat.id)
            const count = counts[cat.id] ?? 0
            return (
              <button
                key={cat.id}
                className={`category-card${isSelected ? ' selected' : ''}`}
                style={{ '--cat-color': cat.color }}
                onClick={() => toggle(cat.id)}
                disabled={loading && count === 0}
              >
                <span className="category-icon">{cat.icon}</span>
                <div className="category-body">
                  <span className="category-label">{cat.label}</span>
                  <span className="category-sub">{cat.sub}</span>
                </div>
                <span className="category-count">
                  {loading ? '…' : count.toLocaleString()}
                </span>
                {isSelected && <span className="category-check">✓</span>}
              </button>
            )
          })}
        </div>

        <div className={`explore-cta${selected.size > 0 ? ' visible' : ''}`}>
          <div className="explore-tags">
            {selectedCats.map(c => (
              <span key={c.id} className="explore-tag" style={{ color: c.color, borderColor: `${c.color}44`, background: `${c.color}18` }}>
                {c.label}
              </span>
            ))}
          </div>
          <button
            className="explore-btn"
            onClick={() => onExplore(selectedCats)}
            disabled={selected.size === 0}
          >
            Explore Sphere →
          </button>
        </div>
      </div>
    </div>
  )
}
