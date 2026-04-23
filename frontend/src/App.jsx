import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import axios from 'axios'
import FilterScreen from './components/FilterScreen.jsx'
import FlowOverview from './components/FlowOverview.jsx'
import Globe3D from './components/Globe3D.jsx'
import NetworkGraph from './components/NetworkGraph.jsx'
import RepDetail from './components/RepDetail.jsx'
import SearchPanel from './components/SearchPanel.jsx'
import { useSearch } from './hooks/useGraphData.js'

const API_BASE = '/api'

function buildCategoryGraph(allNodes, allEdges, filterFns) {
  const seed = new Set(allNodes.filter((node) => filterFns.some((fn) => fn(node))).map((node) => node.id))
  const included = new Set(seed)
  allEdges.forEach((edge) => {
    if (seed.has(edge.source)) included.add(edge.target)
    if (seed.has(edge.target)) included.add(edge.source)
  })
  return {
    nodes: allNodes.filter((node) => included.has(node.id)),
    edges: allEdges.filter((edge) => included.has(edge.source) && included.has(edge.target)),
  }
}

const EDGE_PRIORITY = {
  DONATED_TO: 10,
  PAID_TO_LOBBY: 9,
  LOBBIED_FOR: 9,
  INFLUENCES_BILL: 8,
  BACKS_BILL: 8,
  OWNS: 8,
  AFFILIATED_WITH: 7,
  FILED_BY: 6,
  HAS_DISCLOSURE: 5,
  HAS_REPORT: 4,
  VOTED_FOR: 2,
  VOTED_AGAINST: 2,
  ABSTAINED: 1,
}

const MAX_WEB_NODES = 35
const EDGE_FILTERS = [
  { id: 'all', label: 'All', types: null },
  { id: 'money', label: 'Money', types: ['DONATED_TO', 'PAID_TO_LOBBY'] },
  { id: 'lobbying', label: 'Lobbying', types: ['LOBBIED_FOR', 'TARGETS', 'PAID_TO_LOBBY'] },
  { id: 'bills', label: 'Bills', types: ['INFLUENCES_BILL', 'BACKS_BILL', 'HAS_REPORT'] },
  { id: 'votes', label: 'Votes', types: ['VOTED_FOR', 'VOTED_AGAINST', 'ABSTAINED'] },
]

function buildNodeNeighborhood(allNodes, allEdges, nodeId) {
  const directEdges = allEdges
    .filter((edge) => edge.source === nodeId || edge.target === nodeId)
    .sort((a, b) => (EDGE_PRIORITY[b.type] || 0) - (EDGE_PRIORITY[a.type] || 0))

  const included = new Set([nodeId])
  for (const edge of directEdges) {
    if (included.size >= MAX_WEB_NODES) break
    included.add(edge.source === nodeId ? edge.target : edge.source)
  }

  const nodeMap = new Map(allNodes.map((node) => [node.id, node]))
  return {
    nodes: [...included].map((id) => nodeMap.get(id)).filter(Boolean),
    edges: allEdges.filter((edge) => included.has(edge.source) && included.has(edge.target)),
  }
}

const NODE_COLORS = {
  representative: '#60a5fa',
  pac: '#fb923c',
  lobbyist: '#f87171',
  organization: '#facc15',
  shell_corp: '#94a3b8',
  bill: '#4ade80',
  report: '#a78bfa',
  disclosure: '#2dd4bf',
  donor: '#f7d78a',
}

