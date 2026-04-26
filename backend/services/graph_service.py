"""
NetworkX-backed graph service with lightweight TTL caching.
Supports loading the in-memory graph from either PostgreSQL or legacy
nodes/edges payloads.
"""
from __future__ import annotations

import time
import uuid
from collections import deque, defaultdict
from typing import Any

import networkx as nx
from sqlalchemy import select

from models.entities import (
    Bill,
    CongressionalReport,
    HouseFinancialDisclosure,
    Lobbyist,
    Organization,
    PACCommittee,
    Representative,
)
from models.relationships import (
    BillReportLink,
    Donation,
    LobbyingActivity,
    LobbyistPACLink,
    Ownership,
    RepresentativeDisclosureLink,
    Vote,
)
from models.schemas import GraphEdge, GraphNode, GraphResponse, MoneyTrail, MoneyTrailSegment, ShellCorpPath

_graph: nx.DiGraph = nx.DiGraph()
_CACHE_TTL_SECONDS = 3600
_cache: dict[str, tuple[float, Any]] = {}


def get_graph() -> nx.DiGraph:
    return _graph


def clear_cache() -> None:
    _cache.clear()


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
            **{key: value for key, value in edge.items() if key not in ("source", "target")},
        )


async def load_graph_from_db(session_factory) -> dict[str, int]:
    """
    Rebuild the in-memory graph from PostgreSQL.
    Returns simple record counts for observability.
    """
    global _graph
    clear_cache()
    graph = nx.DiGraph()

    async with session_factory() as session:
        representatives = list((await session.execute(select(Representative))).scalars().all())
        lobbyists = list((await session.execute(select(Lobbyist))).scalars().all())
        organizations = list((await session.execute(select(Organization))).scalars().all())
        pacs = list((await session.execute(select(PACCommittee))).scalars().all())
        bills = list((await session.execute(select(Bill))).scalars().all())
        disclosures = list((await session.execute(select(HouseFinancialDisclosure))).scalars().all())
        reports = list((await session.execute(select(CongressionalReport))).scalars().all())

        donations = list((await session.execute(select(Donation))).scalars().all())
        lobbying_activities = list((await session.execute(select(LobbyingActivity))).scalars().all())
        votes = list((await session.execute(select(Vote))).scalars().all())
        ownerships = list((await session.execute(select(Ownership))).scalars().all())
        pac_links = list((await session.execute(select(LobbyistPACLink))).scalars().all())
        disclosure_links = list((await session.execute(select(RepresentativeDisclosureLink))).scalars().all())
        report_links = list((await session.execute(select(BillReportLink))).scalars().all())

    disclosures_by_rep: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for disclosure_link in disclosure_links:
        disclosures_by_rep[disclosure_link.representative_id].append({
            "year": disclosure_link.filing_year,
            "url": disclosure_link.pdf_url,
        })

    disclosure_by_id = {disclosure.filing_id: disclosure for disclosure in disclosures}

    for representative in representatives:
        graph.add_node(
            representative.id,
            id=representative.id,
            type="representative",
            label=representative.name,
            name=representative.name,
            party=representative.party,
            state=representative.state,
            chamber=representative.chamber,
            district=representative.district,
            bioguide_id=representative.bioguide_id,
            website=representative.website,
            phone=representative.phone,
            twitter=representative.twitter,
            facebook=representative.facebook,
            youtube=representative.youtube,
            committee_memberships=representative.committee_memberships or [],
            has_financial_disclosures=bool(disclosures_by_rep.get(representative.id)),
            financial_disclosures=sorted(
                disclosures_by_rep.get(representative.id, []),
                key=lambda item: item.get("year") or 0,
                reverse=True,
            ),
        )

    for lobbyist in lobbyists:
        graph.add_node(
            lobbyist.id,
            id=lobbyist.id,
            type="lobbyist",
            label=lobbyist.name,
            name=lobbyist.name,
            firm=lobbyist.firm,
            registration_id=lobbyist.registration_id,
            lda_id=lobbyist.lda_id,
            active=lobbyist.active,
        )

    for organization in organizations:
        graph.add_node(
            organization.id,
            id=organization.id,
            type="shell_corp" if organization.is_llc else "organization",
            label=organization.name,
            name=organization.name,
            industry=organization.industry,
            is_llc=organization.is_llc,
            dark_money=organization.dark_money,
            disclosure_score=organization.disclosure_score,
            fec_id=organization.fec_id,
            lda_id=organization.lda_id,
            description=organization.description,
        )

    for pac in pacs:
        graph.add_node(
            pac.id,
            id=pac.id,
            type="pac",
            label=pac.name,
            name=pac.name,
            fec_id=pac.fec_id,
            committee_type=pac.committee_type,
            party=pac.party,
            treasurer=pac.treasurer,
            total_raised=pac.total_raised,
            total_spent=pac.total_spent,
        )

    for bill in bills:
        graph.add_node(
            bill.id,
            id=bill.id,
            type="bill",
            label=bill.number,
            name=bill.number,
            title=bill.title,
            status=bill.status,
            introduced_date=bill.introduced_date.isoformat() if bill.introduced_date else None,
            congress_session=bill.congress_session,
            policy_area=bill.policy_area,
            congress_api_id=bill.congress_api_id,
        )

    for disclosure in disclosures:
        graph.add_node(
            f"disclosure_{disclosure.filing_id}",
            id=f"disclosure_{disclosure.filing_id}",
            type="disclosure",
            label=f"{disclosure.filing_year} Disclosure",
            name=f"{disclosure.filing_year} Disclosure",
            filing_id=disclosure.filing_id,
            filing_year=disclosure.filing_year,
            filing_type=disclosure.filing_type,
            pdf_url=disclosure.pdf_url,
            bioguide_id=disclosure.bioguide_id,
        )

    for report in reports:
        graph.add_node(
            f"report_{report.package_id}",
            id=f"report_{report.package_id}",
            type="report",
            label=report.report_number or report.package_id,
            name=report.report_number or report.package_id,
            title=report.title,
            report_number=report.report_number,
            chamber=report.chamber,
            published_at=report.published_at.isoformat() if report.published_at else None,
            related_bill_number=report.related_bill_number,
            summary_text=report.summary_text,
            details_url=report.details_url,
            bill_id=report.bill_id,
        )

    for donation in donations:
        if graph.has_node(donation.donor_id) and graph.has_node(donation.recipient_id):
            graph.add_edge(
                donation.donor_id,
                donation.recipient_id,
                id=donation.id,
                type="DONATED_TO",
                amount=donation.amount,
                date=donation.date.isoformat() if donation.date else None,
                cycle=donation.cycle,
                description=donation.description,
            )

    for activity in lobbying_activities:
        if graph.has_node(activity.lobbyist_id) and graph.has_node(activity.organization_id):
            graph.add_edge(
                activity.lobbyist_id,
                activity.organization_id,
                id=activity.id,
                type="LOBBIED_FOR",
                amount=activity.amount,
                issue_area=activity.issue_area,
                filing_date=activity.filing_date.isoformat() if activity.filing_date else None,
                description=activity.description,
            )
            graph.add_edge(
                activity.organization_id,
                activity.lobbyist_id,
                id=f"paid_{activity.id}",
                type="PAID_TO_LOBBY",
                amount=activity.amount,
                issue_area=activity.issue_area,
                filing_date=activity.filing_date.isoformat() if activity.filing_date else None,
                description=activity.description,
                source_dataset="postgres_lobbying_activities",
                source_record_id=activity.lda_filing_id,
                traceable=bool(activity.amount),
            )

    for vote in votes:
        if graph.has_node(vote.representative_id) and graph.has_node(vote.bill_id):
            graph.add_edge(
                vote.representative_id,
                vote.bill_id,
                id=vote.id,
                type="VOTED_ON",
                position=vote.position,
                date=vote.date.isoformat() if vote.date else None,
                congress_roll_id=vote.congress_roll_id,
            )

    for ownership in ownerships:
        if graph.has_node(ownership.parent_id) and graph.has_node(ownership.child_id):
            graph.add_edge(
                ownership.parent_id,
                ownership.child_id,
                id=ownership.id,
                type="AFFILIATED_WITH" if ownership.relationship_type == "affiliated_with" else "OWNS",
                ownership_pct=ownership.ownership_pct,
                description=ownership.description,
                discovered_date=ownership.discovered_date.isoformat() if ownership.discovered_date else None,
            )

    for pac_link in pac_links:
        if graph.has_node(pac_link.lobbyist_id) and graph.has_node(pac_link.pac_id):
            graph.add_edge(
                pac_link.lobbyist_id,
                pac_link.pac_id,
                id=pac_link.id,
                type="FILED_BY",
                role=pac_link.role,
                filing_date=pac_link.filing_date.isoformat() if pac_link.filing_date else None,
            )

    for disclosure_link in disclosure_links:
        disclosure = disclosure_by_id.get(disclosure_link.filing_id)
        target_id = f"disclosure_{disclosure_link.filing_id}"
        if graph.has_node(disclosure_link.representative_id) and graph.has_node(target_id):
            graph.add_edge(
                disclosure_link.representative_id,
                target_id,
                id=disclosure_link.id,
                type="HAS_DISCLOSURE",
                date=str(disclosure_link.filing_year),
                url=disclosure_link.pdf_url,
                filing_type=disclosure.filing_type if disclosure else None,
            )

    for report_link in report_links:
        target_id = f"report_{report_link.package_id}"
        if graph.has_node(report_link.bill_id) and graph.has_node(target_id):
            report_node = graph.nodes[target_id]
            graph.add_edge(
                report_link.bill_id,
                target_id,
                id=report_link.id,
                type="HAS_REPORT",
                date=report_node.get("published_at"),
                description=report_node.get("title"),
            )

    _graph = graph
    return {
        "representatives": len(representatives),
        "lobbyists": len(lobbyists),
        "organizations": len(organizations),
        "pacs": len(pacs),
        "bills": len(bills),
        "disclosures": len(disclosures),
        "reports": len(reports),
        "edges": graph.number_of_edges(),
    }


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
            key=lambda item: item[2].get("filing_date") or item[2].get("date") or item[2].get("published_at") or "",
            reverse=True,
        )
        chosen = []
        seeds = []
        for source, target, attrs in edges:
            if attrs.get("filing_date") or attrs.get("date") or attrs.get("published_at"):
                chosen.append((source, target, attrs))
                seeds.extend([source, target])
            if len(chosen) >= limit:
                break

        subgraph = _focused_subgraph(seeds, max_nodes)
        response = _subgraph_to_response(subgraph)
        return {
            "mode": "recent",
            "title": "Explore Recent Connections",
            "subtitle": f"Latest {len(chosen)} filings, disclosures, and reports in the live graph",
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
                if attrs.get("type") in {"DONATED_TO", "PAID_TO_LOBBY"}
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
            "subtitle": f"Top {len(donation_edges)} monetary links ranked by amount",
            "nodes": response.nodes,
            "edges": response.edges,
        }

    return _cached(cache_key, _build)


