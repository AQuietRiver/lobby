import { lazy, Suspense, useCallback, useDeferredValue, useEffect, useMemo, useRef, useState } from 'react'
import axios from 'axios'
import FilterScreen, { matchesIndustry, CATEGORIES, INDUSTRIES } from './components/FilterScreen.jsx'
import SearchPanel from './components/SearchPanel.jsx'
import TraceBar from './components/TraceBar.jsx'
import { useSearch } from './hooks/useGraphData.js'

const API_BASE = '/api'
const FlowOverview = lazy(() => import('./components/FlowOverview.jsx'))
const Globe3D = lazy(() => import('./components/Globe3D.jsx'))
const NetworkGraph = lazy(() => import('./components/NetworkGraph.jsx'))
const RepDetail = lazy(() => import('./components/RepDetail.jsx'))

function buildCategoryGraph(allNodes, allEdges, categories = [], industries = []) {
  const filterFns = categories.map((category) => category.filter)
  const nodeMap = new Map(allNodes.map((node) => [node.id, node]))
  const hasEntityFilter = filterFns.length > 0
  const hasIndustryFilter = industries.length > 0
  const nodeIndustryMatches = new Map()
  allNodes.forEach((node) => {
    nodeIndustryMatches.set(
      node.id,
      !hasIndustryFilter || industries.some((industry) => matchesIndustry(node, industry)),
    )
  })

  const edgeMatchesIndustry = (edge) => {
    if (!hasIndustryFilter) return true
    const source = nodeMap.get(edge.source)
    const target = nodeMap.get(edge.target)
    const edgeText = [
      edge.issue_area,
      edge.description,
      edge.details,
      edge.purpose,
      edge.source_dataset,
    ].filter(Boolean).join(' ').toLowerCase()
    return industries.some((industry) => {
      if (source && nodeIndustryMatches.get(source.id)) return true
      if (target && nodeIndustryMatches.get(target.id)) return true
      return industry.terms.some((term) => edgeText.includes(term))
    })
  }

  const seed = new Set(
    allNodes
      .filter((node) => {
        const categoryMatch = !hasEntityFilter || filterFns.some((fn) => fn(node))
        const industryMatch = nodeIndustryMatches.get(node.id)
        return categoryMatch && industryMatch
      })
      .map((node) => node.id)
  )
  const included = new Set(seed)
  allEdges.forEach((edge) => {
    if (!edgeMatchesIndustry(edge)) return
    if (seed.has(edge.source)) included.add(edge.target)
    if (seed.has(edge.target)) included.add(edge.source)
  })
  return {
    nodes: allNodes.filter((node) => included.has(node.id)),
    edges: allEdges.filter((edge) => included.has(edge.source) && included.has(edge.target) && edgeMatchesIndustry(edge)),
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

const MAX_WEB_NODES = 70
const NODE_CAP = 60

const CONTEXT_EDGE_TYPES = {
  representative:    new Set(['DONATED_TO', 'VOTED_FOR', 'VOTED_AGAINST', 'ABSTAINED', 'LOBBIED_FOR', 'PAID_TO_LOBBY']),
  organization:      new Set(['DONATED_TO', 'PAID_TO_LOBBY', 'OWNS', 'AFFILIATED_WITH', 'INFLUENCES_BILL', 'WON_CONTRACT']),
  shell_corp:        new Set(['DONATED_TO', 'OWNS', 'AFFILIATED_WITH', 'FILED_BY', 'WON_CONTRACT']),
  pac:               new Set(['DONATED_TO', 'INFLUENCES_BILL', 'BACKS_BILL']),
  bill:              new Set(['VOTED_FOR', 'VOTED_AGAINST', 'ABSTAINED', 'INFLUENCES_BILL', 'BACKS_BILL', 'LOBBIED_FOR']),
  lobbyist:          new Set(['LOBBIED_FOR', 'PAID_TO_LOBBY', 'INFLUENCES_BILL', 'REPRESENTS']),
  donor:             new Set(['DONATED_TO', 'INFLUENCES_BILL']),
  foreign_principal: new Set(['REPRESENTS']),
  contract:          new Set(['WON_CONTRACT']),
}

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

function rankAndCap(nodes, edges, limit) {
  if (nodes.length <= limit) return nodes

  const stats = new Map()
  nodes.forEach((n) => stats.set(n.id, { money: 0, weightedEdges: 0, mostRecent: 0 }))

  edges.forEach((e) => {
    const amount = Number(e.amount || 0)
    const ts = Date.parse(e.date || e.filing_date || '') || 0
    const weight = EDGE_PRIORITY[e.type] || 1
    for (const id of [e.source, e.target]) {
      const s = stats.get(id)
      if (!s) continue
      s.money += amount
      s.weightedEdges += weight
      if (ts > s.mostRecent) s.mostRecent = ts
    }
  })

  let maxMoney = 1
  let maxEdges = 1
  let minTs = Infinity
  let maxTs = 0
  stats.forEach((s) => {
    if (s.money > maxMoney) maxMoney = s.money
    if (s.weightedEdges > maxEdges) maxEdges = s.weightedEdges
    if (s.mostRecent > 0 && s.mostRecent < minTs) minTs = s.mostRecent
    if (s.mostRecent > maxTs) maxTs = s.mostRecent
  })
  const tsRange = maxTs - (minTs === Infinity ? maxTs : minTs) || 1

  return nodes
    .map((n) => {
      const s = stats.get(n.id) || {}
      const moneyScore = Math.log1p(s.money || 0) / Math.log1p(maxMoney) * 50
      const influence  = (s.weightedEdges || 0) / maxEdges * 30
      const recency    = s.mostRecent ? ((s.mostRecent - (minTs === Infinity ? maxTs : minTs)) / tsRange) * 20 : 0
      return { node: n, score: moneyScore + influence + recency }
    })
    .sort((a, b) => b.score - a.score)
    .slice(0, limit)
    .map((s) => s.node)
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
  const [activeScope, setActiveScope] = useState({ categories: [], industries: [] })
  const [focusNode, setFocusNode] = useState(null)
  const [detailNode, setDetailNode] = useState(null)
  const [selectedOverviewNode, setSelectedOverviewNode] = useState(null)
  const [selectedOverviewEdge, setSelectedOverviewEdge] = useState(null)
  const [hoveredNode, setHoveredNode] = useState(null)
  const [mousePos, setMousePos] = useState({ x: 0, y: 0 })
  const [overviewMode, setOverviewMode] = useState('flow')
  const [overviewSearchText, setOverviewSearchText] = useState('')
  const deferredOverviewSearchText = useDeferredValue(overviewSearchText)
  const [traceMode, setTraceMode] = useState(false)
  const [traceSourceNode, setTraceSourceNode] = useState(null)
  const [tracePath, setTracePath] = useState([])
  const [traceTrails, setTraceTrails] = useState(null)
  const [traceLoading, setTraceLoading] = useState(false)
  const [graphUpdatedAt, setGraphUpdatedAt] = useState(null)
  const loadedRef = useRef(false)
  const restoredRef = useRef(false)

  // Fetch graph freshness from /health once on mount
  useEffect(() => {
    axios.get(`${API_BASE}/../health`).then((res) => {
      const ts = res.data?.graph?.updated_at
      if (ts) setGraphUpdatedAt(new Date(ts))
    }).catch(() => {})
  }, [])

  // Restore phase/node/scope from URL once graph data is ready
  useEffect(() => {
    if (dataLoading || restoredRef.current || !allNodes.length) return
    restoredRef.current = true
    const params = new URLSearchParams(window.location.search)
    const p = params.get('p')
    if (p === 'focus') {
      const node = allNodes.find((n) => n.id === params.get('n'))
      if (node) { setPhase('focus'); setFocusNode(node); setDetailNode(node) }
    } else if (p === 'globe') {
      const catIds = (params.get('c') || '').split(',').filter(Boolean)
      const indIds = (params.get('i') || '').split(',').filter(Boolean)
      const categories = CATEGORIES.filter((c) => catIds.includes(c.id))
      const industries = INDUSTRIES.filter((i) => indIds.includes(i.id))
      if (categories.length) { setActiveScope({ categories, industries }); setPhase('globe') }
    }
  }, [dataLoading, allNodes])

  // Keep URL in sync with current phase/node/scope
  useEffect(() => {
    if (dataLoading) return
    const params = new URLSearchParams()
    if (phase === 'focus' && focusNode) {
      params.set('p', 'focus')
      params.set('n', focusNode.id)
    } else if (phase === 'globe') {
      params.set('p', 'globe')
      const catIds = activeScope.categories.map((c) => c.id).filter((id) => !id.startsWith('_'))
      const indIds = activeScope.industries.map((i) => i.id)
      if (catIds.length) params.set('c', catIds.join(','))
      if (indIds.length) params.set('i', indIds.join(','))
    }
    const qs = params.toString()
    history.replaceState(null, '', qs ? `${window.location.pathname}?${qs}` : window.location.pathname)
  }, [phase, focusNode, activeScope, dataLoading])

  useEffect(() => {
    if (loadedRef.current) return
    loadedRef.current = true

    const PAGE_SIZE = 5000
    const MAX_OFFSET = 50000
    const CONCURRENT_PAGES = 4

    async function loadGraph() {
      try {
        const pages = []
        for (let offset = 0; offset < MAX_OFFSET;) {
          const offsets = []
          for (let i = 0; i < CONCURRENT_PAGES && offset < MAX_OFFSET; i += 1) {
            offsets.push(offset)
            offset += PAGE_SIZE
          }

          const batch = await Promise.all(
            offsets.map((pageOffset) => axios.get(`${API_BASE}/graph/full`, {
              params: { limit: PAGE_SIZE, offset: pageOffset },
            })),
          )
          pages.push(...batch)
          if (batch.some((page) => (page.data?.nodes || []).length < PAGE_SIZE)) break
        }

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
            mergedEdges.push({
              ...edge,
              ...(edge.data || {}),
            })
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

  // Expensive category graph — cached independently of phase/focusNode so
  // globe→focus→globe doesn't recompute it from scratch.
  const categoryGraph = useMemo(() => {
    if (!allNodes.length || !activeScope.categories.length) return { nodes: [], edges: [] }
    return buildCategoryGraph(allNodes, allEdges, activeScope.categories, activeScope.industries)
  }, [activeScope, allNodes, allEdges])

  // Step 1: full category-filtered or neighborhood graph (no cap)
  const rawOverviewGraph = useMemo(() => {
    if (phase === 'filter' || !allNodes.length) return { nodes: [], edges: [] }
    if (phase === 'focus' && focusNode) return buildNodeNeighborhood(allNodes, allEdges, focusNode.id)
    return categoryGraph
  }, [phase, focusNode, categoryGraph, allNodes, allEdges])

  // Step 2: for globe phase apply name filter + composite ranking + cap
  const { overviewNodes, overviewEdges, totalOverviewCount } = useMemo(() => {
    const { nodes: rawNodes, edges: rawEdges } = rawOverviewGraph
    if (phase !== 'globe') {
      return { overviewNodes: rawNodes, overviewEdges: rawEdges, totalOverviewCount: rawNodes.length }
    }
    const text = deferredOverviewSearchText.toLowerCase().trim()
    const textFiltered = text
      ? rawNodes.filter((n) => (n.label || n.name || '').toLowerCase().includes(text))
      : rawNodes
    const total = textFiltered.length
    const ranked = rankAndCap(textFiltered, rawEdges, NODE_CAP)
    const rankedIds = new Set(ranked.map((n) => n.id))
    const edges = rawEdges.filter((e) => rankedIds.has(e.source) && rankedIds.has(e.target))
    return { overviewNodes: ranked, overviewEdges: edges, totalOverviewCount: total }
  }, [rawOverviewGraph, deferredOverviewSearchText, phase])

  const contextFilteredEdges = useMemo(() => {
    const allowed = selectedOverviewNode ? CONTEXT_EDGE_TYPES[selectedOverviewNode.type] : null
    if (!allowed) return overviewEdges
    return overviewEdges.filter((edge) => allowed.has(edge.type))
  }, [selectedOverviewNode, overviewEdges])

  const transitionTo = useCallback((nextPhase, options = {}) => {
    setExiting(true)
    setHoveredNode(null)
    setSelectedOverviewNode(null)
    setSelectedOverviewEdge(null)
    setTraceMode(false)
    setTraceSourceNode(null)
    setTracePath([])
    setTraceTrails(null)
    setOverviewSearchText('')
    setTimeout(() => {
      if (options.scope !== undefined) setActiveScope(options.scope)
      if (options.focusNode !== undefined) setFocusNode(options.focusNode)
      if (options.detailNode !== undefined) setDetailNode(options.detailNode)
      setPhase(nextPhase)
      setExiting(false)
    }, 200)
  }, [])

  const handleExplore = useCallback((scope) => transitionTo('globe', { scope }), [transitionTo])

  const handleJumpToNode = useCallback(
    (node) => { if (node) transitionTo('focus', { focusNode: node, detailNode: node }) },
    [transitionTo],
  )

  const handleSpotlightBills = useCallback(
    (billNodeIds) => {
      if (!billNodeIds?.length) return
      const seedSet = new Set(billNodeIds)
      // Expand to immediate neighbors so the overview shows context, not just isolated bill nodes
      const expandedIds = new Set(billNodeIds)
      for (const e of allEdges) {
        if (seedSet.has(e.source)) expandedIds.add(e.target)
        if (seedSet.has(e.target)) expandedIds.add(e.source)
      }
      const spotlightFilter = { id: '_spotlight_bills', filter: (n) => expandedIds.has(n.id) }
      transitionTo('globe', { scope: { categories: [spotlightFilter], industries: [] } })
    },
    [allEdges, transitionTo],
  )
  const handleNodeClick = useCallback((node) => {
    if (!node) {
      if (!traceSourceNode) setDetailNode(null)
      return
    }
    // When trace mode is active and a second node is clicked, fetch the trail
    if (traceSourceNode && node.id !== traceSourceNode.id) {
      setTraceLoading(true)
      setTraceTrails(null)
      axios.get(`${API_BASE}/graph/money-trail-details`, {
        params: { donor_id: traceSourceNode.id, recipient_id: node.id, max_hops: 5 },
      }).then((response) => {
        const trails = response.data || []
        setTraceTrails(trails)
        setTracePath(trails[0]?.path || [])
      }).catch(() => {
        setTraceTrails([])
        setTracePath([])
      }).finally(() => {
        setTraceLoading(false)
        setTraceSourceNode(null)
      })
      return
    }
    transitionTo('focus', { focusNode: node, detailNode: node })
  }, [traceSourceNode, transitionTo])

  const handleStartTrace = useCallback((node) => {
    setTraceSourceNode(node)
    setTraceTrails(null)
    setTracePath([])
  }, [])
  const handleOverviewNodeClick = useCallback((node) => {
    setSelectedOverviewNode((current) => (current?.id === node?.id ? null : node))
    setSelectedOverviewEdge(null)
    setTraceMode(false)
  }, [])
  const handleOverviewEdgeClick = useCallback((edge) => {
    setSelectedOverviewEdge((current) => (current?.id === edge?.id ? null : edge))
    if (edge) setSelectedOverviewNode(null)
    setTraceMode(false)
  }, [])
  const handleBackToOverview = useCallback(
    () => transitionTo('globe', { focusNode: null, detailNode: null }),
    [transitionTo],
  )
  const handleBackToFilter = useCallback(
    () => transitionTo('filter', { focusNode: null, detailNode: null, scope: { categories: [], industries: [] } }),
    [transitionTo],
  )
  const handleBack = useCallback(() => {
    if (phase === 'focus') {
      // If there's no active scope (e.g. arrived via spotlight jump), go straight to filter
      if (activeScope.categories.length > 0) {
        handleBackToOverview()
      } else {
        handleBackToFilter()
      }
      return
    }
    if (phase === 'globe') {
      handleBackToFilter()
    }
  }, [phase, activeScope, handleBackToFilter, handleBackToOverview])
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
    if (phase === 'globe') {
      return [...activeScope.categories, ...activeScope.industries].map((item) => item.label).join(' + ')
    }
    if (phase === 'focus') return focusNode?.label || focusNode?.name || '...'
    return ''
  }, [phase, activeScope, focusNode])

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
          <button className="home-btn" onClick={handleBack} title="Go back">
            <span aria-hidden="true">←</span>
          </button>

          <div className="logo">LobbyTrace <span>Political Influence Tracker</span></div>

          <CopyLinkButton />

          <nav className="globe-breadcrumb">
            <button className="crumb-btn" onClick={handleBackToFilter}>Filter</button>
            {phase === 'focus' && activeScope.categories.length > 0 && (
              <>
                <span className="crumb-sep">{'>'}</span>
                <button className="crumb-btn" onClick={handleBackToOverview}>
                  {[...activeScope.categories, ...activeScope.industries].map((item) => item.label).join(' + ')}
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
              <input
                className="overview-refine-input"
                type="search"
                placeholder="Refine by name..."
                value={overviewSearchText}
                onChange={(e) => setOverviewSearchText(e.target.value)}
                aria-label="Filter overview by name"
              />
            </div>
          )}

          <div className="header-meta">
            {overviewNodes.length > 0 && phase === 'globe'
              ? totalOverviewCount > NODE_CAP
                ? `Top ${overviewNodes.length} of ${totalOverviewCount} - ${contextFilteredEdges.length} edges`
                : `${overviewNodes.length} nodes - ${contextFilteredEdges.length} edges`
              : overviewNodes.length > 0
                ? `${overviewNodes.length} nodes - ${contextFilteredEdges.length} edges`
                : ''}
            {graphUpdatedAt && (
              <span className="freshness-badge" title={`Graph rebuilt ${graphUpdatedAt.toLocaleString()}`}>
                Data as of {graphUpdatedAt.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })}
              </span>
            )}
          </div>
        </header>
      )}

      {phase === 'filter' && (
        <div className={`phase-wrap${exiting ? ' phase-exit' : ''}`}>
          <FilterScreen
            nodes={allNodes}
            edges={allEdges}
            loading={dataLoading}
            onExplore={handleExplore}
            onJumpToNode={handleJumpToNode}
            onSpotlightBills={handleSpotlightBills}
            graphUpdatedAt={graphUpdatedAt}
          />
          {dataError && <div className="app-load-error">{dataError}</div>}
        </div>
      )}

      {phase === 'globe' && (
        <div className={`phase-wrap${exiting ? ' phase-exit' : ''}`}>
          <div className="globe-view" onMouseMove={handleOverviewMouseMove}>
            <Suspense fallback={<GraphLoading label="Loading overview..." />}>
              {overviewNodes.length > 0 ? (
                overviewMode === 'flow'
                  ? (
                    <FlowOverview
                      nodes={overviewNodes}
                      edges={contextFilteredEdges}
                      selectedNodeId={selectedOverviewNode?.id || null}
                      selectedEdgeId={selectedOverviewEdge?.id || null}
                      traceDepth={traceMode ? 3 : 1}
                      onNodeClick={handleOverviewNodeClick}
                      onEdgeClick={handleOverviewEdgeClick}
                      onNodeHover={setHoveredNode}
                    />
                  )
                  : <Globe3D nodes={overviewNodes} edges={contextFilteredEdges} onNodeClick={handleNodeClick} onNodeHover={setHoveredNode} />
              ) : (
                <GraphLoading label="Building overview..." />
              )}
            </Suspense>

            <div className="globe-hint">
              {overviewMode === 'flow'
                ? 'Click a node to highlight its flows. Click a line to inspect the money or influence behind it.'
                : 'Sphere view is still available if you want the 3D overview. Drag to rotate, scroll to zoom, click a node to open its web.'}
            </div>

            <GlobeLegend nodes={overviewNodes} />

            {hoveredNode && (
              <div className="globe-tooltip" style={{ left: mousePos.x, top: mousePos.y }}>
                {hoveredNode.label || hoveredNode.name || hoveredNode.id}
              </div>
            )}

            {overviewMode === 'flow' && (selectedOverviewNode || selectedOverviewEdge) && (
              <SelectionPanel
                selectedNode={selectedOverviewNode}
                selectedEdge={selectedOverviewEdge}
                nodes={overviewNodes}
                edges={contextFilteredEdges}
                traceMode={traceMode}
                onToggleTrace={() => setTraceMode((current) => !current)}
                onExploreNode={handleNodeClick}
                onNavigateTo={handleNavigateTo}
                onClear={() => {
                  setSelectedOverviewNode(null)
                  setSelectedOverviewEdge(null)
                  setTraceMode(false)
                }}
              />
            )}
          </div>
        </div>
      )}

      {phase === 'focus' && (
        <div className={`phase-wrap focus-phase${exiting ? ' phase-exit' : ''}`}>
          <div className="focus-graph">
            {(traceSourceNode || traceTrails !== null || traceLoading) && (
              <TraceBar
                sourceNode={traceSourceNode}
                trails={traceTrails}
                loading={traceLoading}
                onCancel={() => { setTraceSourceNode(null); setTraceTrails(null); setTracePath([]) }}
                onClear={() => { setTraceTrails(null); setTracePath([]) }}
              />
            )}
            <Suspense fallback={<GraphLoading label="Loading web..." />}>
              {overviewNodes.length > 0 ? (
                <NetworkGraph
                  nodes={overviewNodes}
                  edges={overviewEdges}
                  filters={{}}
                  selectedNode={focusNode?.id || null}
                  centerNodeId={focusNode?.id || null}
                  onNodeClick={handleNodeClick}
                  onNodeHover={() => {}}
                  highlightPath={tracePath}
                />
              ) : (
                <GraphLoading label="Building web..." />
              )}
            </Suspense>
            <div className="globe-hint">
              {traceSourceNode
                ? `Tracing from ${traceSourceNode.label || traceSourceNode.name} - click any node to trace the path`
                : `Showing ${Math.max(0, overviewNodes.length - 1)} connections - Click any node to explore its web`}
            </div>
          </div>

          <div className={`rep-detail-panel${detailNode ? ' is-open' : ''}`}>
            <Suspense fallback={null}>
              <RepDetail
                node={detailNode}
                nodes={allNodes}
                edges={allEdges}
                onClose={() => setDetailNode(null)}
                onNavigateTo={handleNavigateTo}
                onStartTrace={handleStartTrace}
              />
            </Suspense>
          </div>
        </div>
      )}
    </div>
  )
}

