"""
SQLAlchemy models for graph edges and related metadata.
Every table includes last_updated so ingestion freshness can be inspected later.
"""
from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


def _utcnow() -> datetime:
    return datetime.utcnow()


class TimestampedRelationship:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    last_updated: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)


class Donation(TimestampedRelationship, Base):
    __tablename__ = "donations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    donor_id: Mapped[str] = mapped_column(String(64), ForeignKey("organizations.id"), index=True)
    donor_type: Mapped[str] = mapped_column(String(32))
    recipient_id: Mapped[str] = mapped_column(String(64), ForeignKey("representatives.id"), index=True)
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    date: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    cycle: Mapped[str | None] = mapped_column(String(8))
    fec_transaction_id: Mapped[str | None] = mapped_column(String(64))
    description: Mapped[str | None] = mapped_column(Text)


class LobbyingActivity(TimestampedRelationship, Base):
    __tablename__ = "lobbying_activities"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    lobbyist_id: Mapped[str] = mapped_column(String(64), ForeignKey("lobbyists.id"), index=True)
    organization_id: Mapped[str] = mapped_column(String(64), ForeignKey("organizations.id"), index=True)
    issue_area: Mapped[str | None] = mapped_column(String(128))
    description: Mapped[str | None] = mapped_column(Text)
    amount: Mapped[float] = mapped_column(Float, default=0.0)
    filing_date: Mapped[datetime | None] = mapped_column(DateTime)
    lda_filing_id: Mapped[str | None] = mapped_column(String(64))


class Vote(TimestampedRelationship, Base):
    __tablename__ = "votes"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    representative_id: Mapped[str] = mapped_column(String(64), ForeignKey("representatives.id"), index=True)
    bill_id: Mapped[str] = mapped_column(String(64), ForeignKey("bills.id"), index=True)
    position: Mapped[str] = mapped_column(String(16))
    date: Mapped[datetime | None] = mapped_column(DateTime)
    congress_roll_id: Mapped[str | None] = mapped_column(String(64))


class Ownership(TimestampedRelationship, Base):
    __tablename__ = "ownerships"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    parent_id: Mapped[str] = mapped_column(String(64), ForeignKey("organizations.id"), index=True)
    child_id: Mapped[str] = mapped_column(String(64), ForeignKey("organizations.id"), index=True)
    relationship_type: Mapped[str] = mapped_column(String(32))
    ownership_pct: Mapped[float | None] = mapped_column(Float)
    description: Mapped[str | None] = mapped_column(Text)
    discovered_date: Mapped[datetime | None] = mapped_column(DateTime)


class LobbyistPACLink(TimestampedRelationship, Base):
    __tablename__ = "lobbyist_pac_links"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    lobbyist_id: Mapped[str] = mapped_column(String(64), ForeignKey("lobbyists.id"), index=True)
    pac_id: Mapped[str] = mapped_column(String(64), ForeignKey("pac_committees.id"), index=True)
    role: Mapped[str | None] = mapped_column(String(64))
    filing_date: Mapped[datetime | None] = mapped_column(DateTime)


class RepresentativeDisclosureLink(TimestampedRelationship, Base):
    __tablename__ = "representative_disclosure_links"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    representative_id: Mapped[str] = mapped_column(String(64), ForeignKey("representatives.id"), index=True)
    filing_id: Mapped[str] = mapped_column(String(64), ForeignKey("house_financial_disclosures.filing_id"), index=True)
    filing_year: Mapped[int] = mapped_column(index=True)
    pdf_url: Mapped[str] = mapped_column(String(512))


class BillReportLink(TimestampedRelationship, Base):
    __tablename__ = "bill_report_links"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    bill_id: Mapped[str] = mapped_column(String(64), ForeignKey("bills.id"), index=True)
    package_id: Mapped[str] = mapped_column(String(64), ForeignKey("congressional_reports.package_id"), index=True)
    report_number: Mapped[str | None] = mapped_column(String(64))
