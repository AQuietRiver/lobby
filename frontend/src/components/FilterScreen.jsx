import { useMemo, useState } from 'react'
import SpotlightBar from './SpotlightBar.jsx'

const CATEGORIES = [
  {
    id: 'dem',
    label: 'Democrats',
    sub: 'House and Senate Democrats',
    color: '#3b82f6',
    icon: 'D',
    filter: n => n.type === 'representative' && (n.party === 'D' || n.data?.party === 'D'),
  },
  {
    id: 'rep',
    label: 'Republicans',
    sub: 'House and Senate Republicans',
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
    label: 'PACs and Money',
    sub: 'Committees and transfers',
    color: '#fb923c',
    icon: '$',
    filter: n => n.type === 'pac',
  },
  {
    id: 'bills',
    label: 'Bills and Votes',
    sub: 'Legislation and voting records',
    color: '#4ade80',
    icon: 'B',
    filter: n => n.type === 'bill',
  },
  {
    id: 'orgs',
    label: 'Organizations',
    sub: 'Companies and industry groups',
    color: '#facc15',
    icon: 'O',
    filter: n => n.type === 'organization',
  },
  {
    id: 'shell',
    label: 'Shell Corps',
    sub: 'LLCs and ownership chains',
    color: '#94a3b8',
    icon: 'S',
    filter: n => n.type === 'shell_corp',
  },
  {
    id: 'foreign',
    label: 'Foreign Principals',
    sub: 'FARA-registered foreign agents',
    color: '#f43f5e',
    icon: '⚑',
    filter: n => n.type === 'foreign_principal',
  },
  {
    id: 'contracts',
    label: 'Federal Contracts',
    sub: 'Shown from org search/detail',
    color: '#38bdf8',
    icon: '$',
    deferred: true,
    filter: n => n.type === 'contract',
  },
  {
    id: 'all',
    label: 'Full Network',
    sub: 'Everything in the loaded graph',
    color: '#6ea8fe',
    icon: '*',
    filter: () => true,
  },
]

const INDUSTRIES = [
  { id: 'foreign-policy', label: 'Foreign Policy', terms: ['foreign', 'international', 'diplomacy', 'trade', 'security', 'ukraine', 'israel', 'china'] },
  { id: 'military', label: 'Military and Defense', terms: ['defense', 'military', 'armed services', 'aerospace', 'weapons', 'veterans', 'homeland security'] },
  { id: 'energy', label: 'Energy', terms: ['energy', 'oil', 'gas', 'nuclear', 'renewable', 'electric', 'climate', 'natural resources'] },
  { id: 'finance', label: 'Finance', terms: ['finance', 'banking', 'securities', 'insurance', 'tax', 'investment', 'crypto'] },
  { id: 'health', label: 'Health Care', terms: ['health', 'pharma', 'drug', 'medical', 'hospital', 'medicare', 'medicaid'] },
  { id: 'technology', label: 'Technology', terms: ['technology', 'telecommunications', 'internet', 'privacy', 'cyber', 'broadband'] },
  { id: 'transportation', label: 'Transportation', terms: ['transportation', 'infrastructure', 'aviation', 'rail', 'shipping', 'highway'] },
  { id: 'agriculture', label: 'Agriculture', terms: ['agriculture', 'food', 'farm', 'rural', 'livestock', 'crop'] },
]

export { CATEGORIES, INDUSTRIES, matchesIndustry }

function nodeText(node) {
  return [
    node.label,
    node.name,
    node.industry,
    node.industry_code,
    node.policy_area,
    node.title,
    node.employer,
    node.firm,
    ...(node.opensecrets_issue_labels || node.data?.opensecrets_issue_labels || []),
    ...(node.committee_memberships || node.data?.committee_memberships || []),
  ].filter(Boolean).join(' ').toLowerCase()
}

function matchesIndustry(node, industry) {
  if (!industry) return true
  const text = nodeText(node)
  return industry.terms.some((term) => text.includes(term))
}

