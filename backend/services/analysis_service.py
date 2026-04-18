"""
Statistical analysis and anomaly detection for Phase 5.
Uses scipy/numpy for correlation analysis — no external ML service required.
"""
from datetime import datetime, timedelta
from typing import Any

import numpy as np
from scipy import stats

from models.schemas import InfluenceAnomaly, InfluenceScore, VotingCorrelation


def compute_influence_score(
    entity_id: str,
    entity_name: str,
    entity_type: str,
    total_donations: float,
    voting_alignment_pct: float,
    lobbying_spend: float,
) -> InfluenceScore:
    """
    Weighted composite score (0–100):
    - 50% donation volume (log-scaled against $1M baseline)
    - 30% voting alignment with donor interests
    - 20% lobbying spend
    """
    import math

    donation_component = min(50.0, (math.log10(total_donations + 1) / math.log10(1_000_001)) * 50)
    voting_component = voting_alignment_pct * 0.30
    lobbying_component = min(20.0, (math.log10(lobbying_spend + 1) / math.log10(1_000_001)) * 20)

    return InfluenceScore(
        entity_id=entity_id,
        entity_name=entity_name,
        entity_type=entity_type,
        score=round(donation_component + voting_component + lobbying_component, 2),
        donation_component=round(donation_component, 2),
        voting_alignment_component=round(voting_component, 2),
        lobbying_spend_component=round(lobbying_component, 2),
    )


def detect_voting_donation_correlation(
    representative_id: str,
    representative_name: str,
    donation_timeline: list[dict],  # [{date, amount, industry}]
    vote_timeline: list[dict],       # [{date, bill_id, position, industry}]
    industry: str,
) -> VotingCorrelation | None:
    """
    Compute Pearson correlation between quarterly donation spikes from `industry`
    and vote alignment shifts for that same industry.
    Returns None if insufficient data (< 4 data points).
    """
    industry_donations = [
        d for d in donation_timeline if d.get("industry") == industry
    ]
    industry_votes = [
        v for v in vote_timeline if v.get("industry") == industry
    ]

    if len(industry_donations) < 4 or len(industry_votes) < 4:
        return None

    # Build quarterly donation totals
    donation_by_quarter = _aggregate_by_quarter(
        [(d["date"], d["amount"]) for d in industry_donations]
    )
    # Vote alignment = % "for" votes per quarter
    vote_by_quarter = _aggregate_vote_alignment(
        [(v["date"], v["position"]) for v in industry_votes]
    )

    common_quarters = sorted(set(donation_by_quarter) & set(vote_by_quarter))
    if len(common_quarters) < 4:
        return None

    donation_vals = np.array([donation_by_quarter[q] for q in common_quarters])
    vote_vals = np.array([vote_by_quarter[q] for q in common_quarters])

    corr, p_value = stats.pearsonr(donation_vals, vote_vals)

    # Only surface correlations that are statistically meaningful (p < 0.10)
    if abs(corr) < 0.5 or p_value > 0.10:
        return None

    # Find the quarter with the highest donation spike to anchor the timeline
    spike_quarter = max(donation_by_quarter, key=donation_by_quarter.get)

    return VotingCorrelation(
        representative_id=representative_id,
        representative_name=representative_name,
        industry=industry,
        correlation_score=round(float(corr), 4),
        donation_spike_date=_quarter_to_date(spike_quarter),
        vote_shift_date=None,
        description=(
            f"{representative_name} shows a {corr:.0%} correlation between "
            f"{industry} donations and favorable votes (p={p_value:.3f})."
        ),
    )


def detect_anomalies(
    donation_history: list[dict],  # [{entity_id, entity_name, entity_type, date, amount}]
    window_months: int = 12,
) -> list[InfluenceAnomaly]:
    """
    Z-score anomaly detection: flag donors whose activity falls > 2.5 std deviations
    from their historical mean, or who appear/disappear around election cycles.
    """
    anomalies: list[InfluenceAnomaly] = []
    if not donation_history:
        return anomalies

    # Group by entity
    by_entity: dict[str, list[dict]] = {}
    for record in donation_history:
        eid = record["entity_id"]
        by_entity.setdefault(eid, []).append(record)

    for entity_id, records in by_entity.items():
        if len(records) < 3:
            continue

        amounts = np.array([r["amount"] for r in records])
        z_scores = np.abs(stats.zscore(amounts))

        # Spike anomaly
        for i, z in enumerate(z_scores):
            if z > 2.5:
                anomalies.append(InfluenceAnomaly(
                    entity_id=entity_id,
                    entity_type=records[i].get("entity_type", "unknown"),
                    entity_name=records[i].get("entity_name", entity_id),
                    anomaly_type="donation_spike",
                    severity=min(1.0, float(z) / 5.0),
                    description=f"Donation of ${records[i]['amount']:,.0f} is {z:.1f}σ above baseline.",
                    detected_date=records[i].get("date"),
                ))

        # Sudden appearance: all activity within 6 months near an election year
        dates = sorted([r["date"] for r in records if r.get("date")])
        if dates:
            first, last = dates[0], dates[-1]
            if isinstance(first, str):
                first = datetime.fromisoformat(first)
                last = datetime.fromisoformat(last)
            span_days = (last - first).days if isinstance(last, datetime) else 0
            if span_days < 180 and len(records) >= 3:
                year = first.year if isinstance(first, datetime) else 2024
                if year % 2 == 0:  # election year
                    anomalies.append(InfluenceAnomaly(
                        entity_id=entity_id,
                        entity_type=records[0].get("entity_type", "unknown"),
                        entity_name=records[0].get("entity_name", entity_id),
                        anomaly_type="sudden_appearance",
                        severity=0.7,
                        description=(
                            f"Entity made {len(records)} donations in {span_days} days "
                            f"during election year {year}."
                        ),
                        detected_date=first,
                    ))

    return sorted(anomalies, key=lambda a: -a.severity)


def _aggregate_by_quarter(dated_amounts: list[tuple]) -> dict[str, float]:
    result: dict[str, float] = {}
    for date, amount in dated_amounts:
        if isinstance(date, str):
            date = datetime.fromisoformat(date)
        if not isinstance(date, datetime):
            continue
        q = f"{date.year}-Q{(date.month - 1) // 3 + 1}"
        result[q] = result.get(q, 0.0) + float(amount)
    return result


def _aggregate_vote_alignment(dated_positions: list[tuple]) -> dict[str, float]:
    quarterly: dict[str, list[str]] = {}
    for date, position in dated_positions:
        if isinstance(date, str):
            date = datetime.fromisoformat(date)
        if not isinstance(date, datetime):
            continue
        q = f"{date.year}-Q{(date.month - 1) // 3 + 1}"
        quarterly.setdefault(q, []).append(position)
    return {
        q: sum(1 for p in positions if p == "for") / len(positions)
        for q, positions in quarterly.items()
    }


def _quarter_to_date(quarter_str: str) -> datetime | None:
    try:
        year, q = quarter_str.split("-Q")
        month = (int(q) - 1) * 3 + 1
        return datetime(int(year), month, 1)
    except (ValueError, AttributeError):
        return None
