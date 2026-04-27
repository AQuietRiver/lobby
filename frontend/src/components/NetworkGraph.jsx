import { useEffect, useMemo, useRef } from 'react'
import * as d3 from 'd3'

export const NODE_COLORS = {
  lobbyist:          '#ef4444',
  representative:    '#3b82f6',
  organization:      '#eab308',
  pac:               '#f97316',
  shell_corp:        '#6b7280',
  bill:              '#22c55e',
  report:            '#8b5cf6',
  disclosure:        '#14b8a6',
  foreign_principal: '#f43f5e',
  contract:          '#38bdf8',
}

const NODE_RADIUS = {
  lobbyist:          13,
  representative:    16,
  organization:      14,
  pac:               15,
  shell_corp:        11,
  bill:              11,
  report:            10,
  disclosure:        9,
  foreign_principal: 13,
  contract:          10,
}

const EDGE_COLORS = {
  DONATED_TO:      '#3b82f6',
  PAID_TO_LOBBY:   '#f59e0b',
  LOBBIED_FOR:     '#ef4444',
  INFLUENCES_BILL: '#22c55e',
  BACKS_BILL:      '#84cc16',
  TARGETS:         '#f97316',
  VOTED_ON:        '#22c55e',
  OWNS:            '#6b7280',
  AFFILIATED_WITH: '#9ca3af',
  FILED_BY:        '#f97316',
  HAS_DISCLOSURE:  '#14b8a6',
  HAS_REPORT:      '#8b5cf6',
  REPRESENTS:      '#f43f5e',
  WON_CONTRACT:    '#38bdf8',
}

// Max neighbors shown in ego-web mode — beyond this it becomes unreadable
const MAX_WEB_NODES = 28

// Node types grouped into layout rings (0 = inner, 2 = outer)
// Determines radial distance from center in pre-positioning
const NODE_RING = {
  pac:              0,
  organization:     1,
  lobbyist:         1,
  representative:   1,
  shell_corp:       1,
  bill:             2,
  disclosure:       2,
  contract:         2,
  foreign_principal:2,
  report:           2,
}

// Sector angle ranges by type (0–1, mapped to 0–2π)
// Arranges type groups into distinct angular wedges for visual clarity
const TYPE_SECTOR_START = {
  representative:   0.00,
  foreign_principal:0.18,
  bill:             0.28,
  disclosure:       0.48,
  contract:         0.60,
  report:           0.68,
  shell_corp:       0.72,
  organization:     0.80,
  pac:              0.88,
  lobbyist:         0.94,
}

// How wide each type's sector is
const TYPE_SECTOR_SPAN = {
  representative:   0.18,
  foreign_principal:0.10,
  bill:             0.20,
  disclosure:       0.12,
  contract:         0.12,
  report:           0.08,
  shell_corp:       0.08,
  organization:     0.14,
  pac:              0.10,
  lobbyist:         0.06,
}

const TRANSITION_MS = 380
const LABEL_HIDE_ZOOM = 0.50