export default function FilterScreen({ nodes, edges, loading, onExplore, onJumpToNode, onSpotlightBills, graphUpdatedAt }) {
  const [selected, setSelected] = useState(new Set())
  const [selectedIndustries, setSelectedIndustries] = useState(new Set())

  const counts = useMemo(() => {
    const c = {}
    CATEGORIES.forEach(cat => {
      c[cat.id] = nodes.filter(cat.filter).length
    })
    return c
  }, [nodes])

  const selectedCats = CATEGORIES.filter(c => selected.has(c.id))
  const selectedIndustryItems = INDUSTRIES.filter(ind => selectedIndustries.has(ind.id))
  const scopedCount = useMemo(() => {
    if (!selectedIndustryItems.length) return nodes.length
    return nodes.filter((node) => selectedIndustryItems.some((industry) => matchesIndustry(node, industry))).length
  }, [nodes, selectedIndustryItems])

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

  const toggleIndustry = (id) => {
    setSelectedIndustries(prev => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  return (
    <div className="filter-screen">
      <main className="filter-main">
        <div className="filter-hero">
          <div className="filter-hero-eyebrow">Political Influence Tracker</div>
          <h1 className="filter-hero-title">LobbyTrace</h1>
          <p className="filter-hero-sub">
            Follow money, lobbying, PAC transfers, named donors, and bill influence through one scoped graph.
            Start broad, then narrow by issue area so the important paths are easier to read.
          </p>
        </div>

        <div className="filter-main-instructions">
          <div className="filter-instruction-step">
            <span className="filter-instruction-num">1</span>
            <div>
              <strong>Choose entities</strong>
              <p>Pick representatives, PACs, lobbyists, organizations, bills, or the full graph.</p>
            </div>
          </div>
          <div className="filter-instruction-step">
            <span className="filter-instruction-num">2</span>
            <div>
              <strong>Scope the issue</strong>
              <p>Use industry filters to focus on defense, energy, finance, health, technology, and more.</p>
            </div>
          </div>
          <div className="filter-instruction-step">
            <span className="filter-instruction-num">3</span>
            <div>
              <strong>Trace influence</strong>
              <p>Select a node or flow to inspect donors, amounts, bill links, and source data.</p>
            </div>
          </div>
        </div>

        <SpotlightBar
          nodes={nodes}
          edges={edges || []}
          loading={loading}
          onJumpToNode={onJumpToNode}
          onSpotlightBills={onSpotlightBills}
        />

        <section className="filter-center-panel">
          <div className="filter-center-section">
            <div className="filter-center-section-head">
              <span>Entity Filters</span>
              <small>{selectedCats.length ? `${selectedCats.length} selected` : 'Choose at least one'}</small>
            </div>
            <div className="filter-center-grid">
              {CATEGORIES.filter(cat => !cat.deferred).map(cat => {
                const isSelected = selected.has(cat.id)
                const count = counts[cat.id] ?? 0
                return (
                  <button
                    key={cat.id}
                    className={`filter-sidebar-item filter-center-item${isSelected ? ' selected' : ''}`}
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
                        {loading ? '...' : count.toLocaleString()}
                      </span>
                      {isSelected && <span className="filter-sidebar-check">✓</span>}
                    </div>
                  </button>
                )
              })}
            </div>
          </div>

          <div className="filter-center-section">
            <div className="filter-center-section-head">
              <span>Industry / Issue Area</span>
              <small>{selectedIndustryItems.length ? `${selectedIndustryItems.length} selected` : 'Optional'}</small>
            </div>
            <div className="filter-industry-grid filter-industry-grid-center">
              {INDUSTRIES.map((industry) => {
                const isSelected = selectedIndustries.has(industry.id)
                return (
                  <button
                    key={industry.id}
                    className={`filter-industry-chip${isSelected ? ' selected' : ''}`}
                    onClick={() => toggleIndustry(industry.id)}
                  >
                    {industry.label}
                  </button>
                )
              })}
            </div>
          </div>

          <div className={`filter-center-cta${selected.size > 0 ? ' visible' : ''}`}>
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
              {selectedIndustryItems.map(industry => (
                <span key={industry.id} className="explore-tag explore-tag-muted">
                  {industry.label}
                </span>
              ))}
            </div>
            <button
              className="explore-btn"
              onClick={() => onExplore({ categories: selectedCats, industries: selectedIndustryItems })}
              disabled={selected.size === 0}
            >
              Explore Flow →
            </button>
          </div>
        </section>

        <div className="filter-main-stats">
          <div>
            <strong>{loading ? '...' : nodes.length.toLocaleString()}</strong>
            <span>loaded entities</span>
          </div>
          <div>
            <strong>{loading ? '...' : scopedCount.toLocaleString()}</strong>
            <span>matching selected industries</span>
          </div>
          {graphUpdatedAt && (
            <div className="filter-freshness">
              Data as of {graphUpdatedAt.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })}
            </div>
          )}
        </div>

        {selected.size === 0 && (
          <div className="filter-main-hint">
            Select filters above to begin
          </div>
        )}
      </main>
    </div>
  )
}
