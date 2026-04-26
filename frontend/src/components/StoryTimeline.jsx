import { useMemo, useState } from 'react'

const EDGE_ICON = {
  DONATED_TO:      { symbol: '$',  color: '#f59e0b', label: 'Donation' },
  PAID_TO_LOBBY:   { symbol: '$',  color: '#f59e0b', label: 'Lobbying payment' },
  VOTED_FOR:       { symbol: '✓',  color: '#22c55e', label: 'Voted for' },
  VOTED_AGAINST:   { symbol: '✗',  color: '#ef4444', label: 'Voted against' },
  ABSTAINED:       { symbol: '–',  color: '#6b7280', label: 'Abstained' },
  LOBBIED_FOR:     { symbol: '⚖',  color: '#f87171', label: 'Lobbied for' },
  INFLUENCES_BILL: { symbol: '⬡',  color: '#4ade80', label: 'Influences bill' },
  BACKS_BILL:      { symbol: '⬡',  color: '#84cc16', label: 'Backs bill' },
  OWNS:            { symbol: '⊃',  color: '#94a3b8', label: 'Owns' },
  AFFILIATED_WITH: { symbol: '⊃',  color: '#64748b', label: 'Affiliated with' },
  FILED_BY:        { symbol: '📋', color: '#fb923c', label: 'Filed by' },
  HAS_DISCLOSURE:  { symbol: '§',  color: '#2dd4bf', label: 'Disclosure' },
  HAS_REPORT:      { symbol: '§',  color: '#a78bfa', label: 'Report' },
  REPRESENTS:      { symbol: '⚑',  color: '#f43f5e', label: 'Represents (foreign)' },
  WON_CONTRACT:    { symbol: '⬛',  color: '#38bdf8', label: 'Won contract' },
  TARGETS:         { symbol: '→',  color: '#a78bfa', label: 'Targets' },
}

function parseDate(edge) {
  const raw = edge.date || edge.filing_date || edge.vote_date || edge.data?.date || edge.data?.filing_date
  if (!raw) return null
  const s = String(raw).trim()
  // FEC compact MMDDYYYY format e.g. "10152025"
  if (/^\d{8}$/.test(s)) {
    const d = new Date(`${s.slice(4)}-${s.slice(0, 2)}-${s.slice(2, 4)}`)
    return isNaN(d.getTime()) ? null : d
  }
  const d = new Date(s)
  return isNaN(d.getTime()) ? null : d
}

function fmtDate(d) {
  if (!d) return null
  return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })
}

function fmtMoney(n) {
  if (!n) return null
  return `$${Number(n).toLocaleString('en-US', { maximumFractionDigits: 0 })}`
}

const MONEY_EDGE_TYPES = new Set(['DONATED_TO', 'PAID_TO_LOBBY', 'LOBBIED_FOR', 'WON_CONTRACT'])

