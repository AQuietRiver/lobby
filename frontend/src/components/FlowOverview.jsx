import { useMemo } from 'react'

const TYPE_ORDER = [
  'donor',
  'organization',
  'shell_corp',
  'pac',
  'lobbyist',
  'representative',
  'bill',
  'report',
  'disclosure',
]

const TYPE_LABEL = {
  donor: 'Donors',
  organization: 'Organizations',
  shell_corp: 'Shell Corps',
  pac: 'PACs',
  lobbyist: 'Lobbyists',
  representative: 'Representatives',
  bill: 'Bills',
  report: 'Reports',
  disclosure: 'Disclosures',
}

const TYPE_COLORS = {
  donor: '#f7d78a',
  organization: '#facc15',
  shell_corp: '#94a3b8',
  pac: '#fb923c',
  lobbyist: '#f87171',
  representative: '#60a5fa',
  bill: '#4ade80',
  report: '#a78bfa',
  disclosure: '#2dd4bf',
}

const EDGE_COLORS = {
  DONATED_TO: '#5aa2ff',
  PAID_TO_LOBBY: '#f59e0b',
  LOBBIED_FOR: '#f87171',
  TARGETS: '#fb923c',
  INFLUENCES_BILL: '#4ade80',
  BACKS_BILL: '#84cc16',
  OWNS: '#cbd5e1',
  AFFILIATED_WITH: '#94a3b8',
  FILED_BY: '#fb923c',
  HAS_DISCLOSURE: '#2dd4bf',
  HAS_REPORT: '#a78bfa',
  VOTED_FOR: '#4ade80',
  VOTED_AGAINST: '#f87171',
  ABSTAINED: '#94a3b8',
}

const COLUMN_WIDTH = 292
const COLUMN_GAP = 64
const ROW_HEIGHT = 78
const CARD_WIDTH = 236
const CARD_HEIGHT = 48
const PADDING_X = 42
const PADDING_Y = 64
const MAX_EDGE_COUNT = 140
const MAX_IDLE_EDGE_COUNT = 72

function truncate(value, max) {
  if (!value) return ''
  return value.length > max ? `${value.slice(0, max - 1)}...` : value
}

function formatMoney(value) {
  const amount = Number(value || 0)
  if (!amount) return ''
  if (amount >= 1_000_000) return `$${(amount / 1_000_000).toFixed(1)}M`
  if (amount >= 1_000) return `$${Math.round(amount / 1_000)}K`
  return `$${amount}`
}

function edgeScore(edge) {
  const typeWeight = {
    DONATED_TO: 10,
    PAID_TO_LOBBY: 9,
    LOBBIED_FOR: 8,
    TARGETS: 7,
    INFLUENCES_BILL: 7,
    BACKS_BILL: 7,
    OWNS: 6,
    AFFILIATED_WITH: 5,
    FILED_BY: 4,
    HAS_REPORT: 2,
    HAS_DISCLOSURE: 2,
    VOTED_FOR: 1,
    VOTED_AGAINST: 1,
    ABSTAINED: 1,
  }[edge.type] || 0
  return typeWeight * 100000 + Number(edge.amount || 0)
}

