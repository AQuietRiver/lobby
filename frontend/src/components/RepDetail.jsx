import { useMemo } from 'react'

const PARTY_COLOR = { R: '#ef4444', D: '#3b82f6', I: '#6b7280', default: '#6b7280' }
const TYPE_LABEL = {
  representative: 'Representative',
  pac:            'PAC',
  lobbyist:       'Lobbyist',
  organization:   'Organization',
  shell_corp:     'Shell Corp',
  bill:           'Bill',
  report:         'Report',
  disclosure:     'Disclosure',
}
const TYPE_COLOR = {
  representative: '#60a5fa',
  pac:            '#fb923c',
  lobbyist:       '#f87171',
  organization:   '#facc15',
  shell_corp:     '#94a3b8',
  bill:           '#4ade80',
  report:         '#a78bfa',
  disclosure:     '#2dd4bf',
}

function fmt(n) {
  if (!n) return '—'
  return Number(n).toLocaleString('en-US', { maximumFractionDigits: 0 })
}

function fmtMoney(n) {
  if (!n) return null
  if (n >= 1_000_000) return `$${(n / 1_000_000).toFixed(1)}M`
  if (n >= 1_000) return `$${(n / 1_000).toFixed(0)}K`
  return `$${n}`
}

export default function RepDetail({ node, nodes, edges, onClose, onNavigateTo }) {
  const nodeMap = useMemo(() => {
    const m = {}
    nodes.forEach(n => { m[n.id] = n })
    return m
  }, [nodes])

  const connections = useMemo(() => {
    if (!node) return { votes: [], donors: [], lobbyists: [], recipients: [], related: [] }

    const votes = []
    const donors = []
    const lobbyists = []
    const recipients = []
    const related = []

    edges.forEach(e => {
      const isSource = e.source === node.id
      const isTarget = e.target === node.id
      if (!isSource && !isTarget) return

      const otherId = isSource ? e.target : e.source
      const other = nodeMap[otherId]
      if (!other) return

      const t = e.type || e.relation || ''
      if (t === 'VOTED_FOR' || t === 'VOTED_AGAINST' || t === 'ABSTAINED') {
        votes.push({ edge: e, bill: other, stance: t })
      } else if (t === 'DONATED_TO' && isTarget) {
        donors.push({ edge: e, donor: other })
      } else if (t === 'DONATED_TO' && isSource) {
        recipients.push({ edge: e, recipient: other })
      } else if (t === 'LOBBIED_FOR') {
        lobbyists.push({ edge: e, lobbyist: isSource ? other : node, client: isSource ? node : other, other })
      } else {
        related.push({ edge: e, other })
      }
    })

    votes.sort((a, b) => {
      const order = { VOTED_FOR: 0, VOTED_AGAINST: 1, ABSTAINED: 2 }
      return (order[a.stance] ?? 3) - (order[b.stance] ?? 3)
    })
    const amt = e => e.amount || e.data?.amount || 0
    donors.sort((a, b) => amt(b.edge) - amt(a.edge))

    return { votes, donors, lobbyists, recipients, related }
  }, [node, edges, nodeMap])

  if (!node) return null

  const party = node.party || node.data?.party
  const state = node.state || node.data?.state
  const chamber = node.chamber || node.data?.chamber
  const isRep = node.type === 'representative'
  const isBill = node.type === 'bill'
  const isPac = node.type === 'pac'
  const isLobbyist = node.type === 'lobbyist'
  const partyColor = PARTY_COLOR[party] || PARTY_COLOR.default
  const typeColor = TYPE_COLOR[node.type] || '#888'

  const totalDonations = connections.donors.reduce((s, d) => s + (d.edge.amount || d.edge.data?.amount || 0), 0)

  return (
    <div className="rep-detail">
      <div className="rep-detail-header">
        <div className="rep-detail-badges">
          <span className="rep-type-badge" style={{ background: `${typeColor}22`, color: typeColor, borderColor: `${typeColor}44` }}>
            {TYPE_LABEL[node.type] || node.type}
          </span>
          {isRep && party && (
            <span className="rep-party-badge" style={{ background: `${partyColor}22`, color: partyColor, borderColor: `${partyColor}44` }}>
              {party}
            </span>
          )}
        </div>
        <button className="rep-detail-close" onClick={onClose} aria-label="Close">✕</button>
      </div>

      <div className="rep-detail-name">{node.label || node.name || node.id}</div>

      {isRep && (state || chamber) && (
        <div className="rep-detail-meta">
          {[state, chamber].filter(Boolean).join(' · ')}
        </div>
      )}
      {isBill && node.title && node.title !== (node.label || node.name) && (
        <div className="rep-detail-meta">{node.title || node.data?.title}</div>
      )}
      {isPac && (
        <div className="rep-detail-meta">
          {node.designation || node.data?.designation || 'Political Action Committee'}
        </div>
      )}
      {isLobbyist && node.firm && (
        <div className="rep-detail-meta">{node.firm}</div>
      )}

      {/* Quick stats */}
      <div className="rep-stats-row">
        {isRep && (
          <>
            <StatPill label="Votes" value={fmt(connections.votes.length)} />
            <StatPill label="Donors" value={fmt(connections.donors.length)} />
            {totalDonations > 0 && <StatPill label="PAC $" value={fmtMoney(totalDonations)} />}
          </>
        )}
        {isPac && (
          <>
            {node.total_raised && <StatPill label="Raised" value={fmtMoney(node.total_raised)} />}
            {node.total_spent && <StatPill label="Spent" value={fmtMoney(node.total_spent)} />}
            <StatPill label="Transfers" value={fmt(connections.recipients.length)} />
          </>
        )}
        {isBill && (
          <StatPill label="Votes cast" value={fmt(connections.votes.length)} />
        )}
        {!isRep && !isPac && !isBill && connections.related.length > 0 && (
          <StatPill label="Connections" value={fmt(connections.related.length)} />
        )}
      </div>

      {/* Voting record */}
      {connections.votes.length > 0 && (
        <Section title={isBill ? 'Votes cast on this bill' : 'Recent votes'}>
          {connections.votes.slice(0, 12).map((v, i) => {
            const other = v.bill
            const party = isBill ? (other.party || other.data?.party) : null
            const partyColor = party === 'R' ? '#ef4444' : party === 'D' ? '#3b82f6' : '#6b7280'
            return (
              <ConnectionRow
                key={i}
                label={other.label || other.name || other.id}
                party={isBill ? party : null}
                partyColor={partyColor}
                sub={v.edge.vote_date || v.edge.data?.vote_date || ''}
                badge={v.stance === 'VOTED_FOR' ? 'For' : v.stance === 'VOTED_AGAINST' ? 'Against' : 'Abstained'}
                badgeColor={v.stance === 'VOTED_FOR' ? '#22c55e' : v.stance === 'VOTED_AGAINST' ? '#ef4444' : '#6b7280'}
                onClick={() => onNavigateTo?.(other)}
              />
            )
          })}
        </Section>
      )}

      {/* PAC donors */}
      {connections.donors.length > 0 && (
        <Section title="PAC donors">
          {connections.donors.slice(0, 8).map((d, i) => (
            <ConnectionRow
              key={i}
              label={d.donor.label || d.donor.name || d.donor.id}
              sub={d.donor.type || ''}
              badge={fmtMoney(d.edge.amount || d.edge.data?.amount)}
              badgeColor="#fb923c"
              onClick={() => onNavigateTo?.(d.donor)}
            />
          ))}
        </Section>
      )}

      {/* PAC disbursements */}
      {connections.recipients.length > 0 && (
        <Section title="Disbursements to">
          {connections.recipients.slice(0, 8).map((r, i) => (
            <ConnectionRow
              key={i}
              label={r.recipient.label || r.recipient.name || r.recipient.id}
              sub={r.recipient.type || ''}
              badge={fmtMoney(r.edge.amount)}
              badgeColor="#fb923c"
              onClick={() => onNavigateTo?.(r.recipient)}
            />
          ))}
        </Section>
      )}

      {/* Lobbyists */}
      {connections.lobbyists.length > 0 && (
        <Section title="Lobbying connections">
          {connections.lobbyists.slice(0, 8).map((l, i) => (
            <ConnectionRow
              key={i}
              label={l.other.label || l.other.name || l.other.id}
              sub={l.other.type || ''}
              onClick={() => onNavigateTo?.(l.other)}
            />
          ))}
        </Section>
      )}

      {/* Other connections */}
      {connections.related.length > 0 && (
        <Section title="Other connections">
          {connections.related.slice(0, 6).map((r, i) => (
            <ConnectionRow
              key={i}
              label={r.other.label || r.other.name || r.other.id}
              sub={r.edge.type || r.other.type || ''}
              onClick={() => onNavigateTo?.(r.other)}
            />
          ))}
        </Section>
      )}

      {connections.votes.length === 0 && connections.donors.length === 0 &&
       connections.lobbyists.length === 0 && connections.related.length === 0 && (
        <div className="rep-detail-empty">No connections loaded for this node.</div>
      )}
    </div>
  )
}

function StatPill({ label, value }) {
  if (!value || value === '—' || value === null) return null
  return (
    <div className="rep-stat-pill">
      <span className="rep-stat-value">{value}</span>
      <span className="rep-stat-label">{label}</span>
    </div>
  )
}

function Section({ title, children }) {
  return (
    <div className="rep-section">
      <div className="rep-section-title">{title}</div>
      <div className="rep-section-list">{children}</div>
    </div>
  )
}

function ConnectionRow({ label, sub, badge, badgeColor, party, partyColor, onClick }) {
  return (
    <button className="rep-conn-row" onClick={onClick}>
      <div className="rep-conn-info">
        <div className="rep-conn-label-row">
          <span className="rep-conn-label">{label}</span>
          {party && (
            <span className="rep-conn-party" style={{ color: partyColor, borderColor: `${partyColor}55`, background: `${partyColor}18` }}>
              {party}
            </span>
          )}
        </div>
        {sub && <span className="rep-conn-sub">{sub}</span>}
      </div>
      {badge && (
        <span className="rep-conn-badge" style={{ color: badgeColor, borderColor: `${badgeColor}44`, background: `${badgeColor}18` }}>
          {badge}
        </span>
      )}
    </button>
  )
}
