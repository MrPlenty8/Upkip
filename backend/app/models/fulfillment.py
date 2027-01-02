import secrets
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Index, Numeric, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Id, Long, Money, Name, Qty, Row, Short, UnitPrice, fk
from app.models.core import Organization, User
from app.models.quoting import Supplier

ZERO = Decimal(0)
# No vowels or look-alikes, so a code can be read out over the phone.
CODE_LETTERS = "23456789BCDFGHJKMNPQRSTVWXYZ"


def new_tracking_code() -> str:
    """Unguessable: anyone who has it can follow the delivery."""
    code = "".join(secrets.choice(CODE_LETTERS) for _ in range(10))
    return f"TRK-{code[:5]}-{code[5:]}"


class InventoryItem(Row, Base):
    __tablename__ = "inventory_items"
    sku: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(500))
    unit: Mapped[Short]
    location: Mapped[str] = mapped_column(String(80), default="")
    on_hand: Mapped[Qty] = mapped_column(default=ZERO)
    reserved: Mapped[Qty] = mapped_column(default=ZERO)
    reorder_level: Mapped[Qty] = mapped_column(default=ZERO)
    __table_args__ = (
        CheckConstraint("reserved >= 0", name="reserved_not_negative"),
        CheckConstraint("on_hand >= reserved", name="not_oversold"),
    )


class StockMovement(Row, Base):
    __tablename__ = "stock_movements"
    item_id: Mapped[Id] = fk("inventory_items")
    kind: Mapped[Short]  # receipt | adjustment | reserve | release | dispatch | return
    quantity: Mapped[Qty]
    order_line_id: Mapped[Id | None] = fk("order_lines")
    reason: Mapped[Long]
    actor: Mapped[Name]
    request_key: Mapped[str | None] = mapped_column(String(100), unique=True)


class Order(Row, Base):
    __tablename__ = "orders"
    ref: Mapped[Short] = mapped_column(unique=True)
    tracking_code: Mapped[Short] = mapped_column(unique=True, default=new_tracking_code)  # opens the public page
    org_id: Mapped[Id] = fk("organizations")
    rfq_id: Mapped[Id] = fk("rfqs")
    quote_version_id: Mapped[Id] = fk("quote_versions", unique=True)  # one order per accepted version
    status: Mapped[Short] = mapped_column(default="open", index=True)  # open | delivered | closed | cancelled
    fulfillment_mode: Mapped[Short]
    currency: Mapped[str] = mapped_column(String(3))
    freight_price: Mapped[Money]
    total: Mapped[Money]
    po_number: Mapped[str] = mapped_column(String(100))
    promised_date: Mapped[date | None]
    priority: Mapped[Short]
    delivery_address: Mapped[Long]
    owner_id: Mapped[Id | None] = fk("users")
    packed_notified: Mapped[bool] = mapped_column(default=False)
    org: Mapped[Organization] = relationship()
    owner: Mapped[User | None] = relationship()
    lines: Mapped[list["OrderLine"]] = relationship(order_by="OrderLine.line_no", back_populates="order")
    events: Mapped[list["OrderEvent"]] = relationship(order_by="OrderEvent.created_at")
    packages: Mapped[list["Package"]] = relationship(order_by="Package.created_at")
    shipments: Mapped[list["Shipment"]] = relationship(order_by="Shipment.created_at", back_populates="order")


class OrderLine(Row, Base):
    __tablename__ = "order_lines"
    order_id: Mapped[Id] = fk("orders")
    line_no: Mapped[int]
    description: Mapped[str] = mapped_column(String(500))
    quantity: Mapped[Qty]
    unit: Mapped[Short]
    unit_price: Mapped[UnitPrice]
    line_total: Mapped[Money]
    supplier_request_id: Mapped[Id | None] = fk("supplier_requests", index=False)
    inventory_item_id: Mapped[Id | None] = fk("inventory_items")
    reserved: Mapped[Qty] = mapped_column(default=ZERO)  # includes picked and packed, not shipped
    picked: Mapped[Qty] = mapped_column(default=ZERO)
    packed: Mapped[Qty] = mapped_column(default=ZERO)
    shipped: Mapped[Qty] = mapped_column(default=ZERO)
    order: Mapped[Order] = relationship(back_populates="lines")
    item: Mapped[InventoryItem | None] = relationship()
    __table_args__ = (
        UniqueConstraint("order_id", "line_no"),
        CheckConstraint("shipped <= packed AND packed <= picked AND picked <= quantity", name="progress"),
        CheckConstraint("reserved >= 0 AND reserved + shipped <= quantity", name="reserved_range"),
    )


class OrderEvent(Row, Base):
    """Timeline entry. Internal by default; customer_text is the only part customers see."""

    __tablename__ = "order_events"
    order_id: Mapped[Id] = fk("orders")
    text: Mapped[Long]
    customer_text: Mapped[Long | None]
    actor: Mapped[Name]


class PurchaseOrder(Row, Base):
    """Our order to a supplier. Private."""

    __tablename__ = "purchase_orders"
    ref: Mapped[Short] = mapped_column(unique=True)
    order_id: Mapped[Id] = fk("orders")
    supplier_id: Mapped[Id] = fk("suppliers")
    status: Mapped[Short] = mapped_column(default="draft")  # draft | sent | received | cancelled
    currency: Mapped[str] = mapped_column(String(3))
    expected_date: Mapped[date]
    supplier: Mapped[Supplier] = relationship()
    order: Mapped[Order] = relationship()
    lines: Mapped[list["PurchaseOrderLine"]] = relationship(back_populates="purchase_order")