export default function FlowOverview({
  nodes = [],
  edges = [],
  selectedNodeId = null,
  selectedEdgeId = null,
  traceDepth = 1,
  onNodeClick,
  onEdgeClick,
  onNodeHover,
}) {
  const { positionedNodes, visibleEdges, width, height, columns } = useMemo(() => {
    const scopedNodeIds = new Set()
    const scopedEdges = []

    if (selectedNodeId) {
      let frontier = new Set([selectedNodeId])
      scopedNodeIds.add(selectedNodeId)

      for (let depth = 0; depth < Math.max(1, traceDepth); depth += 1) {
        const nextFrontier = new Set()
        edges.forEach((edge) => {
          if (frontier.has(edge.source)) {
            scopedEdges.push(edge)
            scopedNodeIds.add(edge.source)
            scopedNodeIds.add(edge.target)
            nextFrontier.add(edge.target)
          }
          if (frontier.has(edge.target)) {
            scopedEdges.push(edge)
            scopedNodeIds.add(edge.source)
            scopedNodeIds.add(edge.target)
            nextFrontier.add(edge.source)
          }
        })
        frontier = nextFrontier
        if (!frontier.size) break
      }
    }

    const effectiveNodes = selectedNodeId
      ? nodes.filter((node) => scopedNodeIds.has(node.id))
      : nodes
    const effectiveEdges = selectedNodeId
      ? [...new Map(scopedEdges.map((edge) => [edge.id, edge])).values()]
      : edges

    const degree = new Map()
    effectiveEdges.forEach((edge) => {
      degree.set(edge.source, (degree.get(edge.source) || 0) + 1)
      degree.set(edge.target, (degree.get(edge.target) || 0) + 1)
    })

    const grouped = new Map(TYPE_ORDER.map((type) => [type, []]))
    const fallback = []

    effectiveNodes.forEach((node) => {
      const typed = grouped.get(node.type)
      const withScore = {
        ...node,
        _score: (degree.get(node.id) || 0) * 1000 + Number(node.total_raised || 0) + Number(node.total_spent || 0),
      }
      if (typed) typed.push(withScore)
      else fallback.push(withScore)
    })

    TYPE_ORDER.forEach((type) => {
      grouped.get(type).sort((a, b) => b._score - a._score)
    })
    fallback.sort((a, b) => b._score - a._score)

    const finalColumns = TYPE_ORDER
      .map((type) => ({
        type,
        label: TYPE_LABEL[type] || type,
        color: TYPE_COLORS[type] || '#94a3b8',
        nodes: grouped.get(type),
      }))
      .filter((column) => column.nodes.length > 0)

    if (fallback.length) {
      finalColumns.push({
        type: 'other',
        label: 'Other',
        color: '#94a3b8',
        nodes: fallback,
      })
    }

    const positioned = []
    const positionMap = new Map()
    let maxRows = 0

    finalColumns.forEach((column, columnIndex) => {
      maxRows = Math.max(maxRows, column.nodes.length)
      column.nodes.forEach((node, rowIndex) => {
        const x = PADDING_X + columnIndex * (COLUMN_WIDTH + COLUMN_GAP)
        const y = PADDING_Y + 56 + rowIndex * ROW_HEIGHT
        const positionedNode = { ...node, x, y, column: column.type }
        positioned.push(positionedNode)
        positionMap.set(node.id, positionedNode)
      })
    })

    const filteredEdges = [...effectiveEdges]
      .filter((edge) => positionMap.has(edge.source) && positionMap.has(edge.target))
      .sort((a, b) => edgeScore(b) - edgeScore(a))
      .slice(0, selectedNodeId ? effectiveEdges.length : MAX_EDGE_COUNT)

    return {
      positionedNodes: positioned,
      visibleEdges: filteredEdges,
      width: Math.max(980, PADDING_X * 2 + finalColumns.length * COLUMN_WIDTH + Math.max(0, finalColumns.length - 1) * COLUMN_GAP),
      height: Math.max(640, PADDING_Y * 2 + maxRows * ROW_HEIGHT + 90),
      columns: finalColumns,
    }
  }, [nodes, edges, selectedNodeId, traceDepth])

  const positionMap = useMemo(
    () => new Map(positionedNodes.map((node) => [node.id, node])),
    [positionedNodes],
  )

  const selectionState = useMemo(() => {
    if (!selectedNodeId) {
      return {
        connectedNodeIds: new Set(),
        highlightedEdgeIds: new Set(visibleEdges.slice(0, MAX_IDLE_EDGE_COUNT).map((edge) => edge.id)),
      }
    }

    const connectedNodeIds = new Set([selectedNodeId])
    const highlightedEdgeIds = new Set()
    visibleEdges.forEach((edge) => {
      highlightedEdgeIds.add(edge.id)
      connectedNodeIds.add(edge.source)
      connectedNodeIds.add(edge.target)
    })

    return { connectedNodeIds, highlightedEdgeIds }
  }, [selectedNodeId, visibleEdges])

  return (
    <div className="flow-overview">
      <div className="flow-overview__canvas">
        <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} className="flow-overview__svg">
          <defs>
            {Object.entries(EDGE_COLORS).map(([type, color]) => (
              <marker
                key={type}
                id={`flow-arrow-${type}`}
                viewBox="0 -4 8 8"
                refX="7"
                refY="0"
                markerWidth="7"
                markerHeight="7"
                orient="auto"
              >
                <path d="M0,-4L8,0L0,4" fill={color} opacity="0.78" />
              </marker>
            ))}
          </defs>

          {columns.map((column, index) => {
            const x = PADDING_X + index * (COLUMN_WIDTH + COLUMN_GAP)
            return (
              <g key={column.type}>
                <rect
                  x={x - 12}
                  y={PADDING_Y - 6}
                  width={COLUMN_WIDTH}
                  height={height - PADDING_Y * 1.45}
                  rx="22"
                  fill="rgba(8, 16, 30, 0.46)"
                  stroke="rgba(94, 128, 176, 0.14)"
                />
                <text x={x} y={PADDING_Y + 12} className="flow-overview__column-label" fill={column.color}>
                  {column.label}
                </text>
                <text x={x + CARD_WIDTH - 2} y={PADDING_Y + 12} className="flow-overview__column-count">
                  {column.nodes.length}
                </text>
              </g>
            )
          })}

          {visibleEdges.map((edge) => {
            const source = positionMap.get(edge.source)
            const target = positionMap.get(edge.target)
            if (!source || !target) return null

            const isSelectedEdge = selectedEdgeId === edge.id
            const isHighlighted = isSelectedEdge || selectionState.highlightedEdgeIds.has(edge.id)
            const isVisible = selectedNodeId ? isHighlighted : selectionState.highlightedEdgeIds.has(edge.id)
            if (!isVisible) return null

            const startX = source.x + CARD_WIDTH
            const startY = source.y + CARD_HEIGHT / 2
            const endX = target.x
            const endY = target.y + CARD_HEIGHT / 2
            const curve = Math.max(72, Math.abs(endX - startX) * 0.46)
            const path = `M ${startX} ${startY} C ${startX + curve} ${startY}, ${endX - curve} ${endY}, ${endX} ${endY}`

            return (
              <path
                key={edge.id}
                d={path}
                fill="none"
                stroke={EDGE_COLORS[edge.type] || '#6b7280'}
                strokeWidth={isSelectedEdge ? Math.max(2.4, Math.min(6.2, (edge.weight || 1) * 1.3)) : isHighlighted ? Math.max(1.6, Math.min(4.8, (edge.weight || 1) * 1.05)) : Math.max(1, Math.min(2.4, (edge.weight || 1) * 0.56))}
                strokeOpacity={isSelectedEdge ? 1 : selectedNodeId ? 0.84 : edge.amount ? 0.16 : 0.1}
                markerEnd={`url(#flow-arrow-${edge.type})`}
                className="flow-overview__edge"
                onClick={(event) => {
                  event.stopPropagation()
                  onEdgeClick?.(edge)
                }}
              />
            )
          })}

          {positionedNodes.map((node) => {
            const color = TYPE_COLORS[node.type] || '#94a3b8'
            const isSelected = selectedNodeId === node.id
            const isConnected = !selectedNodeId || selectionState.connectedNodeIds.has(node.id)
            return (
              <g
                key={node.id}
                transform={`translate(${node.x}, ${node.y})`}
                className="flow-overview__node"
                onClick={() => onNodeClick?.(node)}
                onMouseEnter={() => onNodeHover?.(node)}
                onMouseLeave={() => onNodeHover?.(null)}
              >
                <rect
                  width={CARD_WIDTH}
                  height={CARD_HEIGHT}
                  rx="14"
                  fill={isSelected ? 'rgba(17, 31, 54, 0.98)' : 'rgba(9, 18, 33, 0.96)'}
                  stroke={color}
                  strokeOpacity={isSelected ? '0.95' : isConnected ? '0.34' : '0.12'}
                  opacity={isConnected ? 1 : 0.34}
                />
                <circle cx="16" cy={CARD_HEIGHT / 2} r={isSelected ? 6 : 5} fill={color} opacity={isConnected ? 1 : 0.4} />
                <text x="30" y="18" className="flow-overview__node-name" opacity={isConnected ? 1 : 0.46}>
                  {truncate(node.label || node.name || node.id, 26)}
                </text>
                <text x="30" y="31" className="flow-overview__node-meta" opacity={isConnected ? 1 : 0.42}>
                  {buildMeta(node)}
                </text>
              </g>
            )
          })}
        </svg>
      </div>

      <div className="flow-overview__footer">
        <div className="flow-overview__summary">
          {columns.map((column) => (
            <span key={column.type} className="flow-overview__summary-pill" style={{ '--pill-tone': column.color }}>
              {column.label}: {column.nodes.length}
            </span>
          ))}
        </div>
        <div className="flow-overview__caption">
          Flow view organizes entities by type so money, lobbying, and bill influence are easier to trace at scale.
        </div>
      </div>
    </div>
  )
}

function buildMeta(node) {
  const parts = []
  if (node.party && node.state) parts.push(`${node.party}-${node.state}`)
  else if (node.state) parts.push(node.state)
  if (node.chamber) parts.push(node.chamber)
  if (!parts.length && node.firm) parts.push(node.firm)
  if (!parts.length && node.policy_area) parts.push(node.policy_area)
  if (!parts.length && node.amount) parts.push(formatMoney(node.amount))
  if (!parts.length && node.total_raised) parts.push(`raised ${formatMoney(node.total_raised)}`)
  return truncate(parts.join(' · ') || String(node.type || 'entity').replace('_', ' '), 32)
}
