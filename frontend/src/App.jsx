import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import axios from 'axios'
import FilterScreen from './components/FilterScreen.jsx'
import Globe3D from './components/Globe3D.jsx'
import NetworkGraph from './components/NetworkGraph.jsx'
import RepDetail from './components/RepDetail.jsx'
import SearchPanel from './components/SearchPanel.jsx'
import { useSearch } from './hooks/useGraphData.js'

const API_BASE = '/api'

function buildCategoryGraph(allNodes, allEdges, filterFns) {
  const seed = new Set(allNodes.filter(n => filterFns.some(fn => fn(n))).map(n => n.id))
  const included = new Set(seed)
  allEdges.forEach(e => {
    if (seed.has(e.source)) included.add(e.target)
    if (seed.has(e.target)) included.add(e.source)
  })
  return {
    nodes: allNodes.filter(n => included.has(n.id)),
    edges: allEdges.filter(e => included.has(e.source) && included.has(e.target)),
  }
}

const EDGE_PRIORITY = {
  DONATED_TO: 10, LOBBIED_FOR: 9, OWNS: 8, AFFILIATED_WITH: 7,
  FILED_BY: 6, HAS_DISCLOSURE: 5, HAS_REPORT: 4,
  VOTED_FOR: 2, VOTED_AGAINST: 2, ABSTAINED: 1,
}
const MAX_WEB_NODES = 35

function buildNodeNeighborhood(allNodes, allEdges, nodeId) {
  // Collect direct edges, sorted by priority so high-value connections win the cap
  const directEdges = allEdges
    .filter(e => e.source === nodeId || e.target === nodeId)
    .sort((a, b) => (EDGE_PRIORITY[b.type] || 0) - (EDGE_PRIORITY[a.type] || 0))

  const included = new Set([nodeId])
  for (const e of directEdges) {
    if (included.size >= MAX_WEB_NODES) break
    included.add(e.source === nodeId ? e.target : e.source)
  }

  const nodeMap = new Map(allNodes.map(n => [n.id, n]))
  return {
    nodes: [...included].map(id => nodeMap.get(id)).filter(Boolean),
    edges: allEdges.filter(e => included.has(e.source) && included.has(e.target)),
  }
}

const NODE_COLORS = {
  representative: '#60a5fa',
  pac:            '#fb923c',
  lobbyist:       '#f87171',
  organization:   '#facc15',
  shell_corp:     '#94a3b8',
  bill:           '#4ade80',
  report:         '#a78bfa',
  disclosure:     '#2dd4bf',
}