function buildEvents(connections, node) {
  const events = []

  connections.donors.forEach(({ edge, donor }) => {
    const d = parseDate(edge)
    const amt = edge.amount || edge.data?.amount || null
    const txCount = edge.purpose
      ? edge.purpose.split(',').filter(s => s.trim()).length
      : null
    events.push({
      key: `donor-${edge.id || donor.id}`,
      date: d,
      dateSort: d ? d.getTime() : -Infinity,
      edgeType: 'DONATED_TO',
      label: donor.label || donor.name || donor.id,
      subLabel: donor.type || '',
      amount: amt,
      relatedNode: donor,
      details: [
        amt    ? `Total disbursed: ${fmtMoney(amt)}` : null,
        d      ? `Most recent: ${fmtDate(d)}` : null,
        txCount > 1 ? `${txCount} FEC transactions on record` : null,
        edge.cycle ? `Cycle: ${edge.cycle}` : null,
        edge.fec_transaction_id ? `FEC ID: ${edge.fec_transaction_id}` : null,
        edge.description || null,
      ].filter(Boolean),
    })
  })

  connections.recipients.forEach(({ edge, recipient }) => {
    const d = parseDate(edge)
    events.push({
      key: `recip-${edge.id || recipient.id}`,
      date: d,
      dateSort: d ? d.getTime() : -Infinity,
      edgeType: 'DONATED_TO',
      label: recipient.label || recipient.name || recipient.id,
      subLabel: `→ disbursed to ${recipient.type || 'entity'}`,
      amount: edge.amount || null,
      relatedNode: recipient,
      details: [edge.description || null].filter(Boolean),
    })
  })

  connections.votes.forEach(({ edge, bill, stance }) => {
    const d = parseDate(edge)
    events.push({
      key: `vote-${edge.id || bill.id}`,
      date: d,
      dateSort: d ? d.getTime() : -Infinity,
      edgeType: stance,
      label: bill.label || bill.name || bill.id,
      subLabel: bill.policy_area || bill.data?.policy_area || '',
      amount: null,
      relatedNode: bill,
      details: [
        edge.congress_roll_id ? `Roll: ${edge.congress_roll_id}` : null,
      ].filter(Boolean),
    })
  })

  connections.bills.forEach(({ edge, bill }) => {
    const d = parseDate(edge)
    events.push({
      key: `bill-${edge.id || bill.id}`,
      date: d,
      dateSort: d ? d.getTime() : -Infinity,
      edgeType: edge.type || 'INFLUENCES_BILL',
      label: bill.label || bill.name || bill.id,
      subLabel: [edge.issue_area, bill.policy_area].filter(Boolean).join(' · '),
      amount: edge.amount || null,
      relatedNode: bill,
      details: [
        edge.confidence ? `Confidence: ${(edge.confidence * 100).toFixed(0)}%` : null,
      ].filter(Boolean),
    })
  })

  connections.lobbyists.forEach(({ edge, other }) => {
    const d = parseDate(edge)
    events.push({
      key: `lobby-${edge.id || other.id}`,
      date: d,
      dateSort: d ? d.getTime() : -Infinity,
      edgeType: edge.type || 'LOBBIED_FOR',
      label: other.label || other.name || other.id,
      subLabel: edge.issue_area || other.type || '',
      amount: edge.amount || edge.data?.amount || null,
      relatedNode: other,
      details: [edge.description || null].filter(Boolean),
    })
  })

  ;(connections.contracts || []).forEach(({ edge, contract }) => {
    const d = parseDate(edge) || (contract.start_date ? new Date(contract.start_date) : null)
    events.push({
      key: `contract-${edge.id || contract.id}`,
      date: d,
      dateSort: d ? d.getTime() : -Infinity,
      edgeType: 'WON_CONTRACT',
      label: contract.agency || contract.label || contract.id,
      subLabel: [
        contract.naics_description || contract.award_category,
        contract.description ? contract.description.slice(0, 80) : null,
      ].filter(Boolean).join(' · '),
      amount: edge.amount || contract.amount || null,
      relatedNode: contract,
      details: [
        contract.award_id ? `Award: ${contract.award_id}` : null,
        contract.sub_agency || null,
        contract.funding_agency ? `Funding: ${contract.funding_agency}` : null,
        contract.place_of_performance ? `Performance: ${contract.place_of_performance}` : null,
        contract.naics_code ? `NAICS ${contract.naics_code}` : null,
        contract.psc_code ? `PSC ${contract.psc_code}` : null,
        contract.end_date ? `Ends: ${contract.end_date}` : null,
      ].filter(Boolean),
    })
  })

  ;(connections.foreign || []).forEach(({ edge, principal }) => {
    const d = parseDate(edge) || (edge.registration_date ? new Date(edge.registration_date) : null)
    events.push({
      key: `foreign-${edge.id || principal.id}`,
      date: d,
      dateSort: d ? d.getTime() : -Infinity,
      edgeType: 'REPRESENTS',
      label: principal.label || principal.name || principal.id,
      subLabel: [principal.country, principal.entity_type].filter(Boolean).join(' · '),
      amount: null,
      relatedNode: principal,
      details: [
        edge.registration_date ? `Registered: ${edge.registration_date}` : null,
      ].filter(Boolean),
    })
  })

  connections.related.forEach(({ edge, other }) => {
    const d = parseDate(edge)
    events.push({
      key: `rel-${edge.id || other.id}`,
      date: d,
      dateSort: d ? d.getTime() : -Infinity,
      edgeType: edge.type || 'AFFILIATED_WITH',
      label: other.label || other.name || other.id,
      subLabel: edge.type?.replaceAll('_', ' ') || other.type || '',
      amount: null,
      relatedNode: other,
      details: [],
    })
  })

  // Narrative influence links (donor → via org → bill)
  if (node?.type === 'representative') {
    connections.influenceLinks.forEach((item) => {
      const d = parseDate(item.donationEdge)
      events.push({
        key: `inf-${item.donor.id}-${item.bill.id}`,
        date: d,
        dateSort: d ? d.getTime() - 1 : -Infinity, // sort just before the donation
        edgeType: 'INFLUENCES_BILL',
        label: item.bill.label || item.bill.name || item.bill.id,
        subLabel: [
          `via ${item.via || item.donor.label || item.donor.name}`,
          item.billEdge.issue_area || item.bill.policy_area || '',
        ].filter(Boolean).join(' · '),
        amount: item.donationEdge.amount || item.donationEdge.data?.amount || null,
        relatedNode: item.bill,
        details: [
          item.billEdge.confidence ? `Confidence: ${(item.billEdge.confidence * 100).toFixed(0)}%` : null,
          `Donor: ${item.donor.label || item.donor.name}`,
        ].filter(Boolean),
        narrativeDonorId: item.donor.id,
      })
    })
  }

  // Sort: dated events newest-first, then undated
  const dated = events.filter((e) => e.date !== null).sort((a, b) => b.dateSort - a.dateSort)
  const undated = events.filter((e) => e.date === null)
  return [...dated, ...undated]
}