export default function NetworkGraph({
  nodes = [],
  edges = [],
  filters = {},
  selectedNode = null,
  centerNodeId = null,
  onNodeClick,
  onNodeHover,
  highlightPath = [],
}) {
  const svgRef        = useRef(null)
  const simRef        = useRef(null)
  const graphRef      = useRef(null)
  const zoomRef       = useRef(d3.zoomIdentity)
  const resizeRef     = useRef(null)
  const userZoomedRef = useRef(false)
  const d3ZoomRef     = useRef(null)

  const { visibleNodes, visibleEdges } = useMemo(
    () => applyFilters(nodes, edges, filters),
    [nodes, edges, filters],
  )
  const highlightSet = useMemo(() => new Set(highlightPath), [highlightPath])

  useEffect(() => {
    if (!svgRef.current || !visibleNodes.length) return undefined

    userZoomedRef.current = false

    const svgEl = svgRef.current
    const svg   = d3.select(svgEl)
    svg.selectAll('*').remove()

    const W = svgEl.clientWidth  || 900
    const H = svgEl.clientHeight || 650
    const defs = svg.append('defs')

    // Drop shadow filter for center node
    const shadow = defs.append('filter').attr('id', 'center-shadow')
    shadow.append('feDropShadow')
      .attr('dx', 0).attr('dy', 0)
      .attr('stdDeviation', 10)
      .attr('flood-color', '#ffffff')
      .attr('flood-opacity', 0.25)

    Object.entries(EDGE_COLORS).forEach(([type, color]) => {
      defs.append('marker')
        .attr('id', `arrow-${type}`)
        .attr('viewBox', '0 -4 8 8')
        .attr('refX', 20)
        .attr('refY', 0)
        .attr('markerWidth', 5)
        .attr('markerHeight', 5)
        .attr('orient', 'auto')
        .append('path')
        .attr('d', 'M0,-4L8,0L0,4')
        .attr('fill', color)
        .attr('opacity', 0.65)
    })

    const root      = svg.append('g').attr('class', 'graph-root')
    graphRef.current = root
    const edgeGroup = root.append('g').attr('class', 'edges')
    const nodeGroup = root.append('g').attr('class', 'nodes')

    const isWeb = !!centerNodeId

    // ── Build sim data ───────────────────────────────────────────────────────
    let simNodes = visibleNodes.map(n => ({
      ...n,
      fx: n.id === centerNodeId ? W / 2 : undefined,
      fy: n.id === centerNodeId ? H / 2 : undefined,
    }))

    // Score each neighbor by total edge amount so we keep the most connected ones
    const nodeScore = new Map()
    visibleEdges.forEach(e => {
      const w = (e.amount || 0) + 1
      nodeScore.set(e.source, (nodeScore.get(e.source) || 0) + w)
      nodeScore.set(e.target, (nodeScore.get(e.target) || 0) + w)
    })

    // In web mode, cap neighbors so the graph stays readable
    if (isWeb && simNodes.length > MAX_WEB_NODES + 1) {
      const neighbors = simNodes
        .filter(n => n.id !== centerNodeId)
        .sort((a, b) => (nodeScore.get(b.id) || 0) - (nodeScore.get(a.id) || 0))
        .slice(0, MAX_WEB_NODES)
      const keepIds = new Set([centerNodeId, ...neighbors.map(n => n.id)])
      simNodes = simNodes.filter(n => keepIds.has(n.id))
    }

    const nodeById = new Map(simNodes.map(n => [n.id, n]))
    let simEdges = visibleEdges
      .map(e => ({
        ...e,
        source: nodeById.get(e.source) || e.source,
        target: nodeById.get(e.target) || e.target,
      }))
      .filter(e => e.source && e.target && typeof e.source === 'object' && typeof e.target === 'object')

    // ── Pre-position: type-grouped concentric rings ──────────────────────────
    if (isWeb) {
      // Group non-center nodes by type
      const byType = new Map()
      simNodes.forEach(n => {
        if (n.id === centerNodeId) return
        const list = byType.get(n.type) || []
        list.push(n)
        byType.set(n.type, list)
      })

      const minDim = Math.min(W, H)
      const RING_R = [minDim * 0.22, minDim * 0.34, minDim * 0.46]

      byType.forEach((typeNodes, type) => {
        const ring  = NODE_RING[type] ?? 1
        const r     = RING_R[ring]
        const start = (TYPE_SECTOR_START[type] ?? 0) * 2 * Math.PI
        const span  = (TYPE_SECTOR_SPAN[type]  ?? 0.1) * 2 * Math.PI
        typeNodes.forEach((n, i) => {
          const frac  = typeNodes.length > 1 ? i / (typeNodes.length - 1) : 0.5
          const angle = start + frac * span
          n.x = W / 2 + Math.cos(angle) * r
          n.y = H / 2 + Math.sin(angle) * r
        })
      })
    }

    // ── Annotate parallel edges for fanning ─────────────────────────────────
    const pairCounts = new Map()
    const pairIndex  = new Map()
    simEdges.forEach(e => {
      const key = [e.source.id, e.target.id].sort().join('§')
      pairCounts.set(key, (pairCounts.get(key) || 0) + 1)
    })
    const pairCursor = new Map()
    simEdges.forEach(e => {
      const key   = [e.source.id, e.target.id].sort().join('§')
      const count = pairCounts.get(key) || 1
      const idx   = pairCursor.get(key) || 0
      pairCursor.set(key, idx + 1)
      e._pairCount = count
      e._pairIndex = idx
    })

    // ── Simulation ───────────────────────────────────────────────────────────
    if (simRef.current) simRef.current.stop()

    const baseR    = (n) => NODE_RADIUS[n.type] || 12
    const linkDist = (e) => {
      if (!isWeb)  return 160
      const tSrc = e.source.type || ''
      const tTgt = e.target.type || ''
      if (tTgt === 'bill' || tSrc === 'bill')   return 340
      if (tTgt === 'disclosure' || tSrc === 'disclosure') return 320
      if (tTgt === 'contract'   || tSrc === 'contract')   return 310
      if (tTgt === 'report'     || tSrc === 'report')     return 300
      if (tTgt === 'representative' || tSrc === 'representative') return 300
      return 270
    }

    const sim = d3.forceSimulation(simNodes)
      .velocityDecay(0.38)
      .alphaDecay(0.018)           // run longer before cooling
      .force('link',
        d3.forceLink(simEdges)
          .id(n => n.id)
          .distance(linkDist)
          .strength(e => e.type === 'OWNS' ? 0.55 : 0.18),
      )
      .force('charge',
        d3.forceManyBody()
          .strength(isWeb ? -1600 : -440)
          .distanceMax(isWeb ? 900 : 600),
      )
      .force('center', d3.forceCenter(W / 2, H / 2).strength(0.05))
      .force('x', d3.forceX(W / 2).strength(isWeb ? 0.006 : 0.04))
      .force('y', d3.forceY(H / 2).strength(isWeb ? 0.006 : 0.04))
      .force('collision',
        d3.forceCollide()
          .radius(n => baseR(n) + (isWeb ? 52 : 22))
          .iterations(4),
      )

    simRef.current = sim

    // Auto-fit viewport after simulation settles (only if user hasn't manually panned/zoomed)
    if (isWeb) {
      sim.on('end', () => {
        if (!userZoomedRef.current && d3ZoomRef.current) {
          fitGraphToViewport(svg, d3ZoomRef.current, simNodes,
            svgEl.clientWidth || W, svgEl.clientHeight || H)
        }
      })
    }

    // ── Edges ────────────────────────────────────────────────────────────────
    const edgeSel = edgeGroup.selectAll('path')
      .data(simEdges, e => e.id)
      .join('path')
      .attr('fill', 'none')
      .attr('stroke', e => EDGE_COLORS[e.type] || '#4b5563')
      .attr('stroke-width', e => edgeWidth(e))
      .attr('stroke-opacity', 0)
      .attr('marker-end', e => `url(#arrow-${e.type})`)

    edgeSel.transition()
      .duration(TRANSITION_MS)
      .ease(d3.easeCubicInOut)
      .attr('stroke-opacity', e => edgeOpacity(e, highlightSet))

    edgeSel
      .on('mouseenter', function (event, e) {
        d3.select(this)
          .transition().duration(180).ease(d3.easeCubicInOut)
          .attr('stroke-opacity', 0.95)
          .attr('stroke-width', edgeWidth(e) * 1.9)
        showEdgeTooltip(event, e)
      })
      .on('mouseleave', function (_event, e) {
        d3.select(this)
          .transition().duration(180).ease(d3.easeCubicInOut)
          .attr('stroke-opacity', edgeOpacity(e, highlightSet))
          .attr('stroke-width', edgeWidth(e))
        hideTooltip()
      })

    // ── Nodes ────────────────────────────────────────────────────────────────
    const nodeSel = nodeGroup.selectAll('g.node')
      .data(simNodes, n => n.id)
      .join('g')
      .attr('class', 'node')
      .attr('cursor', 'grab')
      .attr('opacity', 0)
      .call(
        d3.drag()
          .on('start', (event, n) => {
            if (!event.active) sim.alphaTarget(0.15).restart()
            n.fx = n.x ; n.fy = n.y
          })
          .on('drag', (event, n) => {
            n.fx = event.x ; n.fy = event.y
          })
          .on('end', (event, n) => {
            if (!event.active) sim.alphaTarget(0)
            if (n.id !== centerNodeId) { n.fx = null ; n.fy = null }
          }),
      )

    nodeSel.transition().duration(TRANSITION_MS).ease(d3.easeCubicInOut).attr('opacity', 1)

    // Selection / highlight ring
    nodeSel.append('circle')
      .attr('class', 'node-glow')
      .attr('r', n => baseR(n) + 8)
      .attr('fill', 'none')
      .attr('stroke', n => {
        if (n.id === selectedNode)    return '#f8fafc'
        if (highlightSet.has(n.id))   return '#f59e0b'
        return 'none'
      })
      .attr('stroke-width', 2.5)
      .attr('stroke-opacity', 0.75)

    // Main node circle
    nodeSel.append('circle')
      .attr('class', 'node-body')
      .attr('r', 0)
      .attr('fill', n => NODE_COLORS[n.type] || '#6b7280')
      .attr('stroke', n => n.is_llc
        ? '#f8fafc'
        : (d3.color(NODE_COLORS[n.type] || '#6b7280')?.brighter(0.7) ?? '#fff'))
      .attr('stroke-width', n => n.id === centerNodeId ? 3 : (n.is_llc ? 2 : 1.5))
      .attr('stroke-dasharray', n => n.dark_money || n.is_llc || n.type === 'shell_corp' ? '5 3' : null)
      .attr('filter',  n => n.id === centerNodeId ? 'url(#center-shadow)' : null)
      .attr('opacity', n => !highlightSet.size || highlightSet.has(n.id) ? 1 : 0.22)
      .transition().duration(TRANSITION_MS).ease(d3.easeCubicInOut)
      .attr('r', n => n.id === centerNodeId ? (baseR(n) + 4) : baseR(n))

    // Dark money / shell corp outer ring
    nodeSel.filter(n => n.type === 'shell_corp' || n.is_llc || n.dark_money)
      .append('circle')
      .attr('class', 'shell-ring')
      .attr('r', n => baseR(n) + 7)
      .attr('fill', 'none')
      .attr('stroke', '#f59e0b')
      .attr('stroke-width', 1.5)
      .attr('stroke-dasharray', '4 3')
      .attr('opacity', 0.6)

    // $ badge on reps with disclosures
    nodeSel.filter(n => n.type === 'representative' && n.has_financial_disclosures)
      .append('text')
      .attr('x', 10).attr('y', -9)
      .attr('text-anchor', 'middle')
      .attr('font-size', 9)
      .attr('font-weight', 700)
      .attr('fill', '#f8fafc')
      .text('$')

    // Labels — background pill + text
    // We'll render label groups; position is updated on tick
    const labelGroups = nodeSel.append('g')
      .attr('class', 'node-label-g')
      .attr('pointer-events', 'none')

    labelGroups.append('rect')
      .attr('class', 'label-bg')
      .attr('rx', 4).attr('ry', 4)
      .attr('fill', '#0f172a')
      .attr('fill-opacity', 0.72)

    labelGroups.append('text')
      .attr('class', 'node-label')
      .attr('text-anchor', 'middle')
      .attr('font-size', 11)
      .attr('font-weight', 500)
      .attr('fill', '#e2e8f0')
      .attr('opacity', 0)
      .text(n => truncateLabel(n.label || n.name, 24))
      .transition().duration(TRANSITION_MS).ease(d3.easeCubicInOut).attr('opacity', 0.95)

    // ── Interaction ──────────────────────────────────────────────────────────
    nodeSel
      .on('click', (event, n) => { event.stopPropagation() ; onNodeClick?.(n) })
      .on('mouseenter', (event, n) => {
        onNodeHover?.(n)
        d3.select(event.currentTarget).select('.node-body')
          .transition().duration(180).ease(d3.easeCubicInOut)
          .attr('r', (n.id === centerNodeId ? baseR(n) + 4 : baseR(n)) * 1.15)
      })
      .on('mouseleave', (event, n) => {
        onNodeHover?.(null)
        d3.select(event.currentTarget).select('.node-body')
          .transition().duration(180).ease(d3.easeCubicInOut)
          .attr('r', n.id === centerNodeId ? baseR(n) + 4 : baseR(n))
      })

    // ── Zoom ─────────────────────────────────────────────────────────────────
    const zoom = d3.zoom()
      .scaleExtent([0.18, 4])
      .on('zoom', event => {
        if (event.sourceEvent) userZoomedRef.current = true
        zoomRef.current = event.transform
        root.attr('transform', event.transform)
        repositionLabels(nodeSel, event.transform.k, centerNodeId, W, H)
      })
    d3ZoomRef.current = zoom

    svg.call(zoom).on('dblclick.zoom', null)
    svg.on('click', () => onNodeClick?.(null))

    // ── Tick ─────────────────────────────────────────────────────────────────
    sim.on('tick', () => {
      edgeSel.attr('d', e => fanCurve(e))
      nodeSel.attr('transform', n => `translate(${n.x ?? 0},${n.y ?? 0})`)
      repositionLabels(nodeSel, zoomRef.current.k, centerNodeId, W, H)
    })

    // ── Resize ───────────────────────────────────────────────────────────────
    resizeRef.current?.disconnect()
    resizeRef.current = new ResizeObserver(([entry]) => {
      const nW = entry.contentRect.width
      const nH = entry.contentRect.height
      // Keep center node pinned to new center so it doesn't drift when panel opens/closes
      const centerNode = simNodes.find(n => n.id === centerNodeId)
      if (centerNode) { centerNode.fx = nW / 2; centerNode.fy = nH / 2 }
      userZoomedRef.current = false
      sim.force('center', d3.forceCenter(nW / 2, nH / 2).strength(0.05))
        .force('x', d3.forceX(nW / 2).strength(isWeb ? 0.006 : 0.04))
        .force('y', d3.forceY(nH / 2).strength(isWeb ? 0.006 : 0.04))
        .alpha(0.35).restart()
    })
    resizeRef.current.observe(svgEl)

    return () => { hideTooltip() ; sim.stop() ; resizeRef.current?.disconnect() }
  }, [visibleNodes, visibleEdges, selectedNode, centerNodeId, highlightSet, onNodeClick, onNodeHover])

  // Keep glow ring in sync with selection without restarting simulation
  useEffect(() => {
    if (!graphRef.current) return
    graphRef.current.selectAll('circle.node-glow').attr('stroke', function () {
      const d = d3.select(this.parentNode).datum()
      if (!d) return 'none'
      if (d.id === selectedNode)   return '#f8fafc'
      if (highlightSet.has(d.id))  return '#f59e0b'
      return 'none'
    })
  }, [selectedNode, highlightSet])

  return <svg ref={svgRef} style={{ width: '100%', height: '100%', display: 'block' }} />
}

