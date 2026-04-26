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
  lobbyist:          14,
  representative:    18,
  organization:      15,
  pac:               16,
  shell_corp:        12,
  bill:              12,
  report:            11,
  disclosure:        10,
  foreign_principal: 14,
  contract:          11,
}

const EDGE_COLORS = {
  DONATED_TO: '#3b82f6',
  PAID_TO_LOBBY: '#f59e0b',
  LOBBIED_FOR: '#ef4444',
  INFLUENCES_BILL: '#22c55e',
  BACKS_BILL: '#84cc16',
  TARGETS:     '#f97316',
  VOTED_ON: '#22c55e',
  OWNS: '#6b7280',
  AFFILIATED_WITH: '#9ca3af',
  FILED_BY: '#f97316',
  HAS_DISCLOSURE: '#14b8a6',
  HAS_REPORT:     '#8b5cf6',
  REPRESENTS:     '#f43f5e',
  WON_CONTRACT:   '#38bdf8',
}

const TRANSITION_MS = 420
const LABEL_HIDE_ZOOM = 0.55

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
  const svgRef = useRef(null)
  const simRef = useRef(null)
  const graphRef = useRef(null)
  const zoomStateRef = useRef(d3.zoomIdentity)
  const resizeObserverRef = useRef(null)

  const { visibleNodes, visibleEdges } = useMemo(
    () => applyFilters(nodes, edges, filters),
    [nodes, edges, filters]
  )
  const highlightSet = useMemo(() => new Set(highlightPath), [highlightPath])

  useEffect(() => {
    if (!svgRef.current || !visibleNodes.length) return undefined

    const svgElement = svgRef.current
    const svg = d3.select(svgElement)
    svg.selectAll('*').remove()

    const width = svgElement.clientWidth || 800
    const height = svgElement.clientHeight || 600
    const defs = svg.append('defs')

    Object.entries(EDGE_COLORS).forEach(([type, color]) => {
      defs.append('marker')
        .attr('id', `arrow-${type}`)
        .attr('viewBox', '0 -4 8 8')
        .attr('refX', 18)
        .attr('refY', 0)
        .attr('markerWidth', 6)
        .attr('markerHeight', 6)
        .attr('orient', 'auto')
        .append('path')
        .attr('d', 'M0,-4L8,0L0,4')
        .attr('fill', color)
        .attr('opacity', 0.72)
    })

    const root = svg.append('g').attr('class', 'graph-root')
    graphRef.current = root

    const edgeGroup = root.append('g').attr('class', 'edges')
    const nodeGroup = root.append('g').attr('class', 'nodes')

    const simNodes = visibleNodes.map((node) => ({
      ...node,
      fx: node.id === centerNodeId ? width / 2 : undefined,
      fy: node.id === centerNodeId ? height / 2 : undefined,
    }))
    const nodeById = new Map(simNodes.map((node) => [node.id, node]))
    const simEdges = visibleEdges
      .map((edge) => ({
        ...edge,
        source: nodeById.get(edge.source) || edge.source,
        target: nodeById.get(edge.target) || edge.target,
      }))
      .filter((edge) => edge.source && edge.target && typeof edge.source === 'object')

    if (simRef.current) simRef.current.stop()

    // Pre-position neighbors radially around the center node for a clean spider web start
    if (centerNodeId) {
      const neighbors = simNodes.filter(n => n.id !== centerNodeId)
      const r = Math.min(width, height) * 0.32
      neighbors.forEach((n, i) => {
        const angle = (i / neighbors.length) * 2 * Math.PI
        n.x = width / 2 + Math.cos(angle) * r
        n.y = height / 2 + Math.sin(angle) * r
      })
    }

    const isWeb = !!centerNodeId
    const simulation = d3.forceSimulation(simNodes)
      .velocityDecay(0.28)
      .alphaDecay(0.04)
      .force(
        'link',
        d3.forceLink(simEdges)
          .id((node) => node.id)
          .distance((edge) => {
            if (isWeb) return 220
            if (edge.type === 'OWNS' || edge.type === 'AFFILIATED_WITH') return 132
            if (edge.type === 'VOTED_ON') return 210
            if (edge.type === 'HAS_DISCLOSURE' || edge.type === 'HAS_REPORT') return 156
            return 176
          })
          .strength((edge) => (edge.type === 'OWNS' ? 0.44 : 0.24))
      )
      .force('charge', d3.forceManyBody().strength(isWeb ? -760 : -360).distanceMax(isWeb ? 760 : 520))
      .force('center', d3.forceCenter(width / 2, height / 2))
      .force('x', d3.forceX(width / 2).strength(isWeb ? 0.008 : 0.03))
      .force('y', d3.forceY(height / 2).strength(isWeb ? 0.008 : 0.03))
      .force('collision', d3.forceCollide().radius((node) => (NODE_RADIUS[node.type] || 12) + (isWeb ? 28 : 18)).iterations(3))

    simRef.current = simulation

    const linkPath = d3.linkHorizontal().x((point) => point.x).y((point) => point.y)

    const edgeSelection = edgeGroup.selectAll('path')
      .data(simEdges, (edge) => edge.id)
      .join('path')
      .attr('fill', 'none')
      .attr('stroke', (edge) => EDGE_COLORS[edge.type] || '#4b5563')
      .attr('stroke-width', (edge) => Math.max(1.2, (edge.weight || 1) * 0.85))
      .attr('stroke-opacity', 0)
      .attr('marker-end', (edge) => `url(#arrow-${edge.type})`)

    edgeSelection.transition()
      .duration(TRANSITION_MS)
      .ease(d3.easeCubicInOut)
      .attr('stroke-opacity', (edge) => {
        if (!highlightSet.size) return 0.42
        return highlightSet.has(edge.source?.id) && highlightSet.has(edge.target?.id) ? 0.92 : 0.12
      })

    edgeSelection
      .on('mouseenter', function handleEnter(event, edge) {
        d3.select(this)
          .transition()
          .duration(220)
          .ease(d3.easeCubicInOut)
          .attr('stroke-opacity', 1)
          .attr('stroke-width', Math.max(1.5, (edge.weight || 1) * 1.35))
        showEdgeTooltip(event, edge)
      })
      .on('mouseleave', function handleLeave(_event, edge) {
        d3.select(this)
          .transition()
          .duration(220)
          .ease(d3.easeCubicInOut)
          .attr('stroke-opacity', !highlightSet.size ? 0.42 : highlightSet.has(edge.source?.id) && highlightSet.has(edge.target?.id) ? 0.92 : 0.12)
          .attr('stroke-width', Math.max(1.2, (edge.weight || 1) * 0.85))
        hideTooltip()
      })

    const nodeSelection = nodeGroup.selectAll('g.node')
      .data(simNodes, (node) => node.id)
      .join('g')
      .attr('class', 'node')
      .attr('cursor', 'grab')
      .attr('opacity', 0)
      .call(
        d3.drag()
          .on('start', (event, node) => {
            if (!event.active) simulation.alphaTarget(0.18).restart()
            node.fx = node.x
            node.fy = node.y
          })
          .on('drag', (event, node) => {
            node.fx += (event.x - node.fx) * 0.45
            node.fy += (event.y - node.fy) * 0.45
          })
          .on('end', (event, node) => {
            if (!event.active) simulation.alphaTarget(0)
            node.fx = null
            node.fy = null
          })
      )

    nodeSelection.transition().duration(TRANSITION_MS).ease(d3.easeCubicInOut).attr('opacity', 1)

    nodeSelection.append('circle')
      .attr('class', 'node-glow')
      .attr('r', (node) => (NODE_RADIUS[node.type] || 12) + 7)
      .attr('fill', 'none')
      .attr('stroke', (node) => {
        if (node.id === selectedNode) return '#f8fafc'
        if (highlightSet.has(node.id)) return '#f59e0b'
        return 'none'
      })
      .attr('stroke-width', 2)
      .attr('stroke-opacity', 0.7)

    nodeSelection.append('circle')
      .attr('class', 'node-body')
      .attr('r', 0)
      .attr('fill', (node) => NODE_COLORS[node.type] || '#6b7280')
      .attr('stroke', (node) => node.is_llc ? '#f8fafc' : d3.color(NODE_COLORS[node.type] || '#6b7280').brighter(0.65))
      .attr('stroke-width', (node) => node.is_llc ? 2 : 1.5)
      .attr('stroke-dasharray', (node) => node.dark_money || node.is_llc || node.type === 'shell_corp' ? '5 3' : null)
      .attr('opacity', (node) => (!highlightSet.size || highlightSet.has(node.id) ? 1 : 0.25))
      .transition()
      .duration(TRANSITION_MS)
      .ease(d3.easeCubicInOut)
      .attr('r', (node) => NODE_RADIUS[node.type] || 12)

    nodeSelection.filter((node) => node.type === 'shell_corp' || node.is_llc || node.dark_money)
      .append('circle')
      .attr('class', 'shell-corp-ring')
      .attr('r', (node) => (NODE_RADIUS[node.type] || 12) + 6)
      .attr('fill', 'none')
      .attr('stroke', '#f59e0b')
      .attr('stroke-width', 2)
      .attr('stroke-dasharray', '4 3')

    nodeSelection.filter((node) => node.type === 'representative' && node.has_financial_disclosures)
      .append('text')
      .attr('class', 'node-disclosure-badge')
      .attr('x', 10)
      .attr('y', -10)
      .attr('text-anchor', 'middle')
      .attr('font-size', 10)
      .attr('font-weight', 700)
      .attr('fill', '#f8fafc')
      .text('$')

    const labels = nodeSelection.append('text')
      .attr('class', 'node-label')
      .attr('dy', (node) => -(NODE_RADIUS[node.type] || 12) - 8)
      .attr('text-anchor', 'middle')
      .attr('font-size', 11)
      .attr('fill', '#cbd5e1')
      .attr('pointer-events', 'none')
      .attr('opacity', 0)
      .text((node) => truncateLabel(node.label || node.name, 22))

    labels.transition().duration(TRANSITION_MS).ease(d3.easeCubicInOut).attr('opacity', 0.94)

    nodeSelection
      .on('click', (event, node) => {
        event.stopPropagation()
        onNodeClick?.(node)
      })
      .on('mouseenter', (event, node) => {
        onNodeHover?.(node)
        d3.select(event.currentTarget).select('.node-body')
          .transition()
          .duration(220)
          .ease(d3.easeCubicInOut)
          .attr('r', (NODE_RADIUS[node.type] || 12) * 1.12)
      })
      .on('mouseleave', (event, node) => {
        onNodeHover?.(null)
        d3.select(event.currentTarget).select('.node-body')
          .transition()
          .duration(220)
          .ease(d3.easeCubicInOut)
          .attr('r', NODE_RADIUS[node.type] || 12)
      })

    const zoom = d3.zoom()
      .scaleExtent([0.2, 3.5])
      .on('zoom', (event) => {
        zoomStateRef.current = event.transform
        root.attr('transform', event.transform)
        updateLabels(labels, event.transform.k)
      })

    svg.call(zoom).on('dblclick.zoom', null)
    svg.on('click', () => onNodeClick?.(null))

    simulation.on('tick', () => {
      edgeSelection.attr('d', (edge) => curvedPath(edge.source, edge.target, linkPath))
      nodeSelection.attr('transform', (node) => `translate(${node.x},${node.y})`)
      updateLabels(labels, zoomStateRef.current.k)
    })

    resizeObserverRef.current?.disconnect()
    resizeObserverRef.current = new ResizeObserver(([entry]) => {
      const nextWidth = entry.contentRect.width
      const nextHeight = entry.contentRect.height
      simulation.force('center', d3.forceCenter(nextWidth / 2, nextHeight / 2))
      simulation.force('x', d3.forceX(nextWidth / 2).strength(0.04))
      simulation.force('y', d3.forceY(nextHeight / 2).strength(0.04))
      simulation.alpha(0.42).restart()
    })
    resizeObserverRef.current.observe(svgElement)

    return () => {
      hideTooltip()
      simulation.stop()
      resizeObserverRef.current?.disconnect()
    }
  }, [visibleNodes, visibleEdges, selectedNode, centerNodeId, highlightSet, onNodeClick, onNodeHover])

  useEffect(() => {
    if (!graphRef.current) return
    graphRef.current.selectAll('circle.node-glow')
      .attr('stroke', function applyStroke() {
        const datum = d3.select(this.parentNode).datum()
        if (!datum) return 'none'
        if (datum.id === selectedNode) return '#f8fafc'
        if (highlightSet.has(datum.id)) return '#f59e0b'
        return 'none'
      })
  }, [selectedNode, highlightSet])

  return <svg ref={svgRef} style={{ width: '100%', height: '100%', display: 'block' }} />
}

