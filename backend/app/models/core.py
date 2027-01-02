from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Index, Integer, Numeric, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.clock import now
from app.models.base import Base, Id, Json, Long, Money, Name, Row, Short, fk


class Organization(Row, Base):
    __tablename__ = "organizations"
    kind: Mapped[Short]  # internal | customer
    name: Mapped[Name]
    country: Mapped[str] = mapped_column(String(80), default="")
    currency: Mapped[str] = mapped_column(String(3), default="ZAR")
    is_active: Mapped[bool] = mapped_column(default=True)
    # The one internal organization is the operating company.
    __table_args__ = (
        Index("uq_organizations_one_internal", "kind", unique=True, postgresql_where=text("kind = 'internal'")),
    )


class BusinessProfile(Row, Base):
    """One row: the details and terms printed on every quote and invoice."""

    __tablename__ = "business_profile"
    singleton: Mapped[bool] = mapped_column(default=True, unique=True)
    company_name: Mapped[Name] = mapped_column(default="Upkip")
    address: Mapped[Long] = mapped_column(default="")
    email: Mapped[str] = mapped_column(String(254), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    registration_number: Mapped[Name] = mapped_column(default="")
    vat_number: Mapped[Name] = mapped_column(default="")
    bank_details: Mapped[Long] = mapped_column(default="")
    quote_terms: Mapped[Long] = mapped_column(default="")
    quote_valid_days: Mapped[int] = mapped_column(default=14)
    delivery_days: Mapped[int | None]
    markup_pct: Mapped[Decimal] = mapped_column(Numeric(9, 2), default=Decimal(30))
    freight_price: Mapped[Money] = mapped_column(default=Decimal(0))
    invoice_when: Mapped[Short] = mapped_column(default="accepted")  # accepted | delivered
    invoice_due_days: Mapped[int] = mapped_column(default=30)
    send_invoices: Mapped[bool] = mapped_column(default=True)  # only once bank details are filled in


class User(Row, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(254), unique=True)  # stored lower case
    name: Mapped[Name]
    phone: Mapped[str | None] = mapped_column(String(20))
    preferred_channel: Mapped[str] = mapped_column(String(20), default="email")
    password_hash: Mapped[str | None] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(default=True)
    memberships: Mapped[list["Membership"]] = relationship(back_populates="user")


class Membership(Row, Base):
    __tablename__ = "memberships"
    user_id: Mapped[Id] = fk("users")
    org_id: Mapped[Id] = fk("organizations")
    role: Mapped[Short]
    is_active: Mapped[bool] = mapped_column(default=True)
    user: Mapped[User] = relationship(back_populates="memberships")
    org: Mapped[Organization] = relationship()
    __table_args__ = (UniqueConstraint("user_id", "org_id"),)


class AuthSession(Row, Base):
    __tablename__ = "auth_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    membership_id: Mapped[Id] = fk("memberships")
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    membership: Mapped[Membership] = relationship()


class AccessLink(Row, Base):
    """Expiring link. The token is an HMAC of the id, so it is never stored."""

    __tablename__ = "access_links"
    kind: Mapped[Short]  # invite | reset | quote | invoice | request | ticket | driver
    subject_id: Mapped[Id] = mapped_column(index=True)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]


class AuditLog(Base):
    """Append only; a database trigger rejects UPDATE and DELETE."""

    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(default=now, index=True)
    actor_user_id: Mapped[Id | None] = mapped_column(index=True)
    actor: Mapped[Name]
    action: Mapped[str] = mapped_column(String(80), index=True)
    entity_type: Mapped[Short]
    entity_id: Mapped[str] = mapped_column(String(64), index=True)
    org_id: Mapped[Id | None] = mapped_column(index=True)
    request_id: Mapped[str | None] = mapped_column(String(64))
    data: Mapped[Json]


class RefCounter(Base):
    __tablename__ = "ref_counters"
    prefix: Mapped[str] = mapped_column(String(10), primary_key=True)
    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    value: Mapped[int]


class Job(Row, Base):
    __tablename__ = "jobs"
    kind: Mapped[str] = mapped_column(String(60), index=True)
    payload: Mapped[Json]
    status: Mapped[Short] = mapped_column(default="queued")  # queued | running | done | dead | dismissed
    attempts: Mapped[int] = mapped_column(default=0)
    max_attempts: Mapped[int]
    run_at: Mapped[datetime] = mapped_column(default=now)
    locked_until: Mapped[datetime | None]
    dedupe_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    owner_role: Mapped[Short]
    last_error: Mapped[Long | None]
    resolution_note: Mapped[Long | None]
    __table_args__ = (Index("ix_jobs_due", "status", "run_at"),)


class StaffAlert(Row, Base):
    """Something a person must look at, raised once per dedupe key."""

    __tablename__ = "staff_alerts"
    kind: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(300))
    entity_type: Mapped[Short]
    entity_id: Mapped[str] = mapped_column(String(64), index=True)
    owner_role: Mapped[Short]
    assignee_id: Mapped[Id | None] = fk("users")
    severity: Mapped[Short] = mapped_column(default="normal")
    dedupe_key: Mapped[str] = mapped_column(String(200), unique=True)
    acknowledged_at: Mapped[datetime | None]
    acknowledged_by_id: Mapped[Id | None] = fk("users", index=False)


class ContactConsent(Row, Base):
    __tablename__ = "contact_consents"
    channel: Mapped[Short]
    address: Mapped[str] = mapped_column(String(254))
    status: Mapped[Short]  # opted_in | opted_out
    source: Mapped[Short]
    changed_at: Mapped[datetime]
    __table_args__ = (UniqueConstraint("channel", "address"),)


class ConsentEvent(Row, Base):
    __tablename__ = "consent_events"
    channel: Mapped[Short]
    address: Mapped[str] = mapped_column(String(254), index=True)
    status: Mapped[Short]
    source: Mapped[Short]


class OutboundMessage(Row, Base):
    __tablename__ = "outbound_messages"
    idempotency_key: Mapped[str] = mapped_column(String(300), unique=True)
    correlation_id: Mapped[Id] = mapped_column(index=True)  # shared by fallbacks of one notification
    event: Mapped[Short]
    channel: Mapped[Short]
    address: Mapped[str] = mapped_column(String(254))
    fallbacks: Mapped[list[dict]] = mapped_column(default=list)
    vars: Mapped[Json]
    link_id: Mapped[Id | None] = fk("access_links")
    org_id: Mapped[Id | None] = fk("organizations")
    entity_type: Mapped[Short]
    entity_id: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[Short] = mapped_column(default="queued", index=True)
    # queued | ready (a person sends it by hand) | accepted | delivered | read | failed | opted_out | suppressed
    provider: Mapped[Short | None]
    provider_message_id: Mapped[str | None] = mapped_column(String(200), index=True)
    last_error: Mapped[Long | None]


class PortalNotice(Row, Base):
    __tablename__ = "portal_notices"
    org_id: Mapped[Id] = fk("organizations")
    dedupe_key: Mapped[str] = mapped_column(String(300), unique=True)
    title: Mapped[str] = mapped_column(String(300))
    entity_type: Mapped[Short]
    entity_id: Mapped[str] = mapped_column(String(64))