class PurchaseOrderLine(Row, Base):
    __tablename__ = "purchase_order_lines"
    purchase_order_id: Mapped[Id] = fk("purchase_orders")
    order_line_id: Mapped[Id] = fk("order_lines")
    quantity: Mapped[Qty]
    unit_cost: Mapped[UnitPrice]
    received: Mapped[Qty] = mapped_column(default=ZERO)
    purchase_order: Mapped[PurchaseOrder] = relationship(back_populates="lines")
    order_line: Mapped[OrderLine] = relationship()
    __table_args__ = (CheckConstraint("received >= 0 AND received <= quantity", name="received_range"),)


class Task(Row, Base):
    __tablename__ = "tasks"
    order_id: Mapped[Id] = fk("orders")
    kind: Mapped[Short]  # procure | receive | pick | pack | quality | dispatch | inspect_return
    status: Mapped[Short] = mapped_column(default="open")  # open | blocked | done | cancelled
    owner_role: Mapped[Short]
    assignee_id: Mapped[Id | None] = fk("users")
    due_at: Mapped[datetime] = mapped_column(index=True)
    subject_id: Mapped[Id | None]  # the return, for inspect_return
    note: Mapped[Long] = mapped_column(default="")
    order: Mapped[Order] = relationship()
    assignee: Mapped[User | None] = relationship()
    __table_args__ = (
        Index(
            "uq_tasks_one_active", "order_id", "kind", "subject_id", unique=True,
            postgresql_where=text("status IN ('open', 'blocked')"), postgresql_nulls_not_distinct=True,
        ),
    )


class Shipment(Row, Base):
    __tablename__ = "shipments"
    ref: Mapped[Short] = mapped_column(unique=True)
    order_id: Mapped[Id] = fk("orders")
    org_id: Mapped[Id] = fk("organizations")
    carrier: Mapped[Name]
    tracking_number: Mapped[str | None] = mapped_column(String(100), index=True)
    status: Mapped[Short] = mapped_column(default="dispatched")
    # dispatched | in_transit | out_for_delivery | exception | delivered
    status_at: Mapped[datetime]
    expected_date: Mapped[date | None]
    dispatched_at: Mapped[datetime]
    delivered_at: Mapped[datetime | None]
    received_by: Mapped[Name] = mapped_column(default="", server_default="")
    driver_name: Mapped[Name] = mapped_column(default="", server_default="")
    driver_phone: Mapped[str | None] = mapped_column(String(20))
    driver_link_id: Mapped[Id | None] = fk("access_links", index=False)
    order: Mapped[Order] = relationship(back_populates="shipments")
    tracking: Mapped[list["TrackingEvent"]] = relationship(order_by="TrackingEvent.occurred_at")
    packages: Mapped[list["Package"]] = relationship(back_populates="shipment", overlaps="packages")


class Package(Row, Base):
    __tablename__ = "packages"
    ref: Mapped[Short] = mapped_column(unique=True)
    order_id: Mapped[Id] = fk("orders")
    shipment_id: Mapped[Id | None] = fk("shipments")
    status: Mapped[Short] = mapped_column(default="packed")  # packed | passed | failed | shipped | voided
    # Unknown when an order is sent in one step without measuring.
    weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))
    length_cm: Mapped[Decimal | None] = mapped_column(Numeric(8, 1))
    width_cm: Mapped[Decimal | None] = mapped_column(Numeric(8, 1))
    height_cm: Mapped[Decimal | None] = mapped_column(Numeric(8, 1))
    packed_by: Mapped[Name]
    checked_by: Mapped[Name | None]
    quality_note: Mapped[Long] = mapped_column(default="")
    lines: Mapped[list["PackageLine"]] = relationship()
    shipment: Mapped[Shipment | None] = relationship(back_populates="packages", overlaps="packages")


class PackageLine(Row, Base):
    __tablename__ = "package_lines"
    package_id: Mapped[Id] = fk("packages")
    order_line_id: Mapped[Id] = fk("order_lines")
    quantity: Mapped[Qty]
    order_line: Mapped[OrderLine] = relationship()
    __table_args__ = (UniqueConstraint("package_id", "order_line_id"), CheckConstraint("quantity > 0", name="quantity"))


class TrackingEvent(Row, Base):
    __tablename__ = "tracking_events"
    shipment_id: Mapped[Id] = fk("shipments")
    status: Mapped[Short]
    occurred_at: Mapped[datetime]
    location: Mapped[Name]
    internal_note: Mapped[Long]
    source: Mapped[Short]  # staff | carrier | driver
    external_id: Mapped[str | None] = mapped_column(String(200), unique=True)


class ExceptionCase(Row, Base):
    __tablename__ = "exception_cases"
    ref: Mapped[Short] = mapped_column(unique=True)
    dedupe_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    order_id: Mapped[Id | None] = fk("orders")
    shipment_id: Mapped[Id | None] = fk("shipments", index=False)
    kind: Mapped[Short]
    severity: Mapped[Short]  # low | normal | high | critical
    status: Mapped[Short] = mapped_column(default="open", index=True)  # open | resolved
    description: Mapped[Long]
    owner_role: Mapped[Short]
    owner_id: Mapped[Id | None] = fk("users")
    next_action: Mapped[Long]
    communication_plan: Mapped[Long]
    due_at: Mapped[datetime]
    resolution: Mapped[Long | None]
    resolved_at: Mapped[datetime | None]
    order: Mapped[Order | None] = relationship()
    owner: Mapped[User | None] = relationship()