def get_graph_stats() -> dict[str, Any]:
    cache_key = "graph:stats"

    def _build() -> dict[str, Any]:
        node_types: dict[str, int] = defaultdict(int)
        edge_types: dict[str, int] = defaultdict(int)

        for _node_id, attrs in _graph.nodes(data=True):
            node_types[attrs.get("type", "unknown")] += 1

        for _source, _target, attrs in _graph.edges(data=True):
            edge_types[attrs.get("type", "RELATED_TO")] += 1

        return {
            "node_count": _graph.number_of_nodes(),
            "edge_count": _graph.number_of_edges(),
            "node_types": dict(sorted(node_types.items())),
            "edge_types": dict(sorted(edge_types.items())),
        }

    return _cached(cache_key, _build)


def find_shell_corp_chains(max_depth: int = 5) -> list[ShellCorpPath]:
    cache_key = f"shell-chains:{max_depth}"

    def _build() -> list[ShellCorpPath]:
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

    return _cached(cache_key, _build)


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


def get_money_trail_details(donor_id: str, recipient_id: str, max_hops: int = 5) -> list[MoneyTrail]:
    if donor_id not in _graph or recipient_id not in _graph:
        return []

    cache_key = f"money-trail-details:{donor_id}:{recipient_id}:{max_hops}"

    def _build() -> list[MoneyTrail]:
        money_graph = nx.DiGraph(
            (u, v, d)
            for u, v, d in _graph.edges(data=True)
            if d.get("type") in {"DONATED_TO", "PAID_TO_LOBBY"} and _safe_float(d.get("amount")) > 0
        )

        trails: list[MoneyTrail] = []
        try:
            for path in nx.all_simple_paths(money_graph, donor_id, recipient_id, cutoff=max_hops):
                segments: list[MoneyTrailSegment] = []
                amounts: list[float] = []

                for source, target in zip(path, path[1:]):
                    attrs = money_graph.get_edge_data(source, target) or {}
                    amount = _safe_float(attrs.get("amount"))
                    if amount > 0:
                        amounts.append(amount)
                    segments.append(MoneyTrailSegment(
                        edge_id=attrs.get("id", f"{source}__{target}"),
                        source=source,
                        target=target,
                        type=attrs.get("type", "RELATED_TO"),
                        amount=amount or None,
                        date=attrs.get("date") or attrs.get("filing_date"),
                        source_dataset=attrs.get("source_dataset"),
                        source_record_id=attrs.get("source_record_id"),
                    ))

                weakest_link = min(amounts) if amounts else 0.0
                trails.append(MoneyTrail(
                    path=path,
                    labels=[_graph.nodes.get(node_id, {}).get("label", node_id) for node_id in path],
                    hops=len(path) - 1,
                    total_amount=round(weakest_link, 2),
                    weakest_link_amount=round(weakest_link, 2),
                    traceable_hops=len(amounts),
                    segments=segments,
                ))
        except (nx.NodeNotFound, nx.NetworkXError):
            return []

        return sorted(trails, key=lambda item: (-item.traceable_hops, -item.total_amount, item.hops))

    return _cached(cache_key, _build)


