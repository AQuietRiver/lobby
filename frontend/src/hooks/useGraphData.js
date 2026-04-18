import { useCallback, useEffect, useMemo, useState } from 'react'
import axios from 'axios'
import { MOCK_EDGES, MOCK_NODES } from '../data/mockData.js'

const USE_MOCK = import.meta.env.VITE_USE_MOCK === 'true'
const API_BASE = '/api'
const MAX_GRAPH_NODES = 100

export function useGraphData() {
  const [catalog, setCatalog] = useState({ nodes: [], edges: [] })
  const [graph, setGraph] = useState({ nodes: [], edges: [], mode: null, title: '', subtitle: '' })
  const [loading, setLoading] = useState(true)
  const [graphLoading, setGraphLoading] = useState(false)
  const [error, setError] = useState(null)

  useEffect(() => {
    let cancelled = false

    async function loadCatalog() {
      setLoading(true)
      setError(null)
      try {
        if (USE_MOCK) {
          await new Promise((resolve) => setTimeout(resolve, 220))
          if (!cancelled) {
            setCatalog({ nodes: MOCK_NODES, edges: MOCK_EDGES })
          }
        } else {
          const { data } = await axios.get(`${API_BASE}/graph/stats`)
          if (!cancelled) {
            setCatalog({
              nodes: Array.from({ length: data?.node_count || 0 }, (_, index) => ({ id: `catalog-node-${index}` })),
              edges: Array.from({ length: data?.edge_count || 0 }, (_, index) => ({ id: `catalog-edge-${index}` })),
            })
          }
        }
      } catch (err) {
        if (!cancelled) setError(err.message)
      } finally {
        if (!cancelled) setLoading(false)
      }
    }

    loadCatalog()
    return () => { cancelled = true }
  }, [])

  const summary = useMemo(() => ({
    nodeCount: catalog.nodes.length,
    edgeCount: catalog.edges.length,
  }), [catalog])

  const setFocusedGraph = useCallback((payload, fallbackTitle) => {
    const nextNodes = (payload?.nodes || []).slice(0, MAX_GRAPH_NODES).map(normalizeNode)
    const allowedIds = new Set(nextNodes.map((node) => node.id))
    const nextEdges = (payload?.edges || []).filter(
      (edge) => allowedIds.has(edge.source) && allowedIds.has(edge.target)
    )

    setGraph({
      nodes: nextNodes,
      edges: nextEdges,
      mode: payload?.mode || fallbackTitle || 'focus',
      title: payload?.title || fallbackTitle || 'Focused graph',
      subtitle: payload?.subtitle || '',
    })
  }, [])

  const clearGraph = useCallback(() => {
    setGraph({ nodes: [], edges: [], mode: null, title: '', subtitle: '' })
  }, [])

  const focusNode = useCallback(async (nodeId, depth = 1) => {
    setError(null)
    setGraphLoading(true)
    try {
      if (USE_MOCK) {
        const payload = buildMockNeighborhood(catalog.nodes, catalog.edges, nodeId, depth)
        setFocusedGraph(
          {
            ...payload,
            mode: 'search',
            title: payload.nodes[0]?.name || payload.nodes[0]?.label || 'Search result',
            subtitle: `Expanded to ${payload.nodes.length} connected entities`,
          },
          'Search result'
        )
      } else {
        const { data } = await axios.get(`${API_BASE}/graph/node/${nodeId}`, { params: { depth } })
        setFocusedGraph(
          {
            ...data,
            mode: 'search',
            title: data.nodes?.[0]?.label || 'Search result',
            subtitle: `Expanded to ${data.nodes?.length || 0} connected entities`,
          },
          'Search result'
        )
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setGraphLoading(false)
    }
  }, [catalog.edges, catalog.nodes, setFocusedGraph])

  const loadRecentConnections = useCallback(async () => {
    setError(null)
    setGraphLoading(true)
    try {
      if (USE_MOCK) {
        setFocusedGraph(buildMockRecentConnections(catalog.nodes, catalog.edges), 'Explore Recent Connections')
      } else {
        const { data } = await axios.get(`${API_BASE}/graph/recent-connections`, {
          params: { limit: 10, max_nodes: MAX_GRAPH_NODES },
        })
        setFocusedGraph({ ...data, mode: 'recent' }, 'Explore Recent Connections')
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setGraphLoading(false)
    }
  }, [catalog.edges, catalog.nodes, setFocusedGraph])

  const loadMoneyLinks = useCallback(async () => {
    setError(null)
    setGraphLoading(true)
    try {
      if (USE_MOCK) {
        setFocusedGraph(buildMockMoneyLinks(catalog.nodes, catalog.edges), 'Follow the Money')
      } else {
        const { data } = await axios.get(`${API_BASE}/graph/follow-money`, {
          params: { limit: 25, max_nodes: MAX_GRAPH_NODES },
        })
        setFocusedGraph({ ...data, mode: 'money' }, 'Follow the Money')
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setGraphLoading(false)
    }
  }, [catalog.edges, catalog.nodes, setFocusedGraph])

  return {
    nodes: graph.nodes,
    edges: graph.edges,
    loading,
    graphLoading,
    error,
    summary,
    graphMeta: { mode: graph.mode, title: graph.title, subtitle: graph.subtitle },
    hasGraph: graph.nodes.length > 0,
    clearGraph,
    focusNode,
    loadRecentConnections,
    loadMoneyLinks,
  }
}

export function useSearch() {
  const [query, setQuery] = useState('')
  const [results, setResults] = useState([])
  const [searching, setSearching] = useState(false)

  useEffect(() => {
    if (query.length < 2) {
      setResults([])
      return
    }

    const timer = setTimeout(async () => {
      setSearching(true)
      try {
        if (USE_MOCK) {
          const q = query.toLowerCase()
          const matched = [...MOCK_NODES]
            .filter((node) => node.name.toLowerCase().includes(q))
            .slice(0, 10)
            .map((node) => ({
              id: node.id,
              type: node.type,
              name: node.name,
              description: buildDesc(node),
            }))
          setResults(matched)
        } else {
          const { data } = await axios.get(`${API_BASE}/search`, { params: { q: query } })
          setResults(data)
        }
      } catch (_err) {
        setResults([])
      } finally {
        setSearching(false)
      }
    }, 250)

    return () => clearTimeout(timer)
  }, [query])

  return { query, setQuery, results, searching }
}

function normalizeNode(node) {
  if ('data' in node) {
    return { ...node.data, id: node.id, type: node.type, label: node.label }
  }
  return node
}

function buildMockNeighborhood(nodes, edges, nodeId, depth = 1) {
  const allowed = new Set([nodeId])
  let frontier = new Set([nodeId])

  for (let step = 0; step < depth; step += 1) {
    const next = new Set()
    for (const edge of edges) {
      if (frontier.has(edge.source)) next.add(edge.target)
      if (frontier.has(edge.target)) next.add(edge.source)
    }
    for (const id of next) allowed.add(id)
    frontier = next
  }

  const focusedNodes = nodes.filter((node) => allowed.has(node.id))
  const focusedEdges = edges.filter((edge) => allowed.has(edge.source) && allowed.has(edge.target))
  return { nodes: focusedNodes, edges: focusedEdges }
}

function buildMockRecentConnections(nodes, edges) {
  const recentEdges = [...edges]
    .filter((edge) => edge.filing_date || edge.date)
    .sort((a, b) => new Date(b.filing_date || b.date) - new Date(a.filing_date || a.date))
    .slice(0, 10)

  const nodeIds = new Set()
  recentEdges.forEach((edge) => {
    nodeIds.add(edge.source)
    nodeIds.add(edge.target)
  })

  return {
    mode: 'recent',
    title: 'Explore Recent Connections',
    subtitle: 'The newest lobbying disclosures and donation links in the current dataset',
    nodes: nodes.filter((node) => nodeIds.has(node.id)),
    edges: recentEdges,
  }
}

function buildMockMoneyLinks(nodes, edges) {
  const strongestEdges = [...edges]
    .filter((edge) => edge.type === 'DONATED_TO')
    .sort((a, b) => (b.amount || 0) - (a.amount || 0))
    .slice(0, 25)

  const nodeIds = new Set()
  strongestEdges.forEach((edge) => {
    nodeIds.add(edge.source)
    nodeIds.add(edge.target)
  })

  return {
    mode: 'money',
    title: 'Follow the Money',
    subtitle: 'Top donation links in the latest filing cycle from the currently loaded dataset',
    nodes: nodes.filter((node) => nodeIds.has(node.id)),
    edges: strongestEdges,
  }
}

function buildDesc(node) {
  if (node.type === 'lobbyist') return `Lobbyist at ${node.firm || 'unknown firm'}`
  if (node.type === 'representative') return `${node.party}-${node.state}, ${node.chamber}`
  if (node.type === 'bill') return node.title || ''
  if (node.type === 'pac') return `PAC - $${(node.total_raised || 0).toLocaleString()} raised`
  return `${node.industry || ''} ${node.is_llc ? '(LLC)' : ''}`.trim()
}
