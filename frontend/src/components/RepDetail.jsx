import { useEffect, useMemo, useState } from 'react'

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
  donor:          'Donor',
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
  donor:          '#f7d78a',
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
  const [expandedSections, setExpandedSections] = useState({})
  useEffect(() => {
    setExpandedSections({})
  }, [node?.id])
  const nodeMap = useMemo(() => {
    const m = {}
    nodes.forEach(n => { m[n.id] = n })
    return m
  }, [nodes])

  const connections = useMemo(() => {
    if (!node) return { votes: [], donors: [], lobbyists: [], recipients: [], bills: [], related: [] }

    const votes = []
    const donors = []
    const lobbyists = []
    const recipients = []
    const bills = []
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
      } else if ((t === 'INFLUENCES_BILL' || t === 'BACKS_BILL') && other.type === 'bill') {
        bills.push({ edge: e, bill: other, source: isSource ? node : other })
      } else if (t === 'DONATED_TO' && isTarget) {
        donors.push({ edge: e, donor: other })
      } else if (t === 'DONATED_TO' && isSource) {
        recipients.push({ edge: e, recipient: other })
      } else if (t === 'LOBBIED_FOR' || t === 'PAID_TO_LOBBY') {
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
    recipients.sort((a, b) => amt(b.edge) - amt(a.edge))
    bills.sort((a, b) => {
      const scoreA = (a.edge.confidence || a.edge.data?.confidence || 0) * 1000 + amt(a.edge)
      const scoreB = (b.edge.confidence || b.edge.data?.confidence || 0) * 1000 + amt(b.edge)
      return scoreB - scoreA
    })

    return { votes, donors, lobbyists, recipients, bills, related }
  }, [node, edges, nodeMap])

  if (!node) return null

  const party = node.party || node.data?.party
  const state = node.state || node.data?.state
  const chamber = node.chamber || node.data?.chamber
  const isRep = node.type === 'representative'
  const isBill = node.type === 'bill'
  const isPac = node.type === 'pac'
  const isLobbyist = node.type === 'lobbyist'
  const isOrgLike = node.type === 'organization' || node.type === 'shell_corp' || node.type === 'donor'
  const partyColor = PARTY_COLOR[party] || PARTY_COLOR.default
  const typeColor = TYPE_COLOR[node.type] || '#888'
  const individualLobbyists = node.individual_lobbyists || node.data?.individual_lobbyists || []
  const openSecretsIssues = node.opensecrets_issue_labels || node.data?.opensecrets_issue_labels || []
  const openSecretsYears = node.opensecrets_years || node.data?.opensecrets_years || []
  const parentOrg = node.parent_org || node.data?.parent_org
  const industryCode = node.industry_code || node.data?.industry_code

  const totalDonations = connections.donors.reduce((s, d) => s + (d.edge.amount || d.edge.data?.amount || 0), 0)
  const totalOutgoing = connections.recipients.reduce((s, d) => s + (d.edge.amount || d.edge.data?.amount || 0), 0)
  const allConnectionCount = (
    connections.votes.length +
    connections.donors.length +
    connections.lobbyists.length +
    connections.recipients.length +
    connections.bills.length +
    connections.related.length
  )

  function toggleSection(key) {
    setExpandedSections((current) => ({ ...current, [key]: !current[key] }))
  }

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
      {isOrgLike && (node.industry || node.employer) && (
        <div className="rep-detail-meta">{node.industry || node.employer}</div>
      )}
      {(parentOrg || industryCode || openSecretsYears.length) && (
        <div className="rep-detail-meta">
          {[parentOrg ? `Parent: ${parentOrg}` : '', industryCode ? `Industry ${industryCode}` : '', openSecretsYears.length ? `OpenSecrets ${openSecretsYears.join(', ')}` : '']
            .filter(Boolean)
            .join(' · ')}
        </div>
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
        {isLobbyist && (
          <>
            <StatPill label="Clients" value={fmt(connections.lobbyists.length)} />
            <StatPill label="Bills" value={fmt(connections.bills.length)} />
            <StatPill label="All links" value={fmt(allConnectionCount)} />
          </>
        )}
        {isOrgLike && (
          <>
            <StatPill label="Outflow" value={fmtMoney(totalOutgoing)} />
            <StatPill label="Bills" value={fmt(connections.bills.length)} />
          </>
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

      {connections.bills.length > 0 && (
        <Section
          title={isLobbyist ? 'Recent bills they may influence' : 'Related bills'}
          sectionKey="bills"
          expanded={!!expandedSections.bills}
          onToggle={toggleSection}
          total={connections.bills.length}
        >
          {sliceItems(connections.bills, !!expandedSections.bills, 8).map((item, i) => (
            <ConnectionRow
              key={i}
              label={item.bill.label || item.bill.name || item.bill.id}
              sub={[
                item.edge.issue_area,
                item.bill.policy_area,
                item.edge.confidence ? `confidence ${(item.edge.confidence * 100).toFixed(0)}%` : '',
              ].filter(Boolean).join(' · ')}
              badge={item.edge.amount ? fmtMoney(item.edge.amount) : null}
              badgeColor={item.edge.type === 'INFLUENCES_BILL' ? '#22c55e' : '#84cc16'}
              onClick={() => onNavigateTo?.(item.bill)}
            />
          ))}
        </Section>
      )}

      {/* PAC donors */}
      {connections.donors.length > 0 && (
        <Section
          title="PAC donors"
          sectionKey="donors"
          expanded={!!expandedSections.donors}
          onToggle={toggleSection}
          total={connections.donors.length}
        >
          {sliceItems(connections.donors, !!expandedSections.donors, 8).map((d, i) => (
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
        <Section
          title="Disbursements to"
          sectionKey="recipients"
          expanded={!!expandedSections.recipients}
          onToggle={toggleSection}
          total={connections.recipients.length}
        >
          {sliceItems(connections.recipients, !!expandedSections.recipients, 8).map((r, i) => (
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
        <Section
          title={isLobbyist ? 'All lobbying connections' : 'Lobbying connections'}
          sectionKey="lobbyists"
          expanded={!!expandedSections.lobbyists}
          onToggle={toggleSection}
          total={connections.lobbyists.length}
        >
          {sliceItems(connections.lobbyists, !!expandedSections.lobbyists, 8).map((l, i) => (
            <ConnectionRow
              key={i}
              label={l.other.label || l.other.name || l.other.id}
              sub={[
                l.edge.type === 'PAID_TO_LOBBY' ? 'payment flow' : l.other.type || '',
                l.edge.issue_area || '',
              ].filter(Boolean).join(' · ')}
              badge={fmtMoney(l.edge.amount || l.edge.data?.amount)}
              badgeColor={l.edge.type === 'PAID_TO_LOBBY' ? '#f59e0b' : '#f87171'}
              onClick={() => onNavigateTo?.(l.other)}
            />
          ))}
        </Section>
      )}

      {individualLobbyists.length > 0 && (
        <Section
          title="OpenSecrets lobbyists"
          sectionKey="individualLobbyists"
          expanded={!!expandedSections.individualLobbyists}
          onToggle={toggleSection}
          total={individualLobbyists.length}
        >
          {sliceItems(individualLobbyists, !!expandedSections.individualLobbyists, 8).map((name, i) => (
            <ConnectionRow
              key={i}
              label={name}
              sub="Named on OpenSecrets filing"
            />
          ))}
        </Section>
      )}

      {openSecretsIssues.length > 0 && (
        <Section
          title="OpenSecrets issues"
          sectionKey="openSecretsIssues"
          expanded={!!expandedSections.openSecretsIssues}
          onToggle={toggleSection}
          total={openSecretsIssues.length}
        >
          {sliceItems(openSecretsIssues, !!expandedSections.openSecretsIssues, 8).map((issue, i) => (
            <ConnectionRow
              key={i}
              label={issue}
              sub="Issue area from exact filing data"
            />
          ))}
        </Section>
      )}

      {/* Other connections */}
      {connections.related.length > 0 && (
        <Section
          title={isLobbyist ? 'Other linked entities' : 'Other connections'}
          sectionKey="related"
          expanded={!!expandedSections.related}
          onToggle={toggleSection}
          total={connections.related.length}
        >
          {sliceItems(connections.related, !!expandedSections.related, 6).map((r, i) => (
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
       connections.lobbyists.length === 0 && connections.bills.length === 0 &&
       connections.related.length === 0 && individualLobbyists.length === 0 &&
       openSecretsIssues.length === 0 && (
        <div className="rep-detail-empty">No connections loaded for this node.</div>
      )}
    </div>
  )
}

function sliceItems(items, expanded, count) {
  return expanded ? items : items.slice(0, count)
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

function Section({ title, children, sectionKey, expanded, onToggle, total }) {
  return (
    <div className="rep-section">
      <div className="rep-section-head">
        <div className="rep-section-title">{title}</div>
        {total > 8 && (
          <button className="rep-section-toggle" onClick={() => onToggle?.(sectionKey)}>
            {expanded ? 'Show less' : `Show all (${total})`}
          </button>
        )}
      </div>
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