def _slice_full_graph(limit: int, offset: int) -> GraphResponse:
    snapshot = _graph_response_snapshot()
    node_ids = snapshot["node_ids"][offset: offset + limit]
    node_id_set = set(node_ids)

    nodes = [snapshot["nodes_by_id"][node_id] for node_id in node_ids]

    edges: list[GraphEdge] = []
    seen_edge_ids = set()
    for node_id in node_id_set:
        for edge in snapshot["edges_by_node"].get(node_id, []):
            if edge.id in seen_edge_ids:
                continue
            seen_edge_ids.add(edge.id)
            edges.append(edge)

    return GraphResponse(nodes=nodes, edges=edges)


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
        "donor": 2.5,
        "lobbyist": 2,
        "bill": 1,
        "report": 2.5,
        "disclosure": 2,
    }.get(attrs.get("type"), 0)
    return base + float(_graph.degree(node_id))


def _subgraph_to_response(subgraph: nx.DiGraph) -> GraphResponse:
    nodes: list[GraphNode] = []
    edges: list[GraphEdge] = []

    for node_id, attrs in subgraph.nodes(data=True):
        nodes.append(_node_to_response(node_id, attrs))

    for source, target, attrs in subgraph.edges(data=True):
        edges.append(_edge_to_response(source, target, attrs))

    return GraphResponse(nodes=nodes, edges=edges)


