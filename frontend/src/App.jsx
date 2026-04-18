import { useCallback, useEffect, useState } from 'react'
import Dashboard from './components/Dashboard.jsx'
import FilterPanel from './components/FilterPanel.jsx'
import NetworkGraph from './components/NetworkGraph.jsx'
import SearchPanel from './components/SearchPanel.jsx'
import ShellCorpTrace from './components/ShellCorpTrace.jsx'
import Sidebar from './components/Sidebar.jsx'
import { useGraphData, useSearch } from './hooks/useGraphData.js'

const VIEWS = ['Graph', 'Dashboard', 'Shell Corps']

export default function App() {
  const {
    nodes,
    edges,
    loading,
    graphLoading,
    error,
    summary,
    graphMeta,
    hasGraph,
    clearGraph,
    focusNode,
    loadRecentConnections,
    loadMoneyLinks,
  } = useGraphData()
  const { query, setQuery, results, searching } = useSearch()

  const [activeView, setActiveView] = useState('Graph')
  const [selectedNode, setSelectedNode] = useState(null)
  const [filters, setFilters] = useState({})
  const [highlightPath, setHighlightPath] = useState([])
  const [leftPanelOpen, setLeftPanelOpen] = useState(true)
  const [rightPanelOpen, setRightPanelOpen] = useState(true)

  const handleNodeSelect = useCallback((node) => {
    if (!node) {
      setSelectedNode(null)
      setHighlightPath([])
      return
    }
    setSelectedNode(node)
    setHighlightPath([])
    setActiveView('Graph')
  }, [])

  const handleSearchSelect = useCallback(async (result) => {
    await focusNode(result.id)
    setSelectedNode({ id: result.id, name: result.name, type: result.type, label: result.name })
    setHighlightPath([])
    setActiveView('Graph')
  }, [focusNode])

  const handleNavigateTo = useCallback(async (node) => {
    setSelectedNode(node)
    await focusNode(node.id)
  }, [focusNode])

  const visibleNodeCount = nodes.filter((node) => {
    const entityTypes = filters.entityTypes || []
    return !entityTypes.length || entityTypes.includes(node.type)
  }).length

  const graphStatus = selectedNode
    ? `Selected: ${selectedNode.name || selectedNode.label}`
    : 'Search to explore, drag nodes to reposition, scroll to zoom'

  useEffect(() => {
    if (activeView === 'Shell Corps' && !hasGraph && !loading && !graphLoading) {
      loadMoneyLinks()
    }
  }, [activeView, graphLoading, hasGraph, loadMoneyLinks, loading])

  const shellClassName = [
    'app-shell',
    activeView === 'Graph' && !hasGraph ? 'left-closed right-closed' : '',
    activeView !== 'Graph' || leftPanelOpen ? 'left-open' : 'left-closed',
    activeView !== 'Graph' || rightPanelOpen ? 'right-open' : 'right-closed',
  ].join(' ')

  return (
    <div className={shellClassName}>
      <header className="app-header">
        <div className="logo">
          LobbyTrace <span>Political Influence Tracker</span>
        </div>

        <SearchPanel
          query={query}
          setQuery={setQuery}
          results={results}
          searching={searching}
          onSelect={handleSearchSelect}
        />

        <nav>
          {VIEWS.map((view) => (
            <button
              key={view}
              className={`nav-btn ${activeView === view ? 'active' : ''}`}
              onClick={() => setActiveView(view)}
            >
              {view}
            </button>
          ))}
        </nav>

        <div className="header-meta">
          {loading ? 'Indexing data...' : error ? `Warning: ${error}` : `${summary.nodeCount} entities indexed`}
        </div>
      </header>

      {activeView === 'Graph' && (
        <>
          <aside className={`panel-left panel-drawer ${hasGraph ? 'is-visible' : 'is-hidden'}`}>
            <FilterPanel
              filters={filters}
              onChange={setFilters}
              nodeCount={visibleNodeCount}
              edgeCount={edges.length}
            />
          </aside>

          <main className="graph-canvas">
            <button
              className={`drawer-toggle drawer-toggle-left ${hasGraph ? 'is-visible' : 'is-hidden'}`}
              onClick={() => setLeftPanelOpen((open) => !open)}
              aria-label={leftPanelOpen ? 'Collapse filters' : 'Expand filters'}
            >
              {leftPanelOpen ? 'Hide filters' : 'Show filters'}
            </button>

            <button
              className={`drawer-toggle drawer-toggle-right ${hasGraph ? 'is-visible' : 'is-hidden'}`}
              onClick={() => setRightPanelOpen((open) => !open)}
              aria-label={rightPanelOpen ? 'Collapse details' : 'Expand details'}
            >
              {rightPanelOpen ? 'Hide details' : 'Show details'}
            </button>

            {(loading || graphLoading) && <GraphSkeleton />}

            {!loading && !graphLoading && !hasGraph && (
              <LandingState
                summary={summary}
                onRecent={loadRecentConnections}
                onMoney={loadMoneyLinks}
              />
            )}

            {!loading && !graphLoading && hasGraph && (
              <>
                <NetworkGraph
                  nodes={nodes}
                  edges={edges}
                  filters={filters}
                  selectedNode={selectedNode?.id || null}
                  onNodeClick={handleNodeSelect}
                  onNodeHover={() => {}}
                  highlightPath={highlightPath}
                />

                <div className="graph-hero">
                  <div className="graph-hero-title">{graphMeta.title || 'Focused graph'}</div>
                  {graphMeta.subtitle && <div className="graph-hero-subtitle">{graphMeta.subtitle}</div>}
                </div>

                <div className={`graph-toolbar ${leftPanelOpen ? 'with-left-drawer' : ''} ${rightPanelOpen ? 'with-right-drawer' : ''}`}>
                  <button className="toolbar-btn" title="Recent connections" onClick={loadRecentConnections}>Recent</button>
                  <button className="toolbar-btn" title="Money links" onClick={loadMoneyLinks}>Money</button>
                  <button
                    className="toolbar-btn"
                    title="Clear graph"
                    onClick={() => {
                      clearGraph()
                      setSelectedNode(null)
                      setHighlightPath([])
                    }}
                  >
                    Clear
                  </button>
                </div>

                <div className="graph-status">{graphStatus}</div>
              </>
            )}
          </main>

          <aside className={`panel-right panel-drawer ${hasGraph ? 'is-visible' : 'is-hidden'}`}>
            <Sidebar
              selectedNode={selectedNode && nodes.find((node) => node.id === selectedNode.id) ? nodes.find((node) => node.id === selectedNode.id) : selectedNode}
              nodes={nodes}
              edges={edges}
              onNavigateTo={handleNavigateTo}
            />
          </aside>
        </>
      )}

      {activeView === 'Dashboard' && (
        <div style={{ gridColumn: '1 / -1', overflow: 'hidden' }}>
          <Dashboard />
        </div>
      )}

      {activeView === 'Shell Corps' && (
        <>
          <div style={{ gridColumn: '1 / 2', overflowY: 'auto', background: 'var(--bg-surface)', borderRight: '1px solid var(--border)' }}>
            <ShellCorpTrace onHighlight={setHighlightPath} />
          </div>

          <main className="graph-canvas" style={{ gridColumn: '2 / 3' }}>
            {(loading || graphLoading) ? (
              <GraphSkeleton />
            ) : (
              <>
                <NetworkGraph
                  nodes={nodes}
                  edges={edges}
                  filters={{ entityTypes: ['organization', 'shell_corp', 'representative', 'pac'] }}
                  selectedNode={selectedNode?.id || null}
                  onNodeClick={handleNodeSelect}
                  onNodeHover={() => {}}
                  highlightPath={highlightPath}
                />
                <div className="graph-status">
                  {highlightPath.length
                    ? `Highlighting ${highlightPath.length}-node chain`
                    : 'Select a chain on the left to highlight it'}
                </div>
              </>
            )}
          </main>

          <Sidebar
            selectedNode={selectedNode}
            nodes={nodes}
            edges={edges}
            onNavigateTo={handleNavigateTo}
          />
        </>
      )}
    </div>
  )
}

