"""
SQLAlchemy ORM models for LobbyTrace node entities.
Every table includes last_updated so ingestion freshness can be surfaced in the UI.
"""
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


def _utcnow() -> datetime:
    return datetime.utcnow()


class TimestampedModel:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    last_updated: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)


class Lobbyist(TimestampedModel, Base):
    __tablename__ = "lobbyists"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    firm: Mapped[str | None] = mapped_column(String(255))
    registration_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    lda_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Organization(TimestampedModel, Base):
    __tablename__ = "organizations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    industry: Mapped[str | None] = mapped_column(String(128))
    is_llc: Mapped[bool] = mapped_column(Boolean, default=False)
    dark_money: Mapped[bool] = mapped_column(Boolean, default=False)
    disclosure_score: Mapped[float] = mapped_column(Float, default=1.0)
    parent_org_id: Mapped[str | None] = mapped_column(String(64), index=True)
    fec_id: Mapped[str | None] = mapped_column(String(64))
    lda_id: Mapped[str | None] = mapped_column(String(64))
    description: Mapped[str | None] = mapped_column(Text)


class Representative(TimestampedModel, Base):
    __tablename__ = "representatives"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    party: Mapped[str | None] = mapped_column(String(8))
    state: Mapped[str | None] = mapped_column(String(4))
    chamber: Mapped[str | None] = mapped_column(String(16))
    district: Mapped[str | None] = mapped_column(String(16))
    bioguide_id: Mapped[str | None] = mapped_column(String(32), unique=True)
    fec_candidate_id: Mapped[str | None] = mapped_column(String(32))
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    in_office: Mapped[bool] = mapped_column(Boolean, default=True)
    twitter: Mapped[str | None] = mapped_column(String(128))
    website: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(32))


class Bill(TimestampedModel, Base):
    __tablename__ = "bills"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    number: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(512))
    status: Mapped[str | None] = mapped_column(String(64))
    introduced_date: Mapped[datetime | None] = mapped_column(DateTime)
    congress_session: Mapped[str | None] = mapped_column(String(16))
    policy_area: Mapped[str | None] = mapped_column(String(128))
    congress_api_id: Mapped[str | None] = mapped_column(String(64))


class PACCommittee(TimestampedModel, Base):
    __tablename__ = "pac_committees"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    fec_id: Mapped[str | None] = mapped_column(String(32), unique=True)
    committee_type: Mapped[str | None] = mapped_column(String(32))
    party: Mapped[str | None] = mapped_column(String(8))
    treasurer: Mapped[str | None] = mapped_column(String(255))
    total_raised: Mapped[float] = mapped_column(Float, default=0.0)
    total_spent: Mapped[float] = mapped_column(Float, default=0.0)
