import { useMemo } from 'react'
import { NODE_COLORS } from './NetworkGraph.jsx'

const TYPE_LABELS = {
  lobbyist: 'Lobbyist',
  representative: 'Representative',
  organization: 'Organization',
  pac: 'PAC',
  shell_corp: 'Shell Corp',
  bill: 'Bill',
  report: 'Congressional Report',
  disclosure: 'Financial Disclosure',
}

export default function Sidebar({ selectedNode, nodes, edges, onNavigateTo }) {
  const connections = useMemo(() => {
    if (!selectedNode) return []
    return edges
      .filter((edge) => edge.source === selectedNode.id || edge.target === selectedNode.id)
      .map((edge) => {
        const otherId = edge.source === selectedNode.id ? edge.target : edge.source
        const other = nodes.find((node) => node.id === otherId)
        return { edge, other, direction: edge.source === selectedNode.id ? 'out' : 'in' }
      })
      .filter((connection) => connection.other)
  }, [selectedNode, nodes, edges])

  const stats = useMemo(() => computeStats(selectedNode, connections), [selectedNode, connections])

  if (!selectedNode) return <EmptyState />

  const color = NODE_COLORS[selectedNode.type] || '#6b7280'
  const typeLabel = TYPE_LABELS[selectedNode.type] || selectedNode.type

  return (
    <div className="panel-right">
      <div className="entity-header">
        <div>
          <span className="entity-type-badge" style={{ background: `${color}22`, color }}>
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

      {stats.length > 0 && (
        <>
          <div className="section-title">Key Stats</div>
          <div className="stat-grid" style={{ marginBottom: 16 }}>
            {stats.map((stat) => (
              <div key={stat.label} className="stat-cell">
                <div className="stat-value">{stat.value}</div>
                <div className="stat-label">{stat.label}</div>
              </div>
            ))}
          </div>
        </>
      )}

      <EntityDetails node={selectedNode} connections={connections} />

      {connections.length > 0 && (
        <>
          <div className="section-title mt-16" style={{ marginTop: 16 }}>
            Connections ({connections.length})
          </div>
          <div className="connection-list">
            {connections.map(({ edge, other, direction }) => (
              <div key={edge.id} className="connection-item" onClick={() => onNavigateTo?.(other)}>
                <div>
                  <div style={{ fontSize: 13 }}>{other.name || other.label}</div>
                  <div className="connection-edge-type" style={{ color: directionColor(edge.type) }}>
                    {direction === 'out' ? '->' : '<-'} {edge.type}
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

function EntityDetails({ node, connections }) {
  const rows = []

  if (node.type === 'lobbyist') {
    if (node.firm) rows.push(['Firm', node.firm])
    if (node.registration_id) rows.push(['Registration', node.registration_id])
    if (node.active != null) rows.push(['Status', node.active ? 'Active' : 'Inactive'])
  }
  if (node.type === 'representative') {
    if (node.party) rows.push(['Party', node.party === 'R' ? 'Republican' : node.party === 'D' ? 'Democrat' : node.party])
    if (node.state) rows.push(['State', node.state])
    if (node.chamber) rows.push(['Chamber', node.chamber])
    if (node.district) rows.push(['District', node.district])
    if (node.website) rows.push(['Website', node.website])
    if (node.phone) rows.push(['Phone', node.phone])
    if (node.twitter) rows.push(['Twitter', `@${node.twitter}`])
    if (node.facebook) rows.push(['Facebook', node.facebook])
    if (node.youtube) rows.push(['YouTube', node.youtube])
  }
  if (node.type === 'organization' || node.type === 'shell_corp') {
    if (node.industry) rows.push(['Industry', node.industry])
    if (node.is_llc != null) rows.push(['LLC', node.is_llc ? 'Yes' : 'No'])
    if (node.disclosure_score != null) rows.push(['Disclosure Score', disclosureLabel(node.disclosure_score)])
  }
  if (node.type === 'pac') {
    if (node.fec_id) rows.push(['FEC ID', node.fec_id])
    if (node.total_raised) rows.push(['Total Raised', `$${Number(node.total_raised).toLocaleString()}`])
    if (node.total_spent) rows.push(['Total Spent', `$${Number(node.total_spent).toLocaleString()}`])
  }
  if (node.type === 'bill') {
    if (node.title) rows.push(['Title', node.title])
    if (node.status) rows.push(['Status', node.status])
    if (node.policy_area) rows.push(['Policy Area', node.policy_area])
  }
  if (node.type === 'report') {
    if (node.title) rows.push(['Title', node.title])
    if (node.report_number) rows.push(['Report #', node.report_number])
    if (node.chamber) rows.push(['Chamber', node.chamber])
    if (node.related_bill_number) rows.push(['Related Bill', node.related_bill_number])
    if (node.details_url) rows.push(['Details', node.details_url])
  }
  if (node.type === 'disclosure') {
    if (node.filing_year) rows.push(['Year', String(node.filing_year)])
    if (node.filing_type) rows.push(['Type', node.filing_type])
    if (node.pdf_url) rows.push(['PDF', node.pdf_url])
  }

  return (
    <>
      {rows.length > 0 && (
        <>
          <div className="section-title mt-16" style={{ marginTop: 16 }}>Details</div>
          <div className="card" style={{ padding: '8px 12px' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse' }}>
              <tbody>
                {rows.map(([label, value]) => (
                  <tr key={label} style={{ borderBottom: '1px solid var(--border)' }}>
                    <td style={{ padding: '6px 0', fontSize: 11, color: 'var(--text-muted)', width: '40%' }}>{label}</td>
                    <td style={{ padding: '6px 0', fontSize: 13, color: 'var(--text-primary)', wordBreak: 'break-word' }}>
                      {String(value).startsWith('http')
                        ? <a href={value} target="_blank" rel="noreferrer" style={{ color: 'var(--accent)' }}>{value}</a>
                        : value}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {node.type === 'representative' && Array.isArray(node.committee_memberships) && node.committee_memberships.length > 0 && (
        <>
          <div className="section-title mt-16" style={{ marginTop: 16 }}>Committee Memberships</div>
          <div className="card">
            <div className="connection-list">
              {node.committee_memberships.map((membership) => (
                <div key={membership} className="connection-edge-type" style={{ color: 'var(--text-secondary)' }}>
                  {membership}
                </div>
              ))}
            </div>
          </div>
        </>
      )}

      {node.type === 'representative' && Array.isArray(node.financial_disclosures) && node.financial_disclosures.length > 0 && (
        <>
          <div className="section-title mt-16" style={{ marginTop: 16 }}>Financial Disclosures</div>
          <div className="card">
            <div className="connection-list">
              {node.financial_disclosures
                .slice()
                .sort((left, right) => (right.year || 0) - (left.year || 0))
                .map((disclosure) => (
                  <a
                    key={`${disclosure.year}-${disclosure.url}`}
                    href={disclosure.url}
                    target="_blank"
                    rel="noreferrer"
                    className="connection-item"
                    style={{ textDecoration: 'none', color: 'inherit' }}
                  >
                    <div>
                      <div style={{ fontSize: 13 }}>{disclosure.year} Financial Disclosure</div>
                      <div className="connection-edge-type">{disclosure.filing_type || 'Annual filing'}</div>
                    </div>
                    <span style={{ fontSize: 11, color: 'var(--accent)' }}>Open PDF</span>
                  </a>
                ))}
            </div>
          </div>
        </>
      )}

      {node.type === 'bill' && connections.some((connection) => connection.edge.type === 'HAS_REPORT') && (
        <>
          <div className="section-title mt-16" style={{ marginTop: 16 }}>Congressional Reports</div>
          <div className="card">
            <div className="connection-list">
              {connections
                .filter((connection) => connection.edge.type === 'HAS_REPORT')
                .map(({ other }) => (
                  <div key={other.id} className="connection-edge-type" style={{ color: 'var(--text-secondary)' }}>
                    {other.report_number || other.label}: {other.title}
                  </div>
                ))}
            </div>
          </div>
        </>
      )}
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
          ['HAS_DISCLOSURE', '#14b8a6'],
          ['HAS_REPORT', '#8b5cf6'],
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

function renderSubtitle(node) {
  if (node.type === 'lobbyist') return node.firm || ''
  if (node.type === 'representative') return `${node.party || '?'}-${node.state || '?'}, ${node.chamber || ''}`
  if (node.type === 'organization' || node.type === 'shell_corp') return `${node.industry || ''}${node.is_llc ? ' · LLC' : ''}`
  if (node.type === 'pac') return `FEC ID: ${node.fec_id || 'N/A'}`
  if (node.type === 'bill') return node.status || ''
  if (node.type === 'report') return node.title || ''
  if (node.type === 'disclosure') return node.filing_type || ''
  return ''
}

function computeStats(node, connections) {
  if (!node) return []
  const stats = [{ label: 'Connections', value: connections.length }]

  const donations = connections.filter((connection) => connection.edge.type === 'DONATED_TO')
  if (donations.length) {
    const total = donations.reduce((sum, connection) => sum + (connection.edge.amount || 0), 0)
    stats.push({ label: 'Donation Flow', value: `$${abbreviate(total)}` })
  }
  const lobbying = connections.filter((connection) => connection.edge.type === 'LOBBIED_FOR')
  if (lobbying.length) {
    const total = lobbying.reduce((sum, connection) => sum + (connection.edge.amount || 0), 0)
    stats.push({ label: 'Lobbying Spend', value: `$${abbreviate(total)}` })
  }
  const disclosures = connections.filter((connection) => connection.edge.type === 'HAS_DISCLOSURE')
  if (disclosures.length) stats.push({ label: 'Disclosures', value: disclosures.length })
  const reports = connections.filter((connection) => connection.edge.type === 'HAS_REPORT')
  if (reports.length) stats.push({ label: 'Reports', value: reports.length })

  return stats
}

function abbreviate(value) {
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}M`
  if (value >= 1_000) return `${(value / 1_000).toFixed(0)}K`
  return value.toLocaleString()
}

function disclosureLabel(score) {
  if (score < 0.2) return `${(score * 100).toFixed(0)}% Very Low`
  if (score < 0.5) return `${(score * 100).toFixed(0)}% Low`
  return `${(score * 100).toFixed(0)}%`
}

function directionColor(edgeType) {
  const colors = {
    DONATED_TO: '#3b82f6',
    LOBBIED_FOR: '#ef4444',
    VOTED_ON: '#22c55e',
    OWNS: '#6b7280',
    AFFILIATED_WITH: '#9ca3af',
    FILED_BY: '#f97316',
    HAS_DISCLOSURE: '#14b8a6',
    HAS_REPORT: '#8b5cf6',
  }
  return colors[edgeType] || 'var(--text-muted)'
}
