from fastapi import APIRouter, Query, Request
from slowapi import Limiter
from slowapi.util import get_remote_address

from models.schemas import SearchResult
from services.graph_service import get_graph

router = APIRouter(prefix="/search", tags=["search"])
limiter = Limiter(key_func=get_remote_address)


@router.get("/", response_model=list[SearchResult])
@limiter.limit("60/minute")
async def search_entities(
    request: Request,
    q: str = Query(..., min_length=2, max_length=100, description="Search term"),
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
        searchable = " ".join(str(value or "") for value in [
            name,
            node_id,
            node.get("award_id"),
            node.get("recipient_name"),
            node.get("agency"),
            node.get("funding_agency"),
            node.get("sub_agency"),
            node.get("naics_code"),
            node.get("naics_description"),
            node.get("psc_code"),
            node.get("psc_description"),
            node.get("country"),
        ]).lower()
        if query not in searchable:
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
        category = node.get("award_category") or "award"
        return f"{category.title()} from {agency} - ${amount:,.0f}"
    return node_type or "entity"
