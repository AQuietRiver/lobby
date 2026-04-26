import { useMemo } from 'react'

// Edge weights used to compute composite influence scores
const EDGE_WEIGHT = {
  DONATED_TO:    3,
  PAID_TO_LOBBY: 3,
  WON_CONTRACT:  3,
  LOBBIED_FOR:   2,
  INFLUENCES_BILL: 2,
  TARGETS:       2,
  REPRESENTS:    2,
  BACKS_BILL:    1,
  VOTED_FOR:     1,
  VOTED_AGAINST: 1,
}

const BILL_ACTIVITY_TYPES = new Set([
  'INFLUENCES_BILL', 'BACKS_BILL', 'LOBBIED_FOR', 'VOTED_FOR', 'VOTED_AGAINST', 'ABSTAINED',
])

function fmtMoney(n) {
  if (!n || n < 1) return null
  if (n >= 1_000_000_000) return `$${(n / 1_000_000_000).toFixed(1)}B`
  if (n >= 1_000_000)     return `$${(n / 1_000_000).toFixed(1)}M`
  if (n >= 1_000)         return `$${(n / 1_000).toFixed(0)}K`
  return `$${Math.round(n).toLocaleString()}`
}

function pct(score) {
  return `${Math.round(score * 100)}%`
}

function isPlaceholder(node) {
  const label = (node?.label || node?.name || '').trim().toUpperCase()
  return !label || label === 'NONE'
}

function shortName(node) {
  if (!node) return ''
  const name = node.label || node.name || node.id || ''
  return name.length > 32 ? name.slice(0, 30) + '…' : name
}

function repMeta(node) {
  if (!node) return ''
  const parts = []
  if (node.party) parts.push(node.party)
  if (node.state) parts.push(node.state)
  if (node.chamber) parts.push(node.chamber)
  return parts.join('-')
}