// ─── Helpers ─────────────────────────────────────────────────────────────────

function applyFilters(nodes, edges, filters) {
  const { entityTypes = [], industries = [], parties = [], states = [], minAmount = null } = filters

  let filtered = nodes
  if (entityTypes.length) filtered = filtered.filter(n => entityTypes.includes(n.type))
  if (industries.length)  filtered = filtered.filter(n => !n.industry  || industries.includes(n.industry))
  if (parties.length)     filtered = filtered.filter(n => !n.party     || parties.includes(n.party))
  if (states.length)      filtered = filtered.filter(n => !n.state     || states.includes(n.state))

  const ids = new Set(filtered.map(n => n.id))
  let filteredEdges = edges.filter(e => ids.has(e.source) && ids.has(e.target))
  if (minAmount != null) filteredEdges = filteredEdges.filter(e => !e.amount || e.amount >= minAmount)

  return { visibleNodes: filtered, visibleEdges: filteredEdges }
}

function edgeWidth(e) {
  const base = Math.max(1.0, Math.min(3.5, Math.log10((e.amount || 0) + 1) * 0.55))
  return base
}

function edgeOpacity(e, highlightSet) {
  if (!highlightSet.size) return 0.30
  return highlightSet.has(e.source?.id) && highlightSet.has(e.target?.id) ? 0.90 : 0.07
}