export default function App() {
  // ── data ──────────────────────────────────────────────────────────────────
  const [allNodes, setAllNodes]   = useState([])
  const [allEdges, setAllEdges]   = useState([])
  const [dataLoading, setDataLoading] = useState(true)
  const loadedRef = useRef(false)

  useEffect(() => {
    if (loadedRef.current) return
    loadedRef.current = true
    axios.get(`${API_BASE}/graph/full`, { params: { limit: 2000 } })
      .then(({ data }) => {
        const nodes = (data.nodes || []).map(n => ({ ...n, ...(n.data || {}), label: n.label || n.name || n.id }))
        setAllNodes(nodes)
        setAllEdges(data.edges || [])
      })
      .catch(() => {})
      .finally(() => setDataLoading(false))
  }, [])

  // ── phase ─────────────────────────────────────────────────────────────────
  const [phase, setPhase]                       = useState('filter')
  const [exiting, setExiting]                   = useState(false)
  const [activeCategories, setActiveCategories] = useState([])
  const [focusNode, setFocusNode]               = useState(null)
  const [detailNode, setDetailNode]             = useState(null)

  // ── hover tooltip (globe phase only) ─────────────────────────────────────
  const [hoveredNode, setHoveredNode]   = useState(null)
  const [mousePos, setMousePos]         = useState({ x: 0, y: 0 })

  const handleGlobeMouseMove = useCallback((e) => {
    setMousePos({ x: e.clientX, y: e.clientY })
  }, [])

  // ── derived graph ─────────────────────────────────────────────────────────
  const { globeNodes, globeEdges } = useMemo(() => {
    if (phase === 'filter' || !allNodes.length) return { globeNodes: [], globeEdges: [] }
    if (phase === 'focus' && focusNode) {
      const g = buildNodeNeighborhood(allNodes, allEdges, focusNode.id)
      return { globeNodes: g.nodes, globeEdges: g.edges }
    }
    if (!activeCategories.length) return { globeNodes: [], globeEdges: [] }
    const g = buildCategoryGraph(allNodes, allEdges, activeCategories.map(c => c.filter))
    return { globeNodes: g.nodes, globeEdges: g.edges }
  }, [phase, activeCategories, focusNode, allNodes, allEdges])

  // ── transitions ───────────────────────────────────────────────────────────
  const transitionTo = useCallback((nextPhase, opts = {}) => {
    setExiting(true)
    setHoveredNode(null)
    setTimeout(() => {
      if (opts.categories !== undefined) setActiveCategories(opts.categories)
      if (opts.focusNode  !== undefined) setFocusNode(opts.focusNode)
      if (opts.detailNode !== undefined) setDetailNode(opts.detailNode)
      setPhase(nextPhase)
      setExiting(false)
    }, 320)
  }, [])

  const handleExplore     = useCallback(cats => transitionTo('globe', { categories: cats }), [transitionTo])
  const handleNodeClick   = useCallback(node => {
    if (!node) { setDetailNode(null); return }
    transitionTo('focus', { focusNode: node, detailNode: node })
  }, [transitionTo])
  const handleBackToGlobe  = useCallback(() => transitionTo('globe',  { focusNode: null, detailNode: null }), [transitionTo])
  const handleBackToFilter = useCallback(() => transitionTo('filter', { focusNode: null, detailNode: null, categories: [] }), [transitionTo])
  const handleNavigateTo   = useCallback(node => transitionTo('focus', { focusNode: node, detailNode: node }), [transitionTo])

  // ── search ────────────────────────────────────────────────────────────────
  const { query, setQuery, results, searching } = useSearch()
  const handleSearchSelect = useCallback((result) => {
    const found = allNodes.find(n => n.id === result.id)
    if (found) transitionTo('focus', { focusNode: found, detailNode: found })
    setQuery('')
  }, [allNodes, transitionTo, setQuery])

  // ── breadcrumb ────────────────────────────────────────────────────────────
  const crumbLabel = useMemo(() => {
    if (phase === 'globe') return activeCategories.map(c => c.label).join(' + ')
    if (phase === 'focus') return focusNode?.label || focusNode?.name || '…'
    return ''
  }, [phase, activeCategories, focusNode])

  // ── render ────────────────────────────────────────────────────────────────
  return (
    <div className="globe-shell">
      {phase !== 'filter' && (
        <header className="globe-header">
          <div className="logo">LobbyTrace <span>Political Influence Tracker</span></div>

          <nav className="globe-breadcrumb">
            <button className="crumb-btn" onClick={handleBackToFilter}>Filter</button>
            {phase === 'focus' && activeCategories.length > 0 && (
              <>
                <span className="crumb-sep">›</span>
                <button className="crumb-btn" onClick={handleBackToGlobe}>
                  {activeCategories.map(c => c.label).join(' + ')}
                </button>
              </>
            )}
            {crumbLabel && (
              <>
                <span className="crumb-sep">›</span>
                <span className="crumb-current">{crumbLabel}</span>
              </>
            )}
          </nav>

          <SearchPanel query={query} setQuery={setQuery} results={results} searching={searching} onSelect={handleSearchSelect} />

          <div className="header-meta">
            {globeNodes.length > 0 ? `${globeNodes.length} nodes · ${globeEdges.length} edges` : ''}
          </div>
        </header>
      )}

      {/* ── Filter ─────────────────────────────────────────────────────────── */}
      {phase === 'filter' && (
        <div className={`phase-wrap${exiting ? ' phase-exit' : ''}`}>
          <FilterScreen nodes={allNodes} loading={dataLoading} onExplore={handleExplore} />
        </div>
      )}

      {/* ── Globe (sphere of influence) ─────────────────────────────────────── */}
      {phase === 'globe' && (
        <div className={`phase-wrap${exiting ? ' phase-exit' : ''}`}>
          <div className="globe-view" onMouseMove={handleGlobeMouseMove}>
            {globeNodes.length > 0
              ? <Globe3D nodes={globeNodes} edges={globeEdges} onNodeClick={handleNodeClick} onNodeHover={setHoveredNode} />
              : <div className="globe-loading"><div className="globe-spinner" /><span>Building sphere…</span></div>
            }
            <div className="globe-hint">Drag to rotate · Scroll to zoom · Click a node to open its web</div>
            <GlobeLegend nodes={globeNodes} />
            {hoveredNode && (
              <div
                className="globe-tooltip"
                style={{ left: mousePos.x, top: mousePos.y }}
              >
                {hoveredNode.label || hoveredNode.name || hoveredNode.id}
              </div>
            )}
          </div>
        </div>
      )}

      {/* ── Focus (spider web) ───────────────────────────────────────────────── */}
      {phase === 'focus' && (
        <div className={`phase-wrap focus-phase${exiting ? ' phase-exit' : ''}`}>
          <div className="focus-graph">
            {globeNodes.length > 0
              ? (
                <NetworkGraph
                  nodes={globeNodes}
                  edges={globeEdges}
                  filters={{}}
                  selectedNode={focusNode?.id || null}
                  centerNodeId={focusNode?.id || null}
                  onNodeClick={handleNodeClick}
                  onNodeHover={() => {}}
                  highlightPath={[]}
                />
              )
              : <div className="globe-loading"><div className="globe-spinner" /><span>Building web…</span></div>
            }
            <div className="globe-hint">
              Showing {globeNodes.length - 1} connections · Click any node to explore its web
            </div>
          </div>

          <div className={`rep-detail-panel${detailNode ? ' is-open' : ''}`}>
            <RepDetail
              node={detailNode}
              nodes={allNodes}
              edges={allEdges}
              onClose={() => setDetailNode(null)}
              onNavigateTo={handleNavigateTo}
            />
          </div>
        </div>
      )}
    </div>
  )
}

function GlobeLegend({ nodes }) {
  const types = useMemo(() => [...new Set(nodes.map(n => n.type).filter(Boolean))], [nodes])
  if (!types.length) return null
  return (
    <div className="globe-legend">
      {types.map(t => (
        <div key={t} className="globe-legend-item">
          <span className="globe-legend-dot" style={{ background: NODE_COLORS[t] || '#888' }} />
          <span>{t.replace('_', ' ')}</span>
        </div>
      ))}
    </div>
  )
}