function LandingState({ summary, onRecent, onMoney }) {
  return (
    <section className="landing-state">
      <div className="landing-card">
        <div className="landing-eyebrow">Search-first entry</div>
        <h1>Start with a person, committee, lobbyist, or organization.</h1>
        <p>
          LobbyTrace now waits for your first move instead of dropping the full network on load.
          Search above, or use one of the guided quick starts below.
        </p>
        <div className="landing-metrics">
          <div className="landing-metric">
            <strong>{summary.nodeCount}</strong>
            <span>entities indexed</span>
          </div>
          <div className="landing-metric">
            <strong>{summary.edgeCount}</strong>
            <span>tracked connections</span>
          </div>
        </div>
      </div>

      <div className="quick-start-grid">
        <button className="quick-start-card" onClick={onRecent}>
          <span className="quick-start-kicker">Option A</span>
          <strong>Explore Recent Connections</strong>
          <p>Surface the 10 most recent disclosures and render only their immediate graph neighborhood.</p>
        </button>

        <button className="quick-start-card" onClick={onMoney}>
          <span className="quick-start-kicker">Option B</span>
          <strong>Follow the Money</strong>
          <p>Focus on the strongest current PAC-to-representative links instead of the full network.</p>
        </button>
      </div>
    </section>
  )
}

function GraphSkeleton() {
  return (
    <div className="graph-skeleton" aria-hidden="true">
      <div className="skeleton-shell skeleton-panel" />
      <div className="skeleton-shell skeleton-main">
        <div className="skeleton-pill" />
        <div className="skeleton-line line-wide" />
        <div className="skeleton-line line-mid" />
        <div className="skeleton-orbit orbit-a" />
        <div className="skeleton-orbit orbit-b" />
        <div className="skeleton-orbit orbit-c" />
      </div>
      <div className="skeleton-shell skeleton-panel" />
    </div>
  )
}