/**
 * Curved path with fan offset for parallel edges.
 * Parallel edges between the same two nodes spread out perpendicularly.
 */
function fanCurve(e) {
  const sx = e.source.x ?? 0 ; const sy = e.source.y ?? 0
  const tx = e.target.x ?? 0 ; const ty = e.target.y ?? 0
  const dx = tx - sx ; const dy = ty - sy
  const dist = Math.hypot(dx, dy) || 1

  // Base curvature — more pronounced than before
  const baseCurve = Math.min(80, dist * 0.28)

  // Fan offset: parallel edges between same pair spread symmetrically
  const count  = e._pairCount || 1
  const idx    = e._pairIndex || 0
  const spread = (idx - (count - 1) / 2) * 28
  const totalOffset = baseCurve + spread

  // Perpendicular direction
  const nx = -dy / dist
  const ny =  dx / dist

  // Control point at midpoint, offset perpendicularly
  const mx = (sx + tx) / 2 + nx * totalOffset
  const my = (sy + ty) / 2 + ny * totalOffset

  return `M${sx},${sy} Q${mx},${my} ${tx},${ty}`
}

/**
 * Place labels on the outside of each node relative to the graph center.
 * This keeps labels from overlapping edges/other nodes in the interior.
 */
function repositionLabels(nodeSel, zoom, centerNodeId, W, H) {
  if (zoom < LABEL_HIDE_ZOOM) {
    nodeSel.selectAll('.node-label-g').attr('display', 'none')
    return
  }

  const fs    = Math.max(10, Math.min(14, 11 / zoom + 3))
  const pad   = 4
  const charW = fs * 0.58
  const lineH = fs + 4

  nodeSel.selectAll('.node-label-g').attr('display', null)

  nodeSel.each(function (n) {
    if (!n.x || !n.y) return
    const g = d3.select(this).select('.node-label-g')

    // Angle from center → determine if label goes above or below
    const angle    = Math.atan2((n.y || 0) - H / 2, (n.x || 0) - W / 2)
    const below    = Math.abs(angle) > Math.PI / 2  // left half → put label on left side
    const r        = NODE_RADIUS[n.type] || 12
    const labelOff = n.id === centerNodeId ? -(r + 16) : (below ? (r + 18) : -(r + 14))

    const text = g.select('text.node-label')
      .attr('font-size', `${fs}px`)
      .attr('dy', n.id === centerNodeId ? -(r + 14) : labelOff)

    const label  = (n.label || n.name || '')
    const shown  = truncateLabel(label, 24)
    const tw     = shown.length * charW + pad * 2

    g.select('rect.label-bg')
      .attr('x', -tw / 2)
      .attr('y', (n.id === centerNodeId ? -(r + 14) : labelOff) - lineH + 2)
      .attr('width', tw)
      .attr('height', lineH + 2)
  })
}

