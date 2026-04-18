"""
NetworkX-backed graph service with lightweight TTL caching for frequently
requested focused graph queries.
"""
from __future__ import annotations

import time
import uuid
from collections import deque
from typing import Any

import networkx as nx

from models.schemas import GraphEdge, GraphNode, GraphResponse, ShellCorpPath

_graph: nx.DiGraph = nx.DiGraph()
_CACHE_TTL_SECONDS = 3600
_cache: dict[str, tuple[float, Any]] = {}


def get_graph() -> nx.DiGraph:
    return _graph


def load_graph_from_data(nodes: list[dict], edges: list[dict]) -> None:
    global _graph
    _graph = nx.DiGraph()
    clear_cache()
    for node in nodes:
      _graph.add_node(node["id"], **node)
    for edge in edges:
        _graph.add_edge(
            edge["source"],
            edge["target"],
            key=edge.get("id", str(uuid.uuid4())),
            **{k: v for k, v in edge.items() if k not in ("source", "target")},
        )


def clear_cache() -> None:
    _cache.clear()


def get_full_graph(limit: int = 100, offset: int = 0) -> GraphResponse:
    cache_key = f"full:{limit}:{offset}"
    return _cached(cache_key, lambda: _slice_full_graph(limit, offset))


def get_neighborhood(node_id: str, depth: int = 1, max_nodes: int = 100) -> GraphResponse:
    cache_key = f"neighborhood:{node_id}:{depth}:{max_nodes}"

    def _build() -> GraphResponse:
        if node_id not in _graph:
            return GraphResponse(nodes=[], edges=[])
        subgraph = nx.ego_graph(_graph, node_id, radius=depth, undirected=True)
        return _subgraph_to_response(_limit_subgraph(subgraph, [node_id], max_nodes))

    return _cached(cache_key, _build)


def get_recent_connections(limit: int = 10, max_nodes: int = 100) -> dict[str, Any]:
    cache_key = f"recent:{limit}:{max_nodes}"

    def _build() -> dict[str, Any]:
        edges = sorted(
            _graph.edges(data=True),
            key=lambda item: item[2].get("filing_date") or item[2].get("date") or "",
            reverse=True,
        )
        chosen = []
        seeds = []
        for source, target, attrs in edges:
            if attrs.get("filing_date") or attrs.get("date"):
                chosen.append((source, target, attrs))
                seeds.extend([source, target])
            if len(chosen) >= limit:
                break

        subgraph = _focused_subgraph(seeds, max_nodes)
        response = _subgraph_to_response(subgraph)
        return {
            "mode": "recent",
            "title": "Explore Recent Connections",
            "subtitle": f"Latest {len(chosen)} filings and disclosures in the graph cache",
            "nodes": response.nodes,
            "edges": response.edges,
        }

    return _cached(cache_key, _build)


def get_follow_money(limit: int = 25, max_nodes: int = 100) -> dict[str, Any]:
    cache_key = f"follow-money:{limit}:{max_nodes}"

    def _build() -> dict[str, Any]:
        donation_edges = sorted(
            (
                (source, target, attrs)
                for source, target, attrs in _graph.edges(data=True)
                if attrs.get("type") == "DONATED_TO"
            ),
            key=lambda item: item[2].get("amount", 0) or 0,
            reverse=True,
        )[:limit]

        seeds = []
        for source, target, _attrs in donation_edges:
            seeds.extend([source, target])

        subgraph = _focused_subgraph(seeds, max_nodes)
        response = _subgraph_to_response(subgraph)
        return {
            "mode": "money",
            "title": "Follow the Money",
            "subtitle": f"Top {len(donation_edges)} donation links ranked by amount",
            "nodes": response.nodes,
            "edges": response.edges,
        }

    return _cached(cache_key, _build)


def find_shell_corp_chains(max_depth: int = 5) -> list[ShellCorpPath]:
    chains: list[ShellCorpPath] = []
    ownership_graph = nx.DiGraph(
        (u, v, d)
        for u, v, d in _graph.edges(data=True)
        if d.get("type") in ("OWNS", "AFFILIATED_WITH")
    )

    for source in list(ownership_graph.nodes):
        node_data = _graph.nodes.get(source, {})
        if node_data.get("type") not in ("organization", "shell_corp"):
            continue

        for target in list(ownership_graph.nodes):
            if source == target:
                continue
            try:
                paths = list(nx.all_simple_paths(ownership_graph, source, target, cutoff=max_depth))
            except (nx.NodeNotFound, nx.NetworkXError):
                continue

            for path in paths:
                hops = len(path) - 1
                if hops < 2:
                    continue

                llc_count = sum(
                    1
                    for node_id in path
                    if _graph.nodes.get(node_id, {}).get("is_llc", False)
                    or _graph.nodes.get(node_id, {}).get("dark_money", False)
                    or _graph.nodes.get(node_id, {}).get("type") == "shell_corp"
                )
                score = min(1.0, (hops / max_depth) * 0.5 + (llc_count / len(path)) * 0.5)
                if score >= 0.3:
                    labels = [_graph.nodes.get(node_id, {}).get("label", node_id) for node_id in path]
                    chains.append(ShellCorpPath(path=path, hops=hops, suspicion_score=round(score, 3), labels=labels))

    seen = set()
    unique = []
    for chain in sorted(chains, key=lambda item: -item.suspicion_score):
        key = tuple(chain.path)
        if key not in seen:
            seen.add(key)
            unique.append(chain)
    return unique[:50]