// ── Single-pass stats computation ─────────────────────────────────────────────
function computeSpotlights(nodes, edges) {
  if (!nodes.length || !edges.length) return null
  try {

  const nodeMap = new Map(nodes.map(n => [n.id, n]))

  // Accumulators
  const moneyOut     = new Map()
  const moneyIn      = new Map()
  const edgeW        = new Map()
  const latestTs     = new Map()
  const pacMoneyIn   = new Map()
  const lobbyTargets = new Map() // rep id → { count, amount }
  const billActivity = new Map() // bill id → { count, money }
  const lobbySpend   = new Map() // org id → total PAID_TO_LOBBY
  const contractWon  = new Map() // org id → total WON_CONTRACT
  const foreignCount = new Map() // lobbyist id → foreign principal count

  for (const e of edges) {
    const amount = Number(e.amount || 0)
    const ts = Date.parse(e.date || e.filing_date || '') || 0
    const w = EDGE_WEIGHT[e.type] || 1

    // Source
    moneyOut.set(e.source, (moneyOut.get(e.source) || 0) + amount)
    edgeW.set(e.source,    (edgeW.get(e.source)    || 0) + w)
    if (ts > (latestTs.get(e.source) || 0)) latestTs.set(e.source, ts)

    // Target
    moneyIn.set(e.target, (moneyIn.get(e.target) || 0) + amount)
    edgeW.set(e.target,   (edgeW.get(e.target)   || 0) + w)
    if (ts > (latestTs.get(e.target) || 0)) latestTs.set(e.target, ts)

    // PAC → rep donations
    if (e.type === 'DONATED_TO') {
      const src = nodeMap.get(e.source)
      if (src?.type === 'pac') {
        pacMoneyIn.set(e.target, (pacMoneyIn.get(e.target) || 0) + amount)
      }
    }

    // Lobbying targeted at reps
    if (e.type === 'TARGETS') {
      const tgt = nodeMap.get(e.target)
      if (tgt?.type === 'representative') {
        const cur = lobbyTargets.get(e.target) || { count: 0, amount: 0 }
        lobbyTargets.set(e.target, { count: cur.count + 1, amount: cur.amount + amount })
      }
    }

    // Bill activity
    if (BILL_ACTIVITY_TYPES.has(e.type)) {
      const tgt = nodeMap.get(e.target)
      if (tgt?.type === 'bill') {
        const cur = billActivity.get(e.target) || { count: 0, money: 0 }
        billActivity.set(e.target, { count: cur.count + 1, money: cur.money + amount })
      }
    }

    // Lobbying ROI
    if (e.type === 'PAID_TO_LOBBY') lobbySpend.set(e.source, (lobbySpend.get(e.source) || 0) + amount)
    if (e.type === 'WON_CONTRACT')   contractWon.set(e.source,  (contractWon.get(e.source)  || 0) + amount)

    // Foreign principals
    if (e.type === 'REPRESENTS') {
      foreignCount.set(e.source, (foreignCount.get(e.source) || 0) + 1)
    }
  }

  const maxMoney = Math.max(...moneyOut.values(), 1)
  const maxEdgeW = Math.max(...edgeW.values(), 1)
  const tsList   = [...latestTs.values()].filter(Boolean)
  const maxTs    = Math.max(...tsList, 1)
  const minTs    = Math.min(...tsList, maxTs)
  const tsRange  = maxTs - minTs || 1

  // ── 1. Biggest Influencer ─────────────────────────────────────────────────
  const INFLUENCER_TYPES = new Set(['organization', 'shell_corp', 'pac', 'lobbyist'])
  let biggestInfluencer = null, biggestScore = -1
  for (const node of nodes) {
    if (!INFLUENCER_TYPES.has(node.type)) continue
    if (isPlaceholder(node)) continue
    const m  = moneyOut.get(node.id) || 0
    const ew = edgeW.get(node.id)    || 0
    const ts = latestTs.get(node.id) || 0
    const score = (Math.log1p(m) / Math.log1p(maxMoney)) * 50
      + (ew / maxEdgeW) * 30
      + (ts > minTs ? ((ts - minTs) / tsRange) * 20 : 0)
    if (score > biggestScore) { biggestScore = score; biggestInfluencer = { node, money: m, score } }
  }

  // ── 2. Rep with most PAC money received ───────────────────────────────────
  let topPacRep = null, topPacAmt = 0
  for (const node of nodes) {
    if (node.type !== 'representative') continue
    if (isPlaceholder(node)) continue
    const amt = pacMoneyIn.get(node.id) || 0
    if (amt > topPacAmt) { topPacAmt = amt; topPacRep = { node, amount: amt } }
  }

  // ── 3. Most targeted rep by lobbyists ─────────────────────────────────────
  let mostLobbied = null, mostLobbiedScore = -1
  for (const [id, stats] of lobbyTargets) {
    const node = nodeMap.get(id)
    if (!node || isPlaceholder(node)) continue
    const score = stats.count * 1000 + stats.amount
    if (score > mostLobbiedScore) { mostLobbiedScore = score; mostLobbied = { node, ...stats } }
  }

  // ── 4. Dark money entity ──────────────────────────────────────────────────
  let darkMoney = null, darkScore = -1
  for (const node of nodes) {
    if (!['organization', 'shell_corp', 'pac'].includes(node.type)) continue
    if (isPlaceholder(node)) continue
    const disclosure = node.disclosure_score ?? 1
    if (disclosure > 0.45) continue
    const m = (moneyOut.get(node.id) || 0) + (moneyIn.get(node.id) || 0)
    const score = Math.log1p(m) * (1 - disclosure)
    if (score > darkScore) { darkScore = score; darkMoney = { node, money: m, disclosure } }
  }

  // ── 5. Top 5 active bills ─────────────────────────────────────────────────
  const topBills = [...billActivity.entries()]
    .map(([id, stats]) => ({ node: nodeMap.get(id), ...stats }))
    .filter(b => b.node)
    .sort((a, b) => b.count - a.count || b.money - a.money)
    .slice(0, 5)

  // ── 6. Lobbying ROI chain ─────────────────────────────────────────────────
  let roiEntity = null, bestRatio = 0
  for (const [id, spend] of lobbySpend) {
    const won = contractWon.get(id) || 0
    if (!won || spend < 50_000) continue
    const ratio = won / spend
    if (ratio > bestRatio) { bestRatio = ratio; roiEntity = { node: nodeMap.get(id), spend, won, ratio } }
  }
  if (roiEntity && (!roiEntity.node || isPlaceholder(roiEntity.node))) roiEntity = null

  // ── 7. Foreign influence ──────────────────────────────────────────────────
  let foreignEntity = null, bestForeignScore = -1
  for (const [id, count] of foreignCount) {
    const node = nodeMap.get(id)
    if (!node || isPlaceholder(node)) continue
    const spend = moneyOut.get(id) || 0
    const score = count * 10 + Math.log1p(spend)
    if (score > bestForeignScore) { bestForeignScore = score; foreignEntity = { node, count, spend } }
  }

    return { biggestInfluencer, topPacRep, mostLobbied, darkMoney, topBills, roiEntity, foreignEntity }
  } catch (err) {
    console.warn('[SpotlightBar] computation error:', err)
    return null
  }
}

