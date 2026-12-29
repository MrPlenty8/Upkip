from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Id, Json, Long, Money, Name, Qty, Row, Short, UnitPrice, fk
from app.models.core import Organization
from app.models.rfq import Rfq, RfqItem


class Supplier(Row, Base):
    __tablename__ = "suppliers"
    name: Mapped[Name] = mapped_column(unique=True)
    contact_name: Mapped[Name]
    email: Mapped[str] = mapped_column(String(254))
    phone: Mapped[str | None] = mapped_column(String(20))
    country: Mapped[str] = mapped_column(String(80))
    notes: Mapped[Long]
    is_active: Mapped[bool] = mapped_column(default=True)


class SupplierRequest(Row, Base):
    """A price request to one supplier, and their offer once it arrives."""

    __tablename__ = "supplier_requests"
    ref: Mapped[Short] = mapped_column(unique=True)
    rfq_id: Mapped[Id] = fk("rfqs")
    supplier_id: Mapped[Id] = fk("suppliers")
    status: Mapped[Short] = mapped_column(default="requested")  # requested | responded | declined
    deadline: Mapped[date]
    currency: Mapped[str | None] = mapped_column(String(3))
    freight_cost: Mapped[Money | None]
    valid_until: Mapped[date | None]
    notes: Mapped[Long] = mapped_column(default="")
    supplier: Mapped[Supplier] = relationship()
    rfq: Mapped[Rfq] = relationship()
    lines: Mapped[list["SupplierOfferLine"]] = relationship(cascade="all, delete-orphan")
    __table_args__ = (UniqueConstraint("rfq_id", "supplier_id"),)


class SupplierOfferLine(Row, Base):
    __tablename__ = "supplier_offer_lines"
    request_id: Mapped[Id] = fk("supplier_requests")
    rfq_item_id: Mapped[Id] = fk("rfq_items")
    unit_cost: Mapped[UnitPrice]
    lead_time_days: Mapped[int | None]
    minimum_quantity: Mapped[Qty | None]
    item: Mapped[RfqItem] = relationship()
    __table_args__ = (UniqueConstraint("request_id", "rfq_item_id"), CheckConstraint("unit_cost >= 0", name="cost"))


class Quote(Row, Base):
    __tablename__ = "quotes"
    ref: Mapped[Short] = mapped_column(unique=True)
    rfq_id: Mapped[Id] = fk("rfqs", unique=True)
    org_id: Mapped[Id] = fk("organizations")
    rfq: Mapped[Rfq] = relationship()
    org: Mapped[Organization] = relationship()
    versions: Mapped[list["QuoteVersion"]] = relationship(order_by="QuoteVersion.version", back_populates="quote")


class QuoteVersion(Row, Base):
    __tablename__ = "quote_versions"
    quote_id: Mapped[Id] = fk("quotes")
    version: Mapped[int]
    status: Mapped[Short] = mapped_column(default="draft", index=True)
    # draft | pending_approval | sent | accepted | declined | revision_requested | expired | superseded
    fulfillment_mode: Mapped[Short]  # owned | procure
    currency: Mapped[str] = mapped_column(String(3))
    valid_until: Mapped[date]
    expected_delivery: Mapped[date | None]
    assumptions: Mapped[Long]  # shown to the customer
    internal_notes: Mapped[Long]
    freight_cost: Mapped[Money]
    freight_price: Mapped[Money]
    total: Mapped[Money]
    total_cost: Mapped[Money]
    margin_pct: Mapped[Decimal] = mapped_column(Numeric(9, 2))
    needs_exception_approval: Mapped[bool] = mapped_column(default=False)
    approval_reasons: Mapped[list[str]] = mapped_column(default=list)
    created_by_id: Mapped[Id] = fk("users", index=False)
    submitted_by_id: Mapped[Id | None] = fk("users", index=False)
    approved_by_id: Mapped[Id | None] = fk("users", index=False)
    approved_at: Mapped[datetime | None]
    review_note: Mapped[Long | None]
    link_id: Mapped[Id | None] = fk("access_links", index=False)
    frozen_at: Mapped[datetime | None]
    snapshot: Mapped[Json | None]
    snapshot_hash: Mapped[str | None] = mapped_column(String(64))
    quote: Mapped[Quote] = relationship(back_populates="versions")
    lines: Mapped[list["QuoteLine"]] = relationship(order_by="QuoteLine.line_no", cascade="all, delete-orphan")
    __table_args__ = (UniqueConstraint("quote_id", "version"),)


class QuoteLine(Row, Base):
    __tablename__ = "quote_lines"
    version_id: Mapped[Id] = fk("quote_versions")
    line_no: Mapped[int]
    description: Mapped[str] = mapped_column(String(500))
    quantity: Mapped[Qty]
    unit: Mapped[Short]
    unit_price: Mapped[UnitPrice]
    line_total: Mapped[Money]
    unit_cost: Mapped[UnitPrice]
    cost_currency: Mapped[str] = mapped_column(String(3))
    fx_rate: Mapped[Decimal] = mapped_column(Numeric(18, 8))  # quote currency per unit of cost currency
    supplier_request_id: Mapped[Id | None] = fk("supplier_requests")
    inventory_item_id: Mapped[Id | None] = fk("inventory_items")
    __table_args__ = (UniqueConstraint("version_id", "line_no"), CheckConstraint("quantity > 0", name="quantity"))


class QuoteDecision(Row, Base):
    __tablename__ = "quote_decisions"
    version_id: Mapped[Id] = fk("quote_versions")
    decision: Mapped[Short]  # accepted | declined | revision_requested
    name: Mapped[Name]
    email: Mapped[str] = mapped_column(String(254))
    user_id: Mapped[Id | None] = fk("users", index=False)
    via: Mapped[Short]  # portal | secure_link
    ip: Mapped[str] = mapped_column(String(64))
    po_number: Mapped[str] = mapped_column(String(100))
    comment: Mapped[Long]