function GraphLoading({ label }) {
  return <div className="globe-loading"><div className="globe-spinner" /><span>{label}</span></div>
}

function CopyLinkButton() {
  const [copied, setCopied] = useState(false)
  const handleCopy = () => {
    navigator.clipboard.writeText(window.location.href).then(() => {
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    })
  }
  return (
    <button className="copy-link-btn" onClick={handleCopy} title="Copy link to this view">
      {copied ? '✓ Copied' : '⎘ Share'}
    </button>
  )
}

function SelectionPanel({
  selectedNode,
  selectedEdge,
  nodes,
  edges,
  traceMode,
  onToggleTrace,
  onExploreNode,
  onNavigateTo,
  onClear,
}) {
  const nodeMap = useMemo(() => new Map(nodes.map((node) => [node.id, node])), [nodes])
  const selectedConnections = useMemo(() => {
    if (!selectedNode) return []
    return edges
      .filter((edge) => edge.source === selectedNode.id || edge.target === selectedNode.id)
      .sort((a, b) => edgeSortScore(b) - edgeSortScore(a))
  }, [edges, selectedNode])

  const moneyConnections = selectedConnections.filter((edge) => edge.type === 'DONATED_TO' || edge.type === 'PAID_TO_LOBBY')
  const billConnections = selectedConnections.filter((edge) => ['INFLUENCES_BILL', 'BACKS_BILL', 'HAS_REPORT', 'VOTED_FOR', 'VOTED_AGAINST', 'ABSTAINED'].includes(edge.type))
  const namedDonorConnections = selectedConnections.filter((edge) => {
    const source = nodeMap.get(edge.source)
    const target = nodeMap.get(edge.target)
    return source?.type === 'donor' || target?.type === 'donor' || edge.donor_name
  })

  if (selectedEdge) {
    const source = nodeMap.get(selectedEdge.source)
    const target = nodeMap.get(selectedEdge.target)
    const isMoney = selectedEdge.amount || selectedEdge.type === 'DONATED_TO' || selectedEdge.type === 'PAID_TO_LOBBY'
    const sourceLabel = source?.label || source?.name || selectedEdge.source
    const targetLabel = target?.label || target?.name || selectedEdge.target

    return (
      <aside className="overview-selection-panel">
        <PanelHeader eyebrow="Selected flow" title={`${sourceLabel} → ${targetLabel}`} meta={selectedEdge.type?.replaceAll('_', ' ')} onClear={onClear} />
        <div className="selection-metric-grid">
          <Metric label={isMoney ? 'Money' : 'Weight'} value={selectedEdge.amount ? formatMoney(selectedEdge.amount) : selectedEdge.weight?.toFixed?.(1) || 'Linked'} />
          <Metric label="Source" value={selectedEdge.source_dataset || 'Graph'} />
        </div>
        <ConnectionFact label="Purpose" value={selectedEdge.purpose || selectedEdge.description || selectedEdge.details} />
        <ConnectionFact label="Issue" value={selectedEdge.issue_area || selectedEdge.report_type} />
        <ConnectionFact label="Date" value={selectedEdge.date || selectedEdge.filing_date} />
        <ConnectionFact label="Named donor" value={selectedEdge.donor_name} />
        <ConnectionFact label="Employer" value={selectedEdge.donor_employer || selectedEdge.via_committee_name} />
        <ConnectionFact label="Record ID" value={selectedEdge.source_record_id} />
        <div className="overview-selection-panel__actions">
          {source && <button className="overview-selection-panel__secondary" onClick={() => onNavigateTo?.(source)}>Open source</button>}
          {target && <button className="overview-selection-panel__primary" onClick={() => onNavigateTo?.(target)}>Open target</button>}
        </div>
      </aside>
    )
  }

  if (!selectedNode) return null

  return (
    <aside className="overview-selection-panel">
      <PanelHeader
        eyebrow="Selected entity"
        title={selectedNode.label || selectedNode.name || selectedNode.id}
        meta={[
          String(selectedNode.type || 'entity').replace('_', ' '),
          selectedNode.policy_area,
          selectedNode.firm,
          selectedNode.industry,
        ].filter(Boolean).join(' · ')}
        onClear={onClear}
      />
      <div className="selection-metric-grid">
        <Metric label="Connections" value={selectedConnections.length.toLocaleString()} />
        <Metric label="Money flows" value={moneyConnections.length.toLocaleString()} />
        <Metric label="Bill links" value={billConnections.length.toLocaleString()} />
        <Metric label="Named donors" value={namedDonorConnections.length.toLocaleString()} />
      </div>
      <ConnectionList title="Money and gifts" edges={moneyConnections} nodeMap={nodeMap} selectedNode={selectedNode} onNavigateTo={onNavigateTo} />
      <ConnectionList title="Bills and influence" edges={billConnections} nodeMap={nodeMap} selectedNode={selectedNode} onNavigateTo={onNavigateTo} />
      <ConnectionList title="Named individual donors" edges={namedDonorConnections} nodeMap={nodeMap} selectedNode={selectedNode} onNavigateTo={onNavigateTo} />
      <div className="overview-selection-panel__actions">
        <button className="overview-selection-panel__secondary" onClick={onToggleTrace}>
          {traceMode ? 'Hide influence path' : 'Trace influence path'}
        </button>
        <button className="overview-selection-panel__primary" onClick={() => onExploreNode?.(selectedNode)}>
          Open full web
        </button>
      </div>
    </aside>
  )
}

