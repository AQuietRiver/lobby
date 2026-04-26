const TYPE_DOT_COLORS = {
  lobbyist: '#ef4444',
  representative: '#3b82f6',
  organization: '#eab308',
  pac: '#f97316',
  shell_corp: '#6b7280',
  bill: '#22c55e',
  report: '#8b5cf6',
  disclosure: '#14b8a6',
  foreign_principal: '#f43f5e',
  contract: '#38bdf8',
}

/**
 * Search bar rendered inside the header.
 * Results drop down and clicking jumps focus to that node.
 */
export default function SearchPanel({ query, setQuery, results, searching, onSelect }) {
  const showDropdown = query.length >= 2

  return (
    <div className="search-wrap" style={{ width: 320, position: 'relative' }}>
      <span className="search-icon">?</span>
      <input
        className="search-input"
        type="text"
        placeholder="Search representatives, bills, lobbyists, orgs..."
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        autoComplete="off"
      />
      {searching && (
        <span
          style={{
            position: 'absolute',
            right: 10,
            top: '50%',
            transform: 'translateY(-50%)',
            fontSize: 11,
            color: 'var(--text-muted)',
          }}
        >
          ...
        </span>
      )}

      {showDropdown && results.length > 0 && (
        <div
          style={{
            position: 'absolute',
            top: '100%',
            left: 0,
            right: 0,
            background: 'var(--bg-elevated)',
            border: '1px solid var(--border-light)',
            borderRadius: 'var(--radius)',
            marginTop: 4,
            zIndex: 200,
            maxHeight: 320,
            overflowY: 'auto',
            boxShadow: 'var(--shadow)',
          }}
        >
          {results.map((result) => (
            <div
              key={result.id}
              className="search-result-item"
              style={{ border: 'none', borderBottom: '1px solid var(--border)' }}
              onClick={() => {
                onSelect(result)
                setQuery('')
              }}
            >
              <span
                className="legend-dot"
                style={{
                  background: TYPE_DOT_COLORS[result.type] || '#6b7280',
                  width: 8,
                  height: 8,
                  flexShrink: 0,
                  borderRadius: '50%',
                  display: 'inline-block',
                }}
              />
              <div style={{ minWidth: 0 }}>
                <div className="search-result-name">{result.name}</div>
                <div className="search-result-desc">{result.description}</div>
              </div>
            </div>
          ))}
        </div>
      )}

      {showDropdown && !searching && results.length === 0 && (
        <div
          style={{
            position: 'absolute',
            top: '100%',
            left: 0,
            right: 0,
            marginTop: 4,
            background: 'var(--bg-elevated)',
            border: '1px solid var(--border-light)',
            borderRadius: 'var(--radius)',
            padding: '10px 12px',
            fontSize: 12,
            color: 'var(--text-muted)',
            zIndex: 200,
          }}
        >
          No results for "{query}"
        </div>
      )}
    </div>
  )
}
