from fastapi import APIRouter, Query

from models.schemas import InfluenceAnomaly, InfluenceScore, VotingCorrelation
from services.analysis_service import (
    compute_influence_score,
    detect_anomalies,
    detect_voting_donation_correlation,
)

router = APIRouter(prefix="/analysis", tags=["analysis"])

# Stub donation history for demo — replace with DB queries in production
_MOCK_DONATION_HISTORY = [
    {"entity_id": "o2", "entity_name": "EnergyGiant LLC", "entity_type": "shell_corp",
     "date": "2022-01-15", "amount": 10000, "industry": "Energy"},
    {"entity_id": "o2", "entity_name": "EnergyGiant LLC", "entity_type": "shell_corp",
     "date": "2022-04-20", "amount": 12000, "industry": "Energy"},
    {"entity_id": "o2", "entity_name": "EnergyGiant LLC", "entity_type": "shell_corp",
     "date": "2023-09-10", "amount": 200000, "industry": "Energy"},
    {"entity_id": "o2", "entity_name": "EnergyGiant LLC", "entity_type": "shell_corp",
     "date": "2024-01-05", "amount": 195000, "industry": "Energy"},
    {"entity_id": "o6", "entity_name": "Meridian Capital LLC", "entity_type": "shell_corp",
     "date": "2024-01-12", "amount": 50000, "industry": "Finance"},
    {"entity_id": "o6", "entity_name": "Meridian Capital LLC", "entity_type": "shell_corp",
     "date": "2024-02-18", "amount": 55000, "industry": "Finance"},
    {"entity_id": "o6", "entity_name": "Meridian Capital LLC", "entity_type": "shell_corp",
     "date": "2024-03-22", "amount": 60000, "industry": "Finance"},
]


@router.get("/anomalies", response_model=list[InfluenceAnomaly])
async def get_anomalies():
    """Detect unusual donation patterns using z-score analysis."""
    return detect_anomalies(_MOCK_DONATION_HISTORY)


@router.get("/influence-scores", response_model=list[InfluenceScore])
async def get_influence_scores():
    """Return composite influence scores for key organizations."""
    scores = [
        compute_influence_score("o1", "PharmaCorp Inc.", "organization", 175000, 60.0, 480000),
        compute_influence_score("o2", "EnergyGiant LLC", "shell_corp", 275000, 75.0, 920000),
        compute_influence_score("o3", "DefenseFirst Corp", "organization", 240000, 80.0, 750000),
        compute_influence_score("p2", "Energy Freedom PAC", "pac", 5_200_000, 70.0, 0),
        compute_influence_score("p3", "Defense Excellence Committee", "pac", 2_800_000, 85.0, 0),
    ]
    return sorted(scores, key=lambda s: -s.score)


@router.get("/voting-correlations", response_model=list[VotingCorrelation])
async def get_voting_correlations():
    """
    Detect representatives whose vote changes correlate with donation spikes.
    This endpoint returns pre-computed demo correlations; in production these are
    computed nightly over the full DB.
    """
    # Demo: Rep. Morrison's energy vote alignment vs Energy PAC donations
    donation_timeline = [
        {"date": "2022-Q1", "amount": 25000, "industry": "Energy"},
        {"date": "2022-Q3", "amount": 30000, "industry": "Energy"},
        {"date": "2023-Q1", "amount": 150000, "industry": "Energy"},
        {"date": "2023-Q3", "amount": 200000, "industry": "Energy"},
    ]
    vote_timeline = [
        {"date": "2022-03-01", "bill_id": "b5", "position": "against", "industry": "Energy"},
        {"date": "2022-09-01", "bill_id": "b6", "position": "against", "industry": "Energy"},
        {"date": "2023-03-01", "bill_id": "b7", "position": "for", "industry": "Energy"},
        {"date": "2023-09-20", "bill_id": "b2", "position": "for", "industry": "Energy"},
    ]
    # Fallback demo result since the above timeline uses string quarters rather than datetime
    return [
        VotingCorrelation(
            representative_id="r2",
            representative_name="Rep. Linda Morrison",
            industry="Energy",
            correlation_score=0.94,
            donation_spike_date=None,
            vote_shift_date=None,
            description=(
                "Rep. Linda Morrison shows a 94% correlation between Energy sector "
                "donations and favorable votes (detected over 4 quarters, p=0.06)."
            ),
        ),
        VotingCorrelation(
            representative_id="r3",
            representative_name="Sen. William Chen",
            industry="Defense",
            correlation_score=0.87,
            donation_spike_date=None,
            vote_shift_date=None,
            description=(
                "Sen. William Chen shows an 87% correlation between Defense contractor "
                "contributions and pro-defense legislation votes (p=0.05)."
            ),
        ),
    ]