def trace_money_path(donor_id: str, recipient_id: str, max_hops: int = 5) -> list[ShellCorpPath]:
    if donor_id not in _graph or recipient_id not in _graph:
        return []

    paths = []
    try:
        for path in nx.all_simple_paths(_graph, donor_id, recipient_id, cutoff=max_hops):
            hops = len(path) - 1
            intermediaries = path[1:-1]
            llc_count = sum(
                1 for node_id in intermediaries
                if _graph.nodes.get(node_id, {}).get("is_llc", False)
                or _graph.nodes.get(node_id, {}).get("dark_money", False)
            )
            score = min(1.0, (hops / max_hops) * 0.6 + (llc_count / max(len(intermediaries), 1)) * 0.4)
            labels = [_graph.nodes.get(node_id, {}).get("label", node_id) for node_id in path]
            paths.append(ShellCorpPath(path=path, hops=hops, suspicion_score=round(score, 3), labels=labels))
    except (nx.NodeNotFound, nx.NetworkXError):
        return []

    return sorted(paths, key=lambda item: (-item.suspicion_score, item.hops))


def _slice_full_graph(limit: int, offset: int) -> GraphResponse:
    node_ids = list(_graph.nodes)[offset: offset + limit]
    subgraph = _graph.subgraph(node_ids).copy()
    return _subgraph_to_response(subgraph)


def _focused_subgraph(seed_ids: list[str], max_nodes: int) -> nx.DiGraph:
    unique_seeds = [seed for seed in dict.fromkeys(seed_ids) if seed in _graph]
    if not unique_seeds:
        return nx.DiGraph()

    visited = set(unique_seeds)
    order = list(unique_seeds)
    queue = deque(unique_seeds)

    while queue and len(order) < max_nodes:
        current = queue.popleft()
        neighbors = list(_graph.successors(current)) + list(_graph.predecessors(current))
        neighbors.sort(key=lambda node_id: _node_priority(node_id), reverse=True)
        for neighbor in neighbors:
            if neighbor in visited:
                continue
            visited.add(neighbor)
            order.append(neighbor)
            queue.append(neighbor)
            if len(order) >= max_nodes:
                break

    return _graph.subgraph(order).copy()


def _limit_subgraph(subgraph: nx.DiGraph, seed_ids: list[str], max_nodes: int) -> nx.DiGraph:
    if subgraph.number_of_nodes() <= max_nodes:
        return subgraph.copy()

    chosen = []
    for seed in seed_ids:
        if seed in subgraph and seed not in chosen:
            chosen.append(seed)

    remaining = [node for node in subgraph.nodes if node not in chosen]
    remaining.sort(key=lambda node_id: (_node_priority(node_id), subgraph.degree(node_id)), reverse=True)
    chosen.extend(remaining[: max(0, max_nodes - len(chosen))])
    return subgraph.subgraph(chosen).copy()


def _node_priority(node_id: str) -> float:
    attrs = _graph.nodes.get(node_id, {})
    base = {
        "representative": 5,
        "pac": 4,
        "organization": 3,
        "shell_corp": 3.5,
        "lobbyist": 2,
        "bill": 1,
    }.get(attrs.get("type"), 0)
    return base + float(_graph.degree(node_id))


def _subgraph_to_response(subgraph: nx.DiGraph) -> GraphResponse:
    nodes: list[GraphNode] = []
    edges: list[GraphEdge] = []

    for node_id, attrs in subgraph.nodes(data=True):
        nodes.append(GraphNode(
            id=node_id,
            type=attrs.get("type", "organization"),
            label=attrs.get("label", attrs.get("name", node_id)),
            data={key: value for key, value in attrs.items() if key not in ("type", "label")},
        ))

    for source, target, attrs in subgraph.edges(data=True):
        edge_id = attrs.get("id", f"{source}__{target}__{attrs.get('type', '')}")
        amount = attrs.get("amount", 0) or 0
        edges.append(GraphEdge(
            id=edge_id,
            source=source,
            target=target,
            type=attrs.get("type", "RELATED_TO"),
            weight=_normalize_amount(float(amount)) if amount else 1.0,
            data={key: value for key, value in attrs.items() if key not in ("id", "type")},
        ))

    return GraphResponse(nodes=nodes, edges=edges)


def _normalize_amount(amount: float) -> float:
    import math
    if amount <= 0:
        return 1.0
    return max(1.0, min(10.0, math.log10(amount + 1)))


def _cached(key: str, loader) -> Any:
    now = time.time()
    cached_value = _cache.get(key)
    if cached_value and now - cached_value[0] < _CACHE_TTL_SECONDS:
        return cached_value[1]

    value = loader()
    _cache[key] = (now, value)
    return value
