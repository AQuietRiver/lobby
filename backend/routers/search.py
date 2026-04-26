from fastapi import APIRouter, Query

from models.schemas import SearchResult
from services.graph_service import get_graph

router = APIRouter(prefix="/search", tags=["search"])


@router.get("/", response_model=list[SearchResult])
async def search_entities(
    q: str = Query(..., min_length=2, description="Search term"),
    entity_types: list[str] | None = Query(default=None),
):
    """Simple in-memory search over the active graph cache."""
    query = q.lower()
    results: list[SearchResult] = []

    for node_id, node in get_graph().nodes(data=True):
        node_type = node.get("type", "")
        if entity_types and node_type not in entity_types:
            continue

        name = node.get("name") or node.get("label") or node_id
        if query not in name.lower():
            continue

        results.append(SearchResult(
            id=node_id,
            type=node_type,
            name=name,
            description=_build_description(node),
        ))

    results.sort(key=lambda item: (item.name.lower().startswith(query), item.name.lower()), reverse=True)
    return results[:20]


def _build_description(node: dict) -> str:
    node_type = node.get("type")
    if node_type == "lobbyist":
        return f"Lobbyist at {node.get('firm', 'unknown firm')}"
    if node_type in ("organization", "shell_corp"):
        llc = " (LLC)" if node.get("is_llc") else ""
        return f"{node.get('industry', 'Unknown')} industry{llc}"
    if node_type == "donor":
        employer = node.get("employer") or "unknown employer"
        return f"Donor linked to {employer}"
    if node_type == "representative":
        return f"{node.get('party', '?')}-{node.get('state', '?')}, {node.get('chamber', '')}"
    if node_type == "pac":
        raised = node.get("total_raised", 0)
        return f"PAC - ${raised:,.0f} raised"
    if node_type == "bill":
        return node.get("title", "")
    if node_type == "report":
        return node.get("title", "") or "Congressional report"
    if node_type == "disclosure":
        return f"{node.get('filing_year', '')} financial disclosure".strip()
    if node_type == "foreign_principal":
        country = node.get("country", "unknown country")
        return f"Foreign principal — {country}"
    if node_type == "contract":
        agency = node.get("agency", "federal agency")
        amount = node.get("amount", 0)
        return f"Contract from {agency} — ${amount:,.0f}"
    return node_type or "entity"