// A connector row shown between two consecutive events when a donation
// precedes a bill influence from the same donor
function narrativeConnector(prev, curr) {
  if (!prev || !curr) return null
  const prevIsMoney = prev.edgeType === 'DONATED_TO' || prev.edgeType === 'PAID_TO_LOBBY'
  const currIsBill = curr.edgeType === 'INFLUENCES_BILL' || curr.edgeType === 'BACKS_BILL'
  if (prevIsMoney && currIsBill && curr.narrativeDonorId) {
    return `${prev.label} donated → influenced ${curr.label}`
  }
  return null
}

export default function StoryTimeline({ connections, node, onNavigateTo }) {
  const [expanded, setExpanded] = useState({})
  const events = useMemo(() => buildEvents(connections, node), [connections, node])

  if (!events.length) {
    return <div className="story-timeline-empty">No connections loaded for this node.</div>
  }

  return (
    <div className="story-timeline">
      {events.map((event, idx) => {
        const prev = idx > 0 ? events[idx - 1] : null
        const connector = narrativeConnector(prev, event)
        const icon = EDGE_ICON[event.edgeType] || { symbol: '·', color: '#7990b1', label: event.edgeType }
        const isExpanded = !!expanded[event.key]
        const hasDetails = event.details?.length > 0

        const isMoney = MONEY_EDGE_TYPES.has(event.edgeType)
        const formattedAmount = event.amount ? fmtMoney(event.amount) : null

        return (
          <div key={event.key}>
            {connector && (
              <div className="story-connector">
                <span className="story-connector__arrow">↳</span>
                <span>{connector}</span>
              </div>
            )}
            <button
              className={`story-event${isExpanded ? ' is-expanded' : ''}${isMoney && formattedAmount ? ' story-event--money' : ''}`}
              onClick={() => {
                if (hasDetails) setExpanded((s) => ({ ...s, [event.key]: !s[event.key] }))
                else if (event.relatedNode) onNavigateTo?.(event.relatedNode)
              }}
            >
              <div className="story-event__date">{fmtDate(event.date) || <span className="story-event__no-date">—</span>}</div>
              <span
                className="story-event__icon"
                style={{ color: icon.color, borderColor: `${icon.color}44`, background: `${icon.color}18` }}
                title={icon.label}
              >
                {icon.symbol}
              </span>
              <div className="story-event__body">
                <span className="story-event__label">{event.label}</span>
                {event.subLabel && <span className="story-event__sub">{event.subLabel}</span>}
                {isMoney && formattedAmount && (
                  <span className="story-event__money-amount" style={{ color: icon.color }}>
                    {formattedAmount}
                  </span>
                )}
                {isExpanded && hasDetails && (
                  <ul className="story-event__details">
                    {event.details.map((d, i) => <li key={i}>{d}</li>)}
                    {event.relatedNode && (
                      <li>
                        <button
                          className="story-event__nav"
                          onClick={(e) => { e.stopPropagation(); onNavigateTo?.(event.relatedNode) }}
                        >
                          Open {event.relatedNode.type || 'node'} →
                        </button>
                      </li>
                    )}
                  </ul>
                )}
              </div>
              {!isMoney && formattedAmount && (
                <span
                  className="story-event__amount"
                  style={{ color: icon.color, borderColor: `${icon.color}44`, background: `${icon.color}18` }}
                >
                  {formattedAmount}
                </span>
              )}
            </button>
          </div>
        )
      })}
    </div>
  )
}