// ── Card components ────────────────────────────────────────────────────────────
function SpotCard({ color, icon, eyebrow, headline, name, meta, cta = 'Open →', onClick, disabled }) {
  return (
    <button
      className={`spotlight-card${disabled ? ' spotlight-card--empty' : ''}`}
      style={{ '--spot-color': color }}
      onClick={disabled ? undefined : onClick}
      disabled={disabled}
    >
      <div className="spotlight-card__top">
        <span className="spotlight-card__icon">{icon}</span>
        <span className="spotlight-card__eyebrow">{eyebrow}</span>
      </div>
      <div className="spotlight-card__headline">{headline || '—'}</div>
      <div className="spotlight-card__name">{name || 'No data loaded'}</div>
      {meta && <div className="spotlight-card__meta">{meta}</div>}
      {!disabled && <div className="spotlight-card__cta">{cta}</div>}
    </button>
  )
}

function BillsCard({ bills, onClick, disabled }) {
  return (
    <button
      className={`spotlight-card spotlight-card--bills${disabled ? ' spotlight-card--empty' : ''}`}
      style={{ '--spot-color': '#22c55e' }}
      onClick={disabled ? undefined : onClick}
      disabled={disabled}
    >
      <div className="spotlight-card__top">
        <span className="spotlight-card__icon">B</span>
        <span className="spotlight-card__eyebrow">Top Active Bills</span>
      </div>
      {disabled || !bills?.length ? (
        <div className="spotlight-card__name">No data loaded</div>
      ) : (
        <ol className="spotlight-bills-list">
          {bills.map((b, i) => (
            <li key={b.node.id} className="spotlight-bill-row">
              <span className="spotlight-bill-num">{b.node.label || b.node.name}</span>
              <span className="spotlight-bill-count">{b.count} linked</span>
            </li>
          ))}
        </ol>
      )}
      {!disabled && <div className="spotlight-card__cta">View influence map →</div>}
    </button>
  )
}