function applyFilters(nodes, edges, filters) {
  const { entityTypes = [], industries = [], parties = [], states = [], minAmount = null } = filters

  let filteredNodes = nodes
  if (entityTypes.length) filteredNodes = filteredNodes.filter((node) => entityTypes.includes(node.type))
  if (industries.length) filteredNodes = filteredNodes.filter((node) => !node.industry || industries.includes(node.industry))
  if (parties.length) filteredNodes = filteredNodes.filter((node) => !node.party || parties.includes(node.party))
  if (states.length) filteredNodes = filteredNodes.filter((node) => !node.state || states.includes(node.state))

  const visibleIds = new Set(filteredNodes.map((node) => node.id))
  let filteredEdges = edges.filter((edge) => visibleIds.has(edge.source) && visibleIds.has(edge.target))
  if (minAmount != null) filteredEdges = filteredEdges.filter((edge) => !edge.amount || edge.amount >= minAmount)

  return { visibleNodes: filteredNodes, visibleEdges: filteredEdges }
}

function curvedPath(source, target, linkPath) {
  const dx = target.x - source.x
  const dy = target.y - source.y
  const distance = Math.hypot(dx, dy) || 1
  const normalX = -dy / distance
  const normalY = dx / distance
  const curveStrength = Math.min(22, distance * 0.12)
  return linkPath({
    source: { x: source.x, y: source.y },
    target: { x: target.x + normalX * curveStrength, y: target.y + normalY * curveStrength },
  })
}