function showEdgeTooltip(event, e) {
  let tip = document.getElementById('lt-tooltip')
  if (!tip) {
    tip = document.createElement('div')
    tip.id = 'lt-tooltip'
    tip.style.cssText = `
      position:fixed;pointer-events:none;background:#111827;
      border:1px solid #334155;border-radius:10px;padding:10px 14px;
      font-size:12px;color:#e2e8f0;z-index:1000;max-width:260px;
      box-shadow:0 16px 40px rgba(15,23,42,.45);line-height:1.55;
    `
    document.body.appendChild(tip)
  }
  const lines = [`<b style="font-size:13px">${e.type.replace(/_/g, ' ')}</b>`]
  if (e.amount)     lines.push(`Amount: $${Number(e.amount).toLocaleString()}`)
  if (e.date)       lines.push(`Date: ${e.date}`)
  if (e.issue_area) lines.push(`Issue: ${e.issue_area}`)
  if (e.position)   lines.push(`Vote: ${e.position}`)
  if (e.provenance) lines.push(`<span style="color:#94a3b8">via: ${e.provenance.replace(/_/g,' ')}</span>`)
  if (e.description) lines.push(e.description.slice(0, 100))
  tip.innerHTML = lines.join('<br/>')
  tip.style.left = `${event.clientX + 16}px`
  tip.style.top  = `${event.clientY - 12}px`
  tip.style.display = 'block'
}

function hideTooltip() {
  const tip = document.getElementById('lt-tooltip')
  if (tip) tip.style.display = 'none'
}

function truncateLabel(v, max) {
  if (!v) return ''
  return v.length > max ? `${v.slice(0, max - 1)}…` : v
}

function fitGraphToViewport(svg, zoom, nodes, W, H) {
  const valid = nodes.filter(n => n.x != null && n.y != null)
  if (!valid.length) return
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity
  valid.forEach(n => {
    const r = NODE_RADIUS[n.type] || 12
    minX = Math.min(minX, n.x - r); maxX = Math.max(maxX, n.x + r)
    minY = Math.min(minY, n.y - r); maxY = Math.max(maxY, n.y + r)
  })
  const pad   = 80
  const gW    = maxX - minX + pad * 2
  const gH    = maxY - minY + pad * 2
  const scale = Math.min(W / gW, H / gH, 1.1)
  const tx    = W / 2 - ((minX + maxX) / 2) * scale
  const ty    = H / 2 - ((minY + maxY) / 2) * scale
  svg.transition().duration(520).ease(d3.easeCubicOut)
    .call(zoom.transform, d3.zoomIdentity.translate(tx, ty).scale(scale))
}
