from fastapi import APIRouter, HTTPException, Query, Request
from slowapi import Limiter
from slowapi.util import get_remote_address

from models.schemas import GraphResponse, MoneyTrail, ShellCorpPath
from services import graph_service

router = APIRouter(prefix="/graph", tags=["graph"])
limiter = Limiter(key_func=get_remote_address)


def _require_node(node_id: str) -> None:
    """Raise 404 if node_id is not present in the active graph."""
    if not graph_service.get_graph().has_node(node_id):
        raise HTTPException(status_code=404, detail=f"Node '{node_id}' not found in graph")


@router.get("/full", response_model=GraphResponse)
async def get_full_graph(
    limit: int = Query(default=2000, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
):
    """Return a paginated graph slice."""
    return graph_service.get_full_graph(limit=limit, offset=offset)


@router.get("/node/{node_id}", response_model=GraphResponse)
async def get_node_neighborhood(
    node_id: str,
    depth: int = Query(default=1, ge=1, le=4),
    max_nodes: int = Query(default=100, ge=1, le=100),
):
    """Expand a node by returning neighbors within depth hops, capped at 100 nodes."""
    _require_node(node_id)
    return graph_service.get_neighborhood(node_id, depth, max_nodes=max_nodes)


@router.get("/recent-connections")
async def get_recent_connections(
    limit: int = Query(default=10, ge=1, le=25),
    max_nodes: int = Query(default=100, ge=1, le=100),
):
    return graph_service.get_recent_connections(limit=limit, max_nodes=max_nodes)


@router.get("/follow-money")
async def get_follow_money(
    limit: int = Query(default=25, ge=1, le=50),
    max_nodes: int = Query(default=100, ge=1, le=100),
):
    return graph_service.get_follow_money(limit=limit, max_nodes=max_nodes)


@router.get("/stats")
async def get_graph_stats():
    return graph_service.get_graph_stats()


@router.get("/shell-corps", response_model=list[ShellCorpPath])
async def get_shell_corp_chains(
    max_depth: int = Query(default=5, ge=2, le=8),
):
    return graph_service.find_shell_corp_chains(max_depth)


@router.get("/money-trail", response_model=list[ShellCorpPath])
@limiter.limit("30/minute")
async def trace_money_trail(
    request: Request,
    donor_id: str = Query(..., description="Source node ID"),
    recipient_id: str = Query(..., description="Destination node ID"),
    max_hops: int = Query(default=5, ge=1, le=8),
):
    _require_node(donor_id)
    _require_node(recipient_id)
    return graph_service.trace_money_path(donor_id, recipient_id, max_hops)


@router.get("/money-trail-details", response_model=list[MoneyTrail])
@limiter.limit("30/minute")
async def trace_money_trail_details(
    request: Request,
    donor_id: str = Query(..., description="Source node ID"),
    recipient_id: str = Query(..., description="Destination node ID"),
    max_hops: int = Query(default=5, ge=1, le=8),
):
    _require_node(donor_id)
    _require_node(recipient_id)
    return graph_service.get_money_trail_details(donor_id, recipient_id, max_hops)