function updateLabels(labelSelection, zoomLevel) {
  if (zoomLevel < LABEL_HIDE_ZOOM) {
    labelSelection.attr('display', 'none')
    return
  }

  const occupied = []
  labelSelection
    .attr('display', null)
    .attr('font-size', `${Math.max(10, Math.min(16, 11 / zoomLevel + 4))}px`)
    .attr('opacity', (node) => {
      const width = ((node.label || node.name || '').length || 1) * 5.4
      const box = { left: node.x - width / 2, right: node.x + width / 2, top: node.y - 30, bottom: node.y - 12 }
      const overlaps = occupied.some((placed) => !(
        box.right < placed.left || box.left > placed.right || box.bottom < placed.top || box.top > placed.bottom
      ))
      if (!overlaps) occupied.push(box)
      return overlaps ? 0 : 0.94
    })
}

function showEdgeTooltip(event, edge) {
  let tooltip = document.getElementById('lt-tooltip')
  if (!tooltip) {
    tooltip = document.createElement('div')
    tooltip.id = 'lt-tooltip'
    tooltip.style.cssText = `
      position: fixed;
      pointer-events: none;
      background: #111827;
      border: 1px solid #334155;
      border-radius: 10px;
      padding: 10px 12px;
      font-size: 12px;
      color: #e2e8f0;
      z-index: 1000;
      max-width: 240px;
      box-shadow: 0 16px 40px rgba(15, 23, 42, 0.42);
    `
    document.body.appendChild(tooltip)
  }

  const lines = [`<b>${edge.type.replace(/_/g, ' ')}</b>`]
  if (edge.amount) lines.push(`Amount: $${Number(edge.amount).toLocaleString()}`)
  if (edge.date) lines.push(`Date: ${edge.date}`)
  if (edge.issue_area) lines.push(`Issue: ${edge.issue_area}`)
  if (edge.position) lines.push(`Vote: ${edge.position}`)
  if (edge.description) lines.push(edge.description)
  if (edge.url) lines.push(edge.url)

  tooltip.innerHTML = lines.join('<br/>')
  tooltip.style.left = `${event.clientX + 14}px`
  tooltip.style.top = `${event.clientY - 10}px`
  tooltip.style.display = 'block'
}

function hideTooltip() {
  const tooltip = document.getElementById('lt-tooltip')
  if (tooltip) tooltip.style.display = 'none'
}

function truncateLabel(value, max) {
  if (!value) return ''
  return value.length > max ? `${value.slice(0, max - 1)}...` : value
}
