/**
 * Left-panel filter controls.
 * All state is lifted to App.jsx so filters can drive the graph.
 */
export default function FilterPanel({ filters, onChange, nodeCount, edgeCount }) {
  const set = (key, value) => onChange({ ...filters, [key]: value })

  const toggleArray = (key, value) => {
    const arr = filters[key] || []
    const next = arr.includes(value) ? arr.filter((v) => v !== value) : [...arr, value]
    set(key, next)
  }

  return (
    <div className="panel-left">
      {/* Search moved to header in App.jsx; this panel is filters only */}
      <div>
        <div className="section-title">Graph Stats</div>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
          <div className="card" style={{ textAlign: 'center', padding: '10px 8px' }}>
            <div style={{ fontSize: 20, fontWeight: 700, color: 'var(--accent)' }}>{nodeCount}</div>
            <div style={{ fontSize: 10, color: 'var(--text-muted)', marginTop: 2 }}>Nodes</div>
          </div>
          <div className="card" style={{ textAlign: 'center', padding: '10px 8px' }}>
            <div style={{ fontSize: 20, fontWeight: 700, color: 'var(--accent)' }}>{edgeCount}</div>
            <div style={{ fontSize: 10, color: 'var(--text-muted)', marginTop: 2 }}>Edges</div>
          </div>
        </div>
      </div>

      {/* Entity types */}
      <div>
        <div className="section-title">Entity Types</div>
        <div className="checkbox-list">
          {[
            ['lobbyist',       'Lobbyists',       'var(--node-lobbyist)'],
            ['representative', 'Representatives', 'var(--node-rep)'],
            ['organization',   'Organizations',   'var(--node-org)'],
            ['pac',            'PACs',            'var(--node-pac)'],
            ['shell_corp',     'Shell Corps',     'var(--node-shell)'],
            ['bill',           'Bills',           'var(--node-bill)'],
          ].map(([type, label, color]) => (
            <label key={type} className="checkbox-item">
              <input
                type="checkbox"
                checked={!filters.entityTypes?.length || filters.entityTypes.includes(type)}
                onChange={() => toggleArray('entityTypes', type)}
              />
              <span className="legend-dot" style={{ background: color }} />
              {label}
            </label>
          ))}
        </div>
      </div>

      {/* Party filter */}
      <div>
        <div className="section-title">Party</div>
        <div className="checkbox-list">
          {[['R', 'Republican', '#ef4444'], ['D', 'Democrat', '#3b82f6'], ['I', 'Independent', '#a3e635']].map(
            ([party, label, color]) => (
              <label key={party} className="checkbox-item">
                <input
                  type="checkbox"
                  checked={!filters.parties?.length || filters.parties.includes(party)}
                  onChange={() => toggleArray('parties', party)}
                />
                <span
                  className="legend-dot"
                  style={{ background: color, borderRadius: 2 }}
                />
                {label}
              </label>
            )
          )}
        </div>
      </div>

      {/* Industry filter */}
      <div>
        <div className="section-title">Industry</div>
        <div className="checkbox-list">
          {['Pharmaceutical', 'Energy', 'Defense', 'Technology', 'Finance'].map((ind) => (
            <label key={ind} className="checkbox-item">
              <input
                type="checkbox"
                checked={!filters.industries?.length || filters.industries.includes(ind)}
                onChange={() => toggleArray('industries', ind)}
              />
              {ind}
            </label>
          ))}
        </div>
      </div>

      {/* Min donation amount */}
      <div>
        <div className="section-title">Min Donation Amount</div>
        <div className="filter-group">
          <input
            type="range"
            min={0}
            max={250000}
            step={5000}
            value={filters.minAmount || 0}
            onChange={(e) => set('minAmount', Number(e.target.value))}
            style={{ width: '100%', accentColor: 'var(--accent)' }}
          />
          <div style={{ fontSize: 12, color: 'var(--text-secondary)', textAlign: 'right' }}>
            ${(filters.minAmount || 0).toLocaleString()}+
          </div>
        </div>
      </div>

      {/* Date range */}
      <div>
        <div className="section-title">Date Range</div>
        <div className="filter-group">
          <label className="filter-label">From</label>
          <input
            type="date"
            className="filter-input"
            value={filters.dateFrom || ''}
            onChange={(e) => set('dateFrom', e.target.value)}
          />
          <label className="filter-label" style={{ marginTop: 6 }}>To</label>
          <input
            type="date"
            className="filter-input"
            value={filters.dateTo || ''}
            onChange={(e) => set('dateTo', e.target.value)}
          />
        </div>
      </div>

      {/* Reset */}
      <button
        onClick={() => onChange({})}
        style={{
          marginTop: 4,
          padding: '8px 0',
          background: 'var(--bg-elevated)',
          border: '1px solid var(--border-light)',
          borderRadius: 'var(--radius-sm)',
          color: 'var(--text-secondary)',
          fontSize: 12,
          cursor: 'pointer',
          width: '100%',
          fontFamily: 'var(--font-sans)',
        }}
      >
        Reset All Filters
      </button>
    </div>
  )
}