def _graph_response_snapshot() -> dict[str, Any]:
    def _build() -> dict[str, Any]:
        node_ids = list(_graph.nodes)
        nodes_by_id = {
            node_id: _node_to_response(node_id, attrs)
            for node_id, attrs in _graph.nodes(data=True)
        }
        edges_by_node: dict[str, list[GraphEdge]] = defaultdict(list)

        for source, target, attrs in _graph.edges(data=True):
            edge = _edge_to_response(source, target, attrs)
            edges_by_node[source].append(edge)
            if target != source:
                edges_by_node[target].append(edge)

        return {
            "node_ids": node_ids,
            "nodes_by_id": nodes_by_id,
            "edges_by_node": edges_by_node,
        }

    return _cached("graph:response-snapshot", _build)


def _node_to_response(node_id: str, attrs: dict[str, Any]) -> GraphNode:
    return GraphNode(
        id=node_id,
        type=attrs.get("type", "organization"),
        label=attrs.get("label") or attrs.get("name") or node_id,
        data={key: value for key, value in attrs.items() if key not in ("type", "label")},
    )


def _edge_to_response(source: str, target: str, attrs: dict[str, Any]) -> GraphEdge:
    edge_id = attrs.get("id", f"{source}__{target}__{attrs.get('type', '')}")
    amount = _safe_float(attrs.get("amount"))
    return GraphEdge(
        id=edge_id,
        source=source,
        target=target,
        type=attrs.get("type", "RELATED_TO"),
        weight=_normalize_amount(amount) if amount else 1.0,
        data={key: value for key, value in attrs.items() if key not in ("id", "type")},
    )


def _safe_float(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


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