// ── Main export ───────────────────────────────────────────────────────────────
export default function SpotlightBar({ nodes, edges, onJumpToNode, onSpotlightBills, loading }) {
  const spots = useMemo(() => computeSpotlights(nodes, edges), [nodes, edges])

  const empty = !spots || loading

  return (
    <section className="spotlight-bar">
      <div className="spotlight-bar__header">
        <span className="spotlight-bar__title">Spotlight</span>
        {!loading && nodes.length > 0 && (
          <span className="spotlight-bar__sub">
            {nodes.length.toLocaleString()} entities · {edges.length.toLocaleString()} connections loaded
          </span>
        )}
      </div>

      <div className="spotlight-cards">

        {/* Biggest Influencer */}
        <SpotCard
          color="#f59e0b"
          icon="◈"
          eyebrow="Biggest Influencer"
          headline={empty ? null : fmtMoney(spots.biggestInfluencer?.money)}
          name={empty ? null : shortName(spots.biggestInfluencer?.node || {})}
          meta={empty ? null : spots.biggestInfluencer?.node?.type?.replace('_', ' ')}
          onClick={() => onJumpToNode?.(spots.biggestInfluencer?.node)}
          disabled={empty || !spots.biggestInfluencer}
        />

        {/* Top PAC recipient */}
        <SpotCard
          color="#3b82f6"
          icon="$"
          eyebrow="Most PAC Money Received"
          headline={empty ? null : fmtMoney(spots.topPacRep?.amount)}
          name={empty ? null : shortName(spots.topPacRep?.node || {})}
          meta={empty ? null : repMeta(spots.topPacRep?.node || {})}
          onClick={() => onJumpToNode?.(spots.topPacRep?.node)}
          disabled={empty || !spots.topPacRep}
        />

        {/* Most lobbied rep */}
        <SpotCard
          color="#ef4444"
          icon="⚖"
          eyebrow="Most Targeted by Lobbyists"
          headline={empty ? null : (spots.mostLobbied ? `${spots.mostLobbied.count} firms` : null)}
          name={empty ? null : shortName(spots.mostLobbied?.node || {})}
          meta={empty ? null : repMeta(spots.mostLobbied?.node || {})}
          onClick={() => onJumpToNode?.(spots.mostLobbied?.node)}
          disabled={empty || !spots.mostLobbied}
        />

        {/* Dark money */}
        <SpotCard
          color="#f43f5e"
          icon="◎"
          eyebrow="Dark Money Trail"
          headline={empty ? null : fmtMoney(spots.darkMoney?.money)}
          name={empty ? null : shortName(spots.darkMoney?.node || {})}
          meta={
            empty || !spots.darkMoney ? null
            : `${pct(spots.darkMoney.disclosure)} disclosed · ${spots.darkMoney.node.type?.replace('_', ' ')}`
          }
          onClick={() => onJumpToNode?.(spots.darkMoney?.node)}
          disabled={empty || !spots.darkMoney}
        />

        {/* Top active bills */}
        <BillsCard
          bills={empty ? null : spots.topBills}
          onClick={() => onSpotlightBills?.(spots.topBills?.map(b => b.node.id))}
          disabled={empty || !spots.topBills?.length}
        />

        {/* Lobbying ROI — only show if contract data exists */}
        {(!empty && spots.roiEntity) && (
          <SpotCard
            color="#38bdf8"
            icon="↻"
            eyebrow="Lobbying ROI Loop"
            headline={fmtMoney(spots.roiEntity.won)}
            name={shortName(spots.roiEntity.node)}
            meta={`Spent ${fmtMoney(spots.roiEntity.spend)} lobbying → won contracts`}
            cta="Follow the money →"
            onClick={() => onJumpToNode?.(spots.roiEntity.node)}
          />
        )}

        {/* Foreign influence — only show if FARA data exists */}
        {(!empty && spots.foreignEntity) && (
          <SpotCard
            color="#f43f5e"
            icon="⚑"
            eyebrow="Foreign Influence"
            headline={`${spots.foreignEntity.count} principal${spots.foreignEntity.count !== 1 ? 's' : ''}`}
            name={shortName(spots.foreignEntity.node)}
            meta={spots.foreignEntity.spend > 0 ? `${fmtMoney(spots.foreignEntity.spend)} in lobbying` : 'FARA registered'}
            cta="See foreign ties →"
            onClick={() => onJumpToNode?.(spots.foreignEntity.node)}
          />
        )}

      </div>
    </section>
  )
}