export default function App() {
  const [allNodes, setAllNodes] = useState([])
  const [allEdges, setAllEdges] = useState([])
  const [dataLoading, setDataLoading] = useState(true)
  const [dataError, setDataError] = useState('')
  const [phase, setPhase] = useState('filter')
  const [exiting, setExiting] = useState(false)
  const [activeCategories, setActiveCategories] = useState([])
  const [focusNode, setFocusNode] = useState(null)
  const [detailNode, setDetailNode] = useState(null)
  const [selectedOverviewNode, setSelectedOverviewNode] = useState(null)
  const [hoveredNode, setHoveredNode] = useState(null)
  const [mousePos, setMousePos] = useState({ x: 0, y: 0 })
  const [overviewMode, setOverviewMode] = useState('flow')
  const [edgeFilter, setEdgeFilter] = useState('all')
  const [traceMode, setTraceMode] = useState(false)
  const loadedRef = useRef(false)

  useEffect(() => {
    if (loadedRef.current) return
    loadedRef.current = true

    const PAGE_SIZE = 5000

    async function loadGraph() {
      try {
        const pages = await Promise.all([
          axios.get(`${API_BASE}/graph/full`, { params: { limit: PAGE_SIZE, offset: 0 } }),
          axios.get(`${API_BASE}/graph/full`, { params: { limit: PAGE_SIZE, offset: PAGE_SIZE } }),
        ])

        const mergedNodes = []
        const mergedEdges = []
        const seenNodeIds = new Set()
        const seenEdgeIds = new Set()

        pages.forEach(({ data }) => {
          ;(data.nodes || []).forEach((node) => {
            if (seenNodeIds.has(node.id)) return
            seenNodeIds.add(node.id)
            mergedNodes.push({
              ...node,
              ...(node.data || {}),
              label: node.label || node.name || node.id,
            })
          })

          ;(data.edges || []).forEach((edge) => {
            const edgeKey = edge.id || `${edge.source}-${edge.type}-${edge.target}`
            if (seenEdgeIds.has(edgeKey)) return
            seenEdgeIds.add(edgeKey)
            mergedEdges.push(edge)
          })
        })

        setAllNodes(mergedNodes)
        setAllEdges(mergedEdges)
        setDataError('')
      } catch (error) {
        console.error('Failed to load graph data', error)
        setDataError('Could not load graph data from the API.')
      } finally {
        setDataLoading(false)
      }
    }

    loadGraph()
  }, [])

  const handleOverviewMouseMove = useCallback((event) => {
    setMousePos({ x: event.clientX, y: event.clientY })
  }, [])

  const { overviewNodes, overviewEdges } = useMemo(() => {
    if (phase === 'filter' || !allNodes.length) return { overviewNodes: [], overviewEdges: [] }
    if (phase === 'focus' && focusNode) {
      const graph = buildNodeNeighborhood(allNodes, allEdges, focusNode.id)
      return { overviewNodes: graph.nodes, overviewEdges: graph.edges }
    }
    if (!activeCategories.length) return { overviewNodes: [], overviewEdges: [] }
    const graph = buildCategoryGraph(allNodes, allEdges, activeCategories.map((category) => category.filter))
    return { overviewNodes: graph.nodes, overviewEdges: graph.edges }
  }, [phase, activeCategories, focusNode, allNodes, allEdges])

  const filteredOverviewEdges = useMemo(() => {
    const activeFilter = EDGE_FILTERS.find((filter) => filter.id === edgeFilter)
    if (!activeFilter || !activeFilter.types) return overviewEdges
    const allowed = new Set(activeFilter.types)
    return overviewEdges.filter((edge) => allowed.has(edge.type))
  }, [edgeFilter, overviewEdges])

  const transitionTo = useCallback((nextPhase, options = {}) => {
    setExiting(true)
    setHoveredNode(null)
    setSelectedOverviewNode(null)
    setTraceMode(false)
    setTimeout(() => {
      if (options.categories !== undefined) setActiveCategories(options.categories)
      if (options.focusNode !== undefined) setFocusNode(options.focusNode)
      if (options.detailNode !== undefined) setDetailNode(options.detailNode)
      setPhase(nextPhase)
      setExiting(false)
    }, 320)
  }, [])

  const handleExplore = useCallback((categories) => transitionTo('globe', { categories }), [transitionTo])
  const handleNodeClick = useCallback((node) => {
    if (!node) {
      setDetailNode(null)
      return
    }
    transitionTo('focus', { focusNode: node, detailNode: node })
  }, [transitionTo])
  const handleOverviewNodeClick = useCallback((node) => {
    setSelectedOverviewNode((current) => (current?.id === node?.id ? null : node))
    setTraceMode(false)
  }, [])
  const handleBackToOverview = useCallback(
    () => transitionTo('globe', { focusNode: null, detailNode: null }),
    [transitionTo],
  )
  const handleBackToFilter = useCallback(
    () => transitionTo('filter', { focusNode: null, detailNode: null, categories: [] }),
    [transitionTo],
  )
  const handleNavigateTo = useCallback(
    (node) => transitionTo('focus', { focusNode: node, detailNode: node }),
    [transitionTo],
  )

  const { query, setQuery, results, searching } = useSearch()
  const handleSearchSelect = useCallback((result) => {
    const found = allNodes.find((node) => node.id === result.id)
    if (found) transitionTo('focus', { focusNode: found, detailNode: found })
    setQuery('')
  }, [allNodes, transitionTo, setQuery])

  const crumbLabel = useMemo(() => {
    if (phase === 'globe') return activeCategories.map((category) => category.label).join(' + ')
    if (phase === 'focus') return focusNode?.label || focusNode?.name || '...'
    return ''
  }, [phase, activeCategories, focusNode])

  return (
    <div className="globe-shell">
      {phase !== 'filter' && (
        <header className="globe-header">
          <button className="home-btn" onClick={handleBackToFilter} title="Go to home">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />
              <polyline points="9 22 9 12 15 12 15 22" />
            </svg>
          </button>

          <div className="logo">LobbyTrace <span>Political Influence Tracker</span></div>

          <nav className="globe-breadcrumb">
            <button className="crumb-btn" onClick={handleBackToFilter}>Filter</button>
            {phase === 'focus' && activeCategories.length > 0 && (
              <>
                <span className="crumb-sep">{'>'}</span>
                <button className="crumb-btn" onClick={handleBackToOverview}>
                  {activeCategories.map((category) => category.label).join(' + ')}
                </button>
              </>
            )}
            {crumbLabel && (
              <>
                <span className="crumb-sep">{'>'}</span>
                <span className="crumb-current">{crumbLabel}</span>
              </>
            )}
          </nav>

          <SearchPanel
            query={query}
            setQuery={setQuery}
            results={results}
            searching={searching}
            onSelect={handleSearchSelect}
          />

          {phase === 'globe' && (
            <div className="overview-controls">
              <div className="view-toggle" role="tablist" aria-label="Overview mode">
                <button
                  className={`view-toggle-btn${overviewMode === 'flow' ? ' active' : ''}`}
                  onClick={() => setOverviewMode('flow')}
                >
                  Flow
                </button>
                <button
                  className={`view-toggle-btn${overviewMode === 'sphere' ? ' active' : ''}`}
                  onClick={() => setOverviewMode('sphere')}
                >
                  Sphere
                </button>
              </div>
              <div className="edge-filter-bar" role="tablist" aria-label="Edge type filter">
                {EDGE_FILTERS.map((filter) => (
                  <button
                    key={filter.id}
                    className={`edge-filter-btn${edgeFilter === filter.id ? ' active' : ''}`}
                    onClick={() => {
                      setEdgeFilter(filter.id)
                      setSelectedOverviewNode(null)
                    }}
                  >
                    {filter.label}
                  </button>
                ))}
              </div>
            </div>
          )}

          <div className="header-meta">
            {overviewNodes.length > 0 ? `${overviewNodes.length} nodes · ${filteredOverviewEdges.length} edges` : ''}
          </div>
        </header>
      )}

      {phase === 'filter' && (
        <div className={`phase-wrap${exiting ? ' phase-exit' : ''}`}>
          <FilterScreen nodes={allNodes} loading={dataLoading} onExplore={handleExplore} />
          {dataError && <div className="app-load-error">{dataError}</div>}
        </div>
      )}

      {phase === 'globe' && (
        <div className={`phase-wrap${exiting ? ' phase-exit' : ''}`}>
          <div className="globe-view" onMouseMove={handleOverviewMouseMove}>
            {overviewNodes.length > 0 ? (
              overviewMode === 'flow'
                ? (
                  <FlowOverview
                    nodes={overviewNodes}
                    edges={filteredOverviewEdges}
                    selectedNodeId={selectedOverviewNode?.id || null}
                    traceDepth={traceMode ? 3 : 1}
                    onNodeClick={handleOverviewNodeClick}
                    onNodeHover={setHoveredNode}
                  />
                )
                : <Globe3D nodes={overviewNodes} edges={filteredOverviewEdges} onNodeClick={handleNodeClick} onNodeHover={setHoveredNode} />
            ) : (
              <div className="globe-loading"><div className="globe-spinner" /><span>Building overview...</span></div>
            )}

            <div className="globe-hint">
              {overviewMode === 'flow'
                ? 'Flow view groups entities by type and the filter bar narrows the story to money, lobbying, bills, or votes. Click any node to open its web.'
                : 'Sphere view is still available if you want the 3D overview. Drag to rotate, scroll to zoom, click a node to open its web.'}
            </div>

            <GlobeLegend nodes={overviewNodes} />

            {hoveredNode && (
              <div className="globe-tooltip" style={{ left: mousePos.x, top: mousePos.y }}>
                {hoveredNode.label || hoveredNode.name || hoveredNode.id}
              </div>
            )}

            {overviewMode === 'flow' && selectedOverviewNode && (
              <aside className="overview-selection-panel">
                <div className="overview-selection-panel__eyebrow">Selection</div>
                <div className="overview-selection-panel__title">
                  {selectedOverviewNode.label || selectedOverviewNode.name || selectedOverviewNode.id}
                </div>
                <div className="overview-selection-panel__meta">
                  {String(selectedOverviewNode.type || 'entity').replace('_', ' ')}
                  {selectedOverviewNode.policy_area ? ` · ${selectedOverviewNode.policy_area}` : ''}
                  {selectedOverviewNode.firm ? ` · ${selectedOverviewNode.firm}` : ''}
                </div>
                <p className="overview-selection-panel__body">
                  {traceMode
                    ? 'Trace mode expands the selected entity into a multi-hop path so you can follow influence through intermediaries before opening the full web.'
                    : 'This highlight shows the direct flow currently visible in the overview. Trace the path if you want to follow influence through intermediaries first.'}
                </p>
                <div className="overview-selection-panel__actions">
                  <button
                    className="overview-selection-panel__secondary"
                    onClick={() => setTraceMode((current) => !current)}
                  >
                    {traceMode ? 'Hide Influence Path' : 'Trace Influence Path'}
                  </button>
                  <button
                    className="overview-selection-panel__primary"
                    onClick={() => handleNodeClick(selectedOverviewNode)}
                  >
                    Explore Full Connections
                  </button>
                  <button
                    className="overview-selection-panel__secondary overview-selection-panel__secondary--ghost"
                    onClick={() => {
                      setSelectedOverviewNode(null)
                      setTraceMode(false)
                    }}
                  >
                    Clear Highlight
                  </button>
                </div>
              </aside>
            )}
          </div>
        </div>
      )}

      {phase === 'focus' && (
        <div className={`phase-wrap focus-phase${exiting ? ' phase-exit' : ''}`}>
          <div className="focus-graph">
            {overviewNodes.length > 0 ? (
              <NetworkGraph
                nodes={overviewNodes}
                edges={overviewEdges}
                filters={{}}
                selectedNode={focusNode?.id || null}
                centerNodeId={focusNode?.id || null}
                onNodeClick={handleNodeClick}
                onNodeHover={() => {}}
                highlightPath={[]}
              />
            ) : (
              <div className="globe-loading"><div className="globe-spinner" /><span>Building web...</span></div>
            )}
            <div className="globe-hint">
              Showing {Math.max(0, overviewNodes.length - 1)} connections · Click any node to explore its web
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
  const types = useMemo(() => [...new Set(nodes.map((node) => node.type).filter(Boolean))], [nodes])
  if (!types.length) return null

  return (
    <div className="globe-legend">
      {types.map((type) => (
        <div key={type} className="globe-legend-item">
          <span className="globe-legend-dot" style={{ background: NODE_COLORS[type] || '#888' }} />
          <span>{type.replace('_', ' ')}</span>
        </div>
      ))}
    </div>
  )
}
