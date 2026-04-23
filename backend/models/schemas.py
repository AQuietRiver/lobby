"""
Pydantic schemas for API request/response validation.
Separate from ORM models so the API contract can evolve independently.
"""
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


# ── Node schemas ──────────────────────────────────────────────────────────────

class LobbyistOut(BaseModel):
    id: str
    name: str
    firm: str | None
    registration_id: str | None
    active: bool


class OrganizationOut(BaseModel):
    id: str
    name: str
    industry: str | None
    is_llc: bool
    disclosure_score: float
    parent_org_id: str | None


class RepresentativeOut(BaseModel):
    id: str
    name: str
    party: str | None
    state: str | None
    chamber: str | None
    district: str | None
    bioguide_id: str | None


class BillOut(BaseModel):
    id: str
    number: str
    title: str
    status: str | None
    introduced_date: datetime | None
    policy_area: str | None


class PACOut(BaseModel):
    id: str
    name: str
    fec_id: str | None
    committee_type: str | None
    party: str | None
    total_raised: float
    total_spent: float


# ── Edge schemas ──────────────────────────────────────────────────────────────

class DonationOut(BaseModel):
    id: str
    donor_id: str
    donor_type: str
    recipient_id: str
    amount: float
    date: datetime | None
    cycle: str | None


class LobbyingActivityOut(BaseModel):
    id: str
    lobbyist_id: str
    organization_id: str
    issue_area: str | None
    amount: float
    filing_date: datetime | None


class VoteOut(BaseModel):
    id: str
    representative_id: str
    bill_id: str
    position: str
    date: datetime | None


# ── Graph API schemas ─────────────────────────────────────────────────────────

class GraphNode(BaseModel):
    id: str
    type: str  # lobbyist | organization | representative | pac | shell_corp | bill
    label: str
    data: dict[str, Any] = Field(default_factory=dict)


class GraphEdge(BaseModel):
    id: str
    source: str
    target: str
    type: str  # DONATED_TO | LOBBIED_FOR | VOTED_ON | OWNS | AFFILIATED_WITH | FILED_BY
    weight: float = 1.0  # drives visual thickness
    data: dict[str, Any] = Field(default_factory=dict)


class GraphResponse(BaseModel):
    nodes: list[GraphNode]
    edges: list[GraphEdge]


class MoneyTrailSegment(BaseModel):
    edge_id: str
    source: str
    target: str
    type: str
    amount: float | None = None
    date: str | None = None
    source_dataset: str | None = None
    source_record_id: str | None = None


class MoneyTrail(BaseModel):
    path: list[str]
    labels: list[str]
    hops: int
    total_amount: float
    weakest_link_amount: float
    traceable_hops: int
    segments: list[MoneyTrailSegment]


# ── Analysis schemas ──────────────────────────────────────────────────────────

class ShellCorpPath(BaseModel):
    path: list[str]  # ordered list of org IDs
    hops: int
    suspicion_score: float  # 0–1, higher = more suspicious
    labels: list[str]


class InfluenceAnomaly(BaseModel):
    entity_id: str
    entity_type: str
    entity_name: str
    anomaly_type: str  # sudden_appearance | disappearance | restructure | vote_correlation
    severity: float  # 0–1
    description: str
    detected_date: datetime | None


class VotingCorrelation(BaseModel):
    representative_id: str
    representative_name: str
    industry: str
    correlation_score: float  # Pearson r
    donation_spike_date: datetime | None
    vote_shift_date: datetime | None
    description: str


class InfluenceScore(BaseModel):
    entity_id: str
    entity_name: str
    entity_type: str
    score: float  # 0–100 weighted composite
    donation_component: float
    voting_alignment_component: float
    lobbying_spend_component: float


# ── Search + filter schemas ───────────────────────────────────────────────────

class SearchResult(BaseModel):
    id: str
    type: str
    name: str
    description: str


class GraphFilters(BaseModel):
    date_from: datetime | None = None
    date_to: datetime | None = None
    industries: list[str] = Field(default_factory=list)
    states: list[str] = Field(default_factory=list)
    parties: list[str] = Field(default_factory=list)
    entity_types: list[str] = Field(default_factory=list)
    min_amount: float | None = None
    max_amount: float | None = None
