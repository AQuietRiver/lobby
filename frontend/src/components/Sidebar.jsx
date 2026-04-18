import { useMemo } from 'react'
import { NODE_COLORS } from './NetworkGraph.jsx'

const TYPE_LABELS = {
  lobbyist:       'Lobbyist',
  representative: 'Representative',
  organization:   'Organization',
  pac:            'PAC',
  shell_corp:     'Shell Corp',
  bill:           'Bill',
}

/**
 * Right-hand detail panel. Shows entity metadata, key stats, and connected edges.
 * When nothing is selected, shows a placeholder with the legend.
 */
export default function Sidebar({ selectedNode, nodes, edges, onNavigateTo }) {
  const connections = useMemo(() => {
    if (!selectedNode) return []
    return edges
      .filter((e) => e.source === selectedNode.id || e.target === selectedNode.id)
      .map((e) => {
        const otherId = e.source === selectedNode.id ? e.target : e.source
        const other   = nodes.find((n) => n.id === otherId)
        return { edge: e, other, direction: e.source === selectedNode.id ? 'out' : 'in' }
      })
      .filter((c) => c.other)
  }, [selectedNode, nodes, edges])

  const stats = useMemo(() => computeStats(selectedNode, connections), [selectedNode, connections])

  if (!selectedNode) return <EmptyState />

  const color = NODE_COLORS[selectedNode.type] || '#6b7280'
  const typeLabel = TYPE_LABELS[selectedNode.type] || selectedNode.type

  return (
    <div className="panel-right">
      {/* Entity header */}
      <div className="entity-header">
        <div>
          <span
            className="entity-type-badge"
            style={{ background: color + '22', color }}
          >
            {typeLabel}
          </span>
        </div>
        <div>
          <div className="entity-name">{selectedNode.name || selectedNode.label}</div>
          <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 4 }}>
            {renderSubtitle(selectedNode)}
          </div>
        </div>
      </div>

      {/* Stats grid */}
      {stats.length > 0 && (
        <>
          <div className="section-title">Key Stats</div>
          <div className="stat-grid" style={{ marginBottom: 16 }}>
            {stats.map((s) => (
              <div key={s.label} className="stat-cell">
                <div className="stat-value">{s.value}</div>
                <div className="stat-label">{s.label}</div>
              </div>
            ))}
          </div>
        </>
      )}

      {/* Entity-specific metadata */}
      <EntityDetails node={selectedNode} />

      {/* Connections */}
      {connections.length > 0 && (
        <>
          <div className="section-title mt-16" style={{ marginTop: 16 }}>
            Connections ({connections.length})
          </div>
          <div className="connection-list">
            {connections.map(({ edge, other, direction }) => (
              <div
                key={edge.id}
                className="connection-item"
                onClick={() => onNavigateTo?.(other)}
              >
                <div>
                  <div style={{ fontSize: 13 }}>{other.name || other.label}</div>
                  <div
                    className="connection-edge-type"
                    style={{ color: directionColor(edge.type, direction) }}
                  >
                    {direction === 'out' ? '→' : '←'} {edge.type}
                    {edge.amount ? ` · $${Number(edge.amount).toLocaleString()}` : ''}
                  </div>
                </div>
                <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                  {TYPE_LABELS[other.type] || other.type}
                </span>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  )
}

function EntityDetails({ node }) {
  const rows = []

  if (node.type === 'lobbyist') {
    if (node.firm)            rows.push(['Firm', node.firm])
    if (node.registration_id) rows.push(['Registration', node.registration_id])
    if (node.active != null)  rows.push(['Status', node.active ? 'Active' : 'Inactive'])
  }
  if (node.type === 'representative') {
    if (node.party)   rows.push(['Party', node.party === 'R' ? 'Republican' : node.party === 'D' ? 'Democrat' : node.party])
    if (node.state)   rows.push(['State', node.state])
    if (node.chamber) rows.push(['Chamber', node.chamber])
    if (node.district) rows.push(['District', node.district])
  }
  if (node.type === 'organization' || node.type === 'shell_corp') {
    if (node.industry) rows.push(['Industry', node.industry])
    if (node.is_llc != null) rows.push(['LLC', node.is_llc ? 'Yes ⚠' : 'No'])
    if (node.disclosure_score != null)
      rows.push(['Disclosure Score', disclosureLabel(node.disclosure_score)])
  }
  if (node.type === 'pac') {
    if (node.fec_id)       rows.push(['FEC ID', node.fec_id])
    if (node.total_raised) rows.push(['Total Raised', `$${Number(node.total_raised).toLocaleString()}`])
    if (node.total_spent)  rows.push(['Total Spent',  `$${Number(node.total_spent).toLocaleString()}`])
  }
  if (node.type === 'bill') {
    if (node.title)       rows.push(['Title', node.title])
    if (node.status)      rows.push(['Status', node.status])
    if (node.policy_area) rows.push(['Policy Area', node.policy_area])
  }

  if (!rows.length) return null

  return (
    <>
      <div className="section-title mt-16" style={{ marginTop: 16 }}>Details</div>
      <div className="card" style={{ padding: '8px 12px' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse' }}>
          <tbody>
            {rows.map(([label, value]) => (
              <tr key={label} style={{ borderBottom: '1px solid var(--border)' }}>
                <td style={{ padding: '6px 0', fontSize: 11, color: 'var(--text-muted)', width: '40%' }}>
                  {label}
                </td>
                <td style={{ padding: '6px 0', fontSize: 13, color: 'var(--text-primary)' }}>
                  {value}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}

function EmptyState() {
  return (
    <div className="panel-right">
      <div className="section-title">Legend</div>
      <div className="legend-list">
        {Object.entries(NODE_COLORS).map(([type, color]) => (
          <div key={type} className="legend-item">
            <div className="legend-dot" style={{ background: color }} />
            {TYPE_LABELS[type] || type}
          </div>
        ))}
      </div>

      <div className="section-title mt-16" style={{ marginTop: 20 }}>Edge Types</div>
      <div className="legend-list">
        {[
          ['DONATED_TO', '#3b82f6'],
          ['LOBBIED_FOR', '#ef4444'],
          ['VOTED_ON', '#22c55e'],
          ['OWNS', '#6b7280'],
          ['AFFILIATED_WITH', '#9ca3af'],
          ['FILED_BY', '#f97316'],
        ].map(([type, color]) => (
          <div key={type} className="legend-item">
            <div style={{ width: 20, height: 2, background: color, borderRadius: 1 }} />
            <span style={{ fontFamily: 'var(--font-mono)', fontSize: 11 }}>{type}</span>
          </div>
        ))}
      </div>

      <div style={{ marginTop: 24, fontSize: 12, color: 'var(--text-muted)', lineHeight: 1.6 }}>
        Click any node to see its connections and details.<br />
        Drag nodes to rearrange. Scroll to zoom.
      </div>
    </div>
  )
}

// ── Helpers ───────────────────────────────────────────────────────────────────

function renderSubtitle(node) {
  if (node.type === 'lobbyist')       return node.firm || ''
  if (node.type === 'representative') return `${node.party || '?'}-${node.state || '?'}, ${node.chamber || ''}`
  if (node.type === 'organization' || node.type === 'shell_corp')
    return `${node.industry || ''}${node.is_llc ? ' · LLC' : ''}`
  if (node.type === 'pac')  return `FEC ID: ${node.fec_id || 'N/A'}`
  if (node.type === 'bill') return node.status || ''
  return ''
}

function computeStats(node, connections) {
  if (!node) return []
  const stats = []
  stats.push({ label: 'Connections', value: connections.length })

  const donations = connections.filter((c) => c.edge.type === 'DONATED_TO')
  if (donations.length) {
    const total = donations.reduce((s, c) => s + (c.edge.amount || 0), 0)
    stats.push({ label: 'Donation Flow', value: `$${abbreviate(total)}` })
  }
  const lobbying = connections.filter((c) => c.edge.type === 'LOBBIED_FOR')
  if (lobbying.length) {
    const total = lobbying.reduce((s, c) => s + (c.edge.amount || 0), 0)
    stats.push({ label: 'Lobbying Spend', value: `$${abbreviate(total)}` })
  }
  const votes = connections.filter((c) => c.edge.type === 'VOTED_ON')
  if (votes.length) {
    const forVotes = votes.filter((c) => c.edge.position === 'for').length
    stats.push({ label: 'Votes (For)', value: `${forVotes}/${votes.length}` })
  }

  return stats
}

function abbreviate(n) {
  if (n >= 1_000_000) return (n / 1_000_000).toFixed(1) + 'M'
  if (n >= 1_000)     return (n / 1_000).toFixed(0) + 'K'
  return n.toLocaleString()
}

function disclosureLabel(score) {
  if (score < 0.2) return `${(score * 100).toFixed(0)}% ⚠ Very Low`
  if (score < 0.5) return `${(score * 100).toFixed(0)}% Low`
  return `${(score * 100).toFixed(0)}%`
}

function directionColor(edgeType, direction) {
  const colors = { DONATED_TO: '#3b82f6', LOBBIED_FOR: '#ef4444', VOTED_ON: '#22c55e',
    OWNS: '#6b7280', AFFILIATED_WITH: '#9ca3af', FILED_BY: '#f97316' }
  return colors[edgeType] || 'var(--text-muted)'
}