function PanelHeader({ eyebrow, title, meta, onClear }) {
  return (
    <>
      <div className="overview-selection-panel__topline">
        <div className="overview-selection-panel__eyebrow">{eyebrow}</div>
        <button className="overview-selection-panel__clear" onClick={onClear} aria-label="Clear selection">×</button>
      </div>
      <div className="overview-selection-panel__title">{title}</div>
      {meta && <div className="overview-selection-panel__meta">{meta}</div>}
    </>
  )
}

function Metric({ label, value }) {
  return (
    <div className="selection-metric">
      <strong>{value}</strong>
      <span>{label}</span>
    </div>
  )
}

function ConnectionFact({ label, value }) {
  if (!value) return null
  return (
    <div className="connection-fact">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  )
}

function ConnectionList({ title, edges, nodeMap, selectedNode, onNavigateTo }) {
  if (!edges.length) return null
  return (
    <div className="selection-list">
      <div className="selection-list__title">{title}</div>
      {edges.slice(0, 8).map((edge) => {
        const otherId = edge.source === selectedNode.id ? edge.target : edge.source
        const other = nodeMap.get(otherId)
        const label = other?.label || other?.name || otherId
        const amount = edge.amount ? formatMoney(edge.amount) : null
        return (
          <button key={edge.id} className="selection-list__row" onClick={() => other && onNavigateTo?.(other)}>
            <span>
              <strong>{label}</strong>
              <small>{[edge.type?.replaceAll('_', ' '), edge.issue_area, edge.date || edge.filing_date].filter(Boolean).join(' · ')}</small>
            </span>
            {amount && <em>{amount}</em>}
          </button>
        )
      })}
    </div>
  )
}

function edgeSortScore(edge) {
  const typeWeight = {
    DONATED_TO: 10,
    PAID_TO_LOBBY: 10,
    INFLUENCES_BILL: 8,
    BACKS_BILL: 8,
    LOBBIED_FOR: 7,
    TARGETS: 6,
  }[edge.type] || 1
  return typeWeight * 1_000_000 + Number(edge.amount || 0)
}

function formatMoney(value) {
  const amount = Number(value || 0)
  if (!amount) return ''
  if (Math.abs(amount) >= 1_000_000) return `$${(amount / 1_000_000).toFixed(1)}M`
  if (Math.abs(amount) >= 1_000) return `$${Math.round(amount / 1_000)}K`
  return `$${amount.toLocaleString()}`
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
