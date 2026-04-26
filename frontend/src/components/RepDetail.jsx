import { useEffect, useMemo, useState } from 'react'
import StoryTimeline from './StoryTimeline.jsx'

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
  contract:       'Federal Award',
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
  contract:       '#38bdf8',
}

function fmt(n) {
  if (!n) return '—'
  return Number(n).toLocaleString('en-US', { maximumFractionDigits: 0 })
}

function fmtMoney(n) {
  if (!n) return null
  return `$${Number(n).toLocaleString('en-US', { maximumFractionDigits: 0 })}`
}

function edgeDate(edge) {
  const raw = edge.date || edge.filing_date || edge.vote_date || edge.data?.date
  if (!raw) return null
  const s = String(raw).trim()
  // FEC compact MMDDYYYY format e.g. "10152025"
  if (/^\d{8}$/.test(s)) {
    const d = new Date(`${s.slice(4)}-${s.slice(0, 2)}-${s.slice(2, 4)}`)
    if (!isNaN(d.getTime())) return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })
  }
  const d = new Date(s)
  if (isNaN(d.getTime())) return null
  return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })
}

function isPlaceholder(node) {
  const label = (node?.label || node?.name || '').trim().toUpperCase()
  return !label || label === 'NONE'
}

export default function RepDetail({ node, nodes, edges, onClose, onNavigateTo, onStartTrace }) {
  const [expandedSections, setExpandedSections] = useState({})
  const [detailView, setDetailView] = useState('timeline')
  useEffect(() => {
    setExpandedSections({})
  }, [node?.id])
  const nodeMap = useMemo(() => {
    const m = {}
    nodes.forEach(n => { m[n.id] = n })
    return m
  }, [nodes])

  const connections = useMemo(() => {
    if (!node) return { votes: [], donors: [], lobbyists: [], recipients: [], bills: [], related: [], contracts: [], foreign: [], influenceLinks: [] }

    const votes = []
    const donors = []
    const lobbyists = []
    const recipients = []
    const bills = []
    const related = []
    const contracts = []
    const foreign = []
    const influenceLinks = []
    const affiliationTypes = new Set(['AFFILIATED_WITH', 'OWNS', 'FILED_BY', 'LOBBIED_FOR', 'PAID_TO_LOBBY'])
    const billEdgeTypes = new Set(['INFLUENCES_BILL', 'BACKS_BILL'])
    const neighborMap = new Map()
    const outgoingBillEdges = new Map()

    edges.forEach((edge) => {
      if (affiliationTypes.has(edge.type)) {
        if (!neighborMap.has(edge.source)) neighborMap.set(edge.source, [])
        if (!neighborMap.has(edge.target)) neighborMap.set(edge.target, [])
        neighborMap.get(edge.source).push(edge.target)
        neighborMap.get(edge.target).push(edge.source)
      }
      if (billEdgeTypes.has(edge.type)) {
        if (!outgoingBillEdges.has(edge.source)) outgoingBillEdges.set(edge.source, [])
        outgoingBillEdges.get(edge.source).push(edge)
      }
    })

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
      } else if (t === 'WON_CONTRACT') {
        contracts.push({ edge: e, contract: isSource ? other : node, org: isSource ? node : other })
      } else if (t === 'REPRESENTS') {
        foreign.push({ edge: e, principal: isSource ? other : node, agent: isSource ? node : other })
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

    if (node.type === 'representative') {
      const seenInfluence = new Set()
      donors.forEach((donation) => {
        const donor = donation.donor
        const queue = [{ id: donor.id, depth: 0, via: donor.label || donor.name || donor.id }]
        const visited = new Set([donor.id])

        while (queue.length) {
          const current = queue.shift()
          const billEdges = outgoingBillEdges.get(current.id) || []
          billEdges.forEach((billEdge) => {
            const bill = nodeMap[billEdge.target]
            if (!bill) return
            const key = `${donor.id}::${bill.id}::${current.via}`
            if (seenInfluence.has(key)) return
            seenInfluence.add(key)
            influenceLinks.push({
              donor,
              bill,
              donationEdge: donation.edge,
              billEdge,
              via: current.via,
            })
          })

          if (current.depth >= 2) continue
          ;(neighborMap.get(current.id) || []).forEach((neighborId) => {
            if (visited.has(neighborId)) return
            visited.add(neighborId)
            const neighbor = nodeMap[neighborId]
            queue.push({
              id: neighborId,
              depth: current.depth + 1,
              via: neighbor?.label || neighbor?.name || current.via,
            })
          })
        }
      })

      influenceLinks.sort((a, b) => {
        const aScore = (a.billEdge.confidence || a.billEdge.data?.confidence || 0) * 1000 + amt(a.donationEdge)
        const bScore = (b.billEdge.confidence || b.billEdge.data?.confidence || 0) * 1000 + amt(b.donationEdge)
        return bScore - aScore
      })
    }

    contracts.sort((a, b) => (b.edge.amount || 0) - (a.edge.amount || 0))
    foreign.sort((a, b) => {
      const aName = a.principal?.country || ''
      const bName = b.principal?.country || ''
      return aName.localeCompare(bName)
    })

    return { votes, donors, lobbyists, recipients, bills, related, contracts, foreign, influenceLinks }
  }, [node, edges, nodeMap])

  if (!node) return null

  const party = node.party || node.data?.party
  const state = node.state || node.data?.state
  const chamber = node.chamber || node.data?.chamber
  const isRep = node.type === 'representative'
  const isBill = node.type === 'bill'
  const isPac = node.type === 'pac'
  const isLobbyist = node.type === 'lobbyist'
  const isContract = node.type === 'contract'
  const isOrgLike = node.type === 'organization' || node.type === 'shell_corp' || node.type === 'donor'
  const partyColor = PARTY_COLOR[party] || PARTY_COLOR.default
  const typeColor = TYPE_COLOR[node.type] || '#888'
  const individualLobbyists = node.individual_lobbyists || node.data?.individual_lobbyists || []
  const openSecretsIssues = node.opensecrets_issue_labels || node.data?.opensecrets_issue_labels || []
  const openSecretsYears = node.opensecrets_years || node.data?.opensecrets_years || []
  const parentOrg = node.parent_org || node.data?.parent_org
  const industryCode = node.industry_code || node.data?.industry_code
  const billSummary = buildBillSummary(node)
  const billUrl = node.bill_url || node.data?.bill_url
  const reportUrl = node.report_url || node.details_url || node.data?.report_url || node.data?.details_url
  const awardUrl = node.award_url || node.data?.award_url

  const totalDonations = connections.donors.reduce((s, d) => s + (d.edge.amount || d.edge.data?.amount || 0), 0)
  const totalOutgoing = connections.recipients.reduce((s, d) => s + (d.edge.amount || d.edge.data?.amount || 0), 0)
  const totalContracts = connections.contracts.reduce((s, c) => s + (c.edge.amount || c.contract?.amount || 0), 0)
  const allConnectionCount = (
    connections.votes.length +
    connections.donors.length +
    connections.lobbyists.length +
    connections.recipients.length +
    connections.bills.length +
    connections.contracts.length +
    connections.foreign.length +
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
      {isContract && (
        <div className="rep-detail-meta">
          {[node.agency, node.award_category, node.start_date].filter(Boolean).join(' - ')}
        </div>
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
        {isContract && (
          <>
            {node.amount > 0 && <StatPill label="Award" value={fmtMoney(node.amount)} />}
            {node.total_outlays > 0 && <StatPill label="Outlays" value={fmtMoney(node.total_outlays)} />}
            {node.naics_code && <StatPill label="NAICS" value={node.naics_code} />}
          </>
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
            {connections.contracts.length > 0 && (
              <StatPill label="Contracts" value={totalContracts > 0 ? fmtMoney(totalContracts) : fmt(connections.contracts.length)} />
            )}
          </>
        )}
        {isLobbyist && connections.foreign.length > 0 && (
          <StatPill label="Foreign" value={fmt(connections.foreign.length)} />
        )}
        {!isRep && !isPac && !isBill && connections.related.length > 0 && (
          <StatPill label="Connections" value={fmt(connections.related.length)} />
        )}
      </div>

      {isBill && (billSummary || billUrl || reportUrl) && (
        <div className="rep-bill-summary-card">
          {billSummary && <div className="rep-bill-summary-text">{billSummary}</div>}
          <div className="rep-bill-summary-actions">
            {billUrl && (
              <a className="rep-bill-link" href={billUrl} target="_blank" rel="noreferrer">
                View bill
              </a>
            )}
            {reportUrl && (
              <a className="rep-bill-link rep-bill-link--muted" href={reportUrl} target="_blank" rel="noreferrer">
                Committee report
              </a>
            )}
          </div>
        </div>
      )}

      {isContract && (
        <div className="rep-bill-summary-card">
          {node.description && <div className="rep-bill-summary-text">{node.description}</div>}
          <div className="rep-bill-summary-text">
            {[
              node.funding_agency ? `Funding: ${node.funding_agency}` : null,
              node.sub_agency ? `Sub-agency: ${node.sub_agency}` : null,
              node.naics_description || node.psc_description || null,
              node.place_of_performance ? `Performance: ${node.place_of_performance}` : null,
              node.recipient_uei ? `UEI: ${node.recipient_uei}` : null,
            ].filter(Boolean).join(' | ')}
          </div>
          {awardUrl && (
            <div className="rep-bill-summary-actions">
              <a className="rep-bill-link" href={awardUrl} target="_blank" rel="noreferrer">
                View award
              </a>
            </div>
          )}
        </div>
      )}

      {/* View toggle: Timeline / Sections */}
      <div className="rep-detail-view-toggle">
        <button
          className={`rep-detail-view-btn${detailView === 'timeline' ? ' active' : ''}`}
          onClick={() => setDetailView('timeline')}
        >
          Timeline
        </button>
        <button
          className={`rep-detail-view-btn${detailView === 'sections' ? ' active' : ''}`}
          onClick={() => setDetailView('sections')}
        >
          Sections
        </button>
      </div>

      {detailView === 'timeline' && (
        <StoryTimeline
          connections={connections}
          node={node}
          onNavigateTo={onNavigateTo}
        />
      )}

      {detailView === 'sections' && connections.votes.length > 0 && (
        <Section title={isBill ? 'Votes cast on this bill' : 'Recent votes'}>
          {isBill ? (
            // Bill view: group voters by party
            (() => {
              const byParty = {}
              connections.votes.forEach(v => {
                const p = v.bill.party || v.bill.data?.party || '?'
                if (!byParty[p]) byParty[p] = []
                byParty[p].push(v)
              })
              return ['D', 'R', 'I', '?']
                .filter(p => byParty[p]?.length)
                .map(p => {
                  const partyLabel = p === 'D' ? 'Democrats' : p === 'R' ? 'Republicans' : p === 'I' ? 'Independents' : 'Other'
                  const color = PARTY_COLOR[p] || PARTY_COLOR.default
                  return (
                    <VoteFold key={p} label={partyLabel} color={color} count={byParty[p].length}>
                      {byParty[p].map((v, i) => (
                        <ConnectionRow
                          key={i}
                          label={v.bill.label || v.bill.name || v.bill.id}
                          sub={edgeDate(v.edge) || ''}
                          badge={v.stance === 'VOTED_FOR' ? 'For' : v.stance === 'VOTED_AGAINST' ? 'Against' : 'Abstained'}
                          badgeColor={v.stance === 'VOTED_FOR' ? '#22c55e' : v.stance === 'VOTED_AGAINST' ? '#ef4444' : '#6b7280'}
                          onClick={() => onNavigateTo?.(v.bill)}
                        />
                      ))}
                    </VoteFold>
                  )
                })
            })()
          ) : (
            // Rep view: group by stance
            (() => {
              const byStance = { VOTED_FOR: [], VOTED_AGAINST: [], ABSTAINED: [] }
              connections.votes.forEach(v => {
                const bucket = byStance[v.stance] || byStance.ABSTAINED
                bucket.push(v)
              })
              return [
                { key: 'VOTED_FOR',     label: 'Voted For',  color: '#22c55e' },
                { key: 'VOTED_AGAINST', label: 'Voted Against', color: '#ef4444' },
                { key: 'ABSTAINED',     label: 'Abstained',  color: '#6b7280' },
              ]
                .filter(s => byStance[s.key]?.length)
                .map(({ key, label, color }) => (
                  <VoteFold key={key} label={label} color={color} count={byStance[key].length}>
                    {byStance[key].map((v, i) => (
                      <ConnectionRow
                        key={i}
                        label={v.bill.label || v.bill.name || v.bill.id}
                        sub={v.bill.policy_area || v.bill.data?.policy_area || ''}
                        onClick={() => onNavigateTo?.(v.bill)}
                      />
                    ))}
                  </VoteFold>
                ))
            })()
          )}
        </Section>
      )}

      {detailView === 'sections' && connections.bills.length > 0 && (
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
                edgeDate(item.edge),
              ].filter(Boolean).join(' · ')}
              badge={item.edge.amount ? fmtMoney(item.edge.amount) : null}
              badgeColor={item.edge.type === 'INFLUENCES_BILL' ? '#22c55e' : '#84cc16'}
              onClick={() => onNavigateTo?.(item.bill)}
            />
          ))}
        </Section>
      )}

      {detailView === 'sections' && connections.influenceLinks.length > 0 && (
        <Section
          title="Donor-linked bills"
          sectionKey="influenceLinks"
          expanded={!!expandedSections.influenceLinks}
          onToggle={toggleSection}
          total={connections.influenceLinks.length}
        >
          {sliceItems(connections.influenceLinks, !!expandedSections.influenceLinks, 8).map((item, i) => (
            <ConnectionRow
              key={i}
              label={item.bill.label || item.bill.name || item.bill.id}
              sub={[
                item.donor.label || item.donor.name,
                item.via && item.via !== (item.donor.label || item.donor.name) ? `via ${item.via}` : '',
                item.billEdge.issue_area || item.bill.policy_area || '',
                edgeDate(item.donationEdge),
              ].filter(Boolean).join(' · ')}
              badge={fmtMoney(item.donationEdge.amount || item.donationEdge.data?.amount)}
              badgeColor="#4ade80"
              onClick={() => onNavigateTo?.(item.bill)}
            />
          ))}
        </Section>
      )}

      {/* PAC donors */}
      {detailView === 'sections' && connections.donors.length > 0 && (
        <Section
          title="PAC donors"
          sectionKey="donors"
          expanded={!!expandedSections.donors}
          onToggle={toggleSection}
          total={connections.donors.length}
        >
          {sliceItems(connections.donors.filter(d => !isPlaceholder(d.donor)), !!expandedSections.donors, 8).map((d, i) => (
            <ConnectionRow
              key={i}
              label={d.donor.label || d.donor.name || d.donor.id}
              sub={[d.donor.type, edgeDate(d.edge)].filter(Boolean).join(' · ')}
              badge={fmtMoney(d.edge.amount || d.edge.data?.amount)}
              badgeColor="#fb923c"
              onClick={() => onNavigateTo?.(d.donor)}
            />
          ))}
        </Section>
      )}

      {/* PAC disbursements */}
      {detailView === 'sections' && connections.recipients.length > 0 && (
        <Section
          title="Disbursements to"
          sectionKey="recipients"
          expanded={!!expandedSections.recipients}
          onToggle={toggleSection}
          total={connections.recipients.length}
        >
          {sliceItems(connections.recipients.filter(r => !isPlaceholder(r.recipient)), !!expandedSections.recipients, 8).map((r, i) => (
            <ConnectionRow
              key={i}
              label={r.recipient.label || r.recipient.name || r.recipient.id}
              sub={[r.recipient.type, edgeDate(r.edge)].filter(Boolean).join(' · ')}
              badge={fmtMoney(r.edge.amount)}
              badgeColor="#fb923c"
              onClick={() => onNavigateTo?.(r.recipient)}
            />
          ))}
        </Section>
      )}

      {/* Lobbyists */}
      {detailView === 'sections' && connections.lobbyists.length > 0 && (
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
                edgeDate(l.edge),
              ].filter(Boolean).join(' · ')}
              badge={fmtMoney(l.edge.amount || l.edge.data?.amount)}
              badgeColor={l.edge.type === 'PAID_TO_LOBBY' ? '#f59e0b' : '#f87171'}
              onClick={() => onNavigateTo?.(l.other)}
            />
          ))}
        </Section>
      )}

      {detailView === 'sections' && individualLobbyists.length > 0 && (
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

      {detailView === 'sections' && openSecretsIssues.length > 0 && (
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
      {detailView === 'sections' && connections.contracts.length > 0 && (
        <Section
          title="Federal Contracts & Grants"
          sectionKey="contracts"
          expanded={!!expandedSections.contracts}
          onToggle={toggleSection}
          total={connections.contracts.length}
        >
          {sliceItems(connections.contracts, !!expandedSections.contracts, 6).map((c, i) => {
            const contract = c.contract
            const amount = c.edge.amount || contract.amount
            return (
              <ConnectionRow
                key={i}
                label={contract.label || contract.name || contract.id}
                sub={[
                  contract.agency,
                  contract.funding_agency && contract.funding_agency !== contract.agency ? `Funding: ${contract.funding_agency}` : null,
                  amount ? fmtMoney(amount) : null,
                  c.edge.date ? edgeDate(c.edge) : contract.start_date,
                  contract.naics_code ? `NAICS ${contract.naics_code}` : null,
                  c.edge.match_confidence ? `${Math.round(c.edge.match_confidence * 100)}% match` : null,
                ].filter(Boolean).join(' · ')}
                badge={contract.award_category === 'grant' ? 'Grant' : contract.award_category === 'idv' ? 'IDV' : 'Contract'}
                badgeColor="#38bdf8"
                onClick={() => onNavigateTo?.(contract)}
              />
            )
          })}
        </Section>
      )}

      {detailView === 'sections' && connections.foreign.length > 0 && (
        <Section
          title="Foreign Representation (FARA)"
          sectionKey="foreign"
          expanded={!!expandedSections.foreign}
          onToggle={toggleSection}
          total={connections.foreign.length}
        >
          {sliceItems(connections.foreign, !!expandedSections.foreign, 6).map((f, i) => {
            const principal = f.principal
            return (
              <ConnectionRow
                key={i}
                label={principal.label || principal.name || principal.id}
                sub={[
                  principal.country,
                  principal.entity_type,
                  f.edge.registration_date,
                ].filter(Boolean).join(' · ')}
                badge={principal.country || 'Foreign'}
                badgeColor="#f43f5e"
                onClick={() => onNavigateTo?.(principal)}
              />
            )
          })}
        </Section>
      )}

      {detailView === 'sections' && connections.related.length > 0 && (
        <Section
          title={isLobbyist ? 'Other linked entities' : 'Other connections'}
          sectionKey="related"
          expanded={!!expandedSections.related}
          onToggle={toggleSection}
          total={connections.related.length}
        >
          {sliceItems(connections.related.filter(r => !isPlaceholder(r.other)), !!expandedSections.related, 6).map((r, i) => (
            <ConnectionRow
              key={i}
              label={r.other.label || r.other.name || r.other.id}
              sub={r.edge.type || r.other.type || ''}
              onClick={() => onNavigateTo?.(r.other)}
            />
          ))}
        </Section>
      )}

      {onStartTrace && (
        <button className="rep-detail-trace-btn" onClick={() => onStartTrace(node)}>
          Trace money path from this node
        </button>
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

function VoteFold({ label, color, count, children }) {
  const [open, setOpen] = useState(count <= 4)
  return (
    <div className="vote-fold">
      <button className="vote-fold__head" onClick={() => setOpen(o => !o)}>
        <span className="vote-fold__label" style={{ color }}>{label}</span>
        <span className="vote-fold__count">{count}</span>
        <span className="vote-fold__chevron">{open ? '▲' : '▼'}</span>
      </button>
      {open && <div className="vote-fold__body">{children}</div>}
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

function buildBillSummary(node) {
  if (!node) return ''
  const summary = node.summary || node.data?.summary
  if (summary) return summary

  const parts = [
    node.title || node.data?.title || node.label || node.name,
    node.status || node.data?.status ? `Status: ${node.status || node.data?.status}` : '',
    node.policy_area || node.data?.policy_area ? `Policy area: ${node.policy_area || node.data?.policy_area}` : '',
  ].filter(Boolean)

  return parts.join('. ')
}
