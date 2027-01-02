from datetime import date, datetime

from sqlalchemy import CheckConstraint, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Id, Json, Long, Money, Name, Qty, Row, Short, fk
from app.models.core import Organization, User
from app.models.fulfillment import Order, OrderLine


class Ticket(Row, Base):
    __tablename__ = "tickets"
    ref: Mapped[Short] = mapped_column(unique=True)
    dedupe_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    org_id: Mapped[Id] = fk("organizations")
    opened_by_id: Mapped[Id | None] = fk("users")
    order_id: Mapped[Id | None] = fk("orders")
    order_line_id: Mapped[Id | None] = fk("order_lines", index=False)
    shipment_id: Mapped[Id | None] = fk("shipments", index=False)
    package_id: Mapped[Id | None] = fk("packages", index=False)
    category: Mapped[Short]
    priority: Mapped[Short]
    subject: Mapped[Name]
    status: Mapped[Short] = mapped_column(default="open", index=True)
    # following (goes with an order, nobody waits for an answer) | open | waiting_customer | resolved
    assignee_id: Mapped[Id | None] = fk("users")
    first_response_due: Mapped[datetime]
    first_responded_at: Mapped[datetime | None]
    resolution_due: Mapped[datetime]
    waiting_since: Mapped[datetime | None]
    resolved_at: Mapped[datetime | None]
    resolution_code: Mapped[Short | None]
    resolution_summary: Mapped[Long | None]
    org: Mapped[Organization] = relationship()
    order: Mapped[Order | None] = relationship()
    assignee: Mapped[User | None] = relationship(foreign_keys=[assignee_id])
    opened_by: Mapped[User | None] = relationship(foreign_keys=[opened_by_id])
    messages: Mapped[list["TicketMessage"]] = relationship(order_by="TicketMessage.created_at")


class TicketMessage(Row, Base):
    __tablename__ = "ticket_messages"
    ticket_id: Mapped[Id] = fk("tickets")
    author_id: Mapped[Id | None] = fk("users", index=False)
    author_name: Mapped[Name]
    from_customer: Mapped[bool]
    internal: Mapped[bool] = mapped_column(default=False)
    channel: Mapped[Short] = mapped_column(default="portal")
    body: Mapped[Long]


class ReturnRequest(Row, Base):
    __tablename__ = "returns"
    ref: Mapped[Short] = mapped_column(unique=True)
    org_id: Mapped[Id] = fk("organizations")
    order_id: Mapped[Id] = fk("orders")
    requested_by_id: Mapped[Id | None] = fk("users", index=False)
    status: Mapped[Short] = mapped_column(default="requested", index=True)
    # requested | approved | rejected | received | inspected | resolved
    reason: Mapped[Long]
    customer_note: Mapped[Long] = mapped_column(default="")  # instructions, rejection reason or outcome
    inspection_note: Mapped[Long] = mapped_column(default="")
    resolution: Mapped[Short | None]  # refund | credit | replacement | none
    order: Mapped[Order] = relationship()
    org: Mapped[Organization] = relationship()
    lines: Mapped[list["ReturnLine"]] = relationship()


class ReturnLine(Row, Base):
    __tablename__ = "return_lines"
    return_id: Mapped[Id] = fk("returns")
    order_line_id: Mapped[Id] = fk("order_lines")
    quantity: Mapped[Qty]
    disposition: Mapped[Short | None]  # restock | scrap
    order_line: Mapped[OrderLine] = relationship()
    __table_args__ = (UniqueConstraint("return_id", "order_line_id"), CheckConstraint("quantity > 0", name="quantity"))


class IntegrationEvent(Row, Base):
    """Raw inbound payload, kept so it can be replayed."""

    __tablename__ = "integration_events"
    kind: Mapped[Short]  # message | receipt | tracking | payment
    external_id: Mapped[str] = mapped_column(String(200))
    payload: Mapped[Json]
    status: Mapped[Short] = mapped_column(default="received", index=True)  # received | processed | failed
    error: Mapped[Long | None]
    __table_args__ = (UniqueConstraint("kind", "external_id"),)


class InboundMessage(Row, Base):
    __tablename__ = "inbound_messages"
    event_id: Mapped[Id] = fk("integration_events", unique=True)
    channel: Mapped[Short]
    from_address: Mapped[str] = mapped_column(String(254))
    body: Mapped[Long]
    status: Mapped[Short] = mapped_column(index=True)  # unassigned | attached | consent | dismissed
    ticket_id: Mapped[Id | None] = fk("tickets")
    reason: Mapped[Name] = mapped_column(default="")


class Invoice(Row, Base):
    __tablename__ = "invoices"
    ref: Mapped[Short] = mapped_column(unique=True)
    org_id: Mapped[Id] = fk("organizations")
    order_id: Mapped[Id] = fk("orders")
    status: Mapped[Short] = mapped_column(default="draft", index=True)  # draft | issued | paid | void
    currency: Mapped[str] = mapped_column(String(3))
    total: Mapped[Money]
    # Tax rules are not decided; nothing here is a tax invoice.
    tax_status: Mapped[Short] = mapped_column(default="unconfirmed")
    due_date: Mapped[date]
    issued_at: Mapped[datetime | None]
    paid_at: Mapped[datetime | None]
    org: Mapped[Organization] = relationship()
    order: Mapped[Order] = relationship()
    links: Mapped[list["PaymentLink"]] = relationship(order_by="PaymentLink.created_at")
    payments: Mapped[list["Payment"]] = relationship(order_by="Payment.created_at")
    __table_args__ = (
        Index("uq_invoices_one_live", "order_id", unique=True, postgresql_where=text("status <> 'void'")),
    )


class PaymentLink(Row, Base):
    __tablename__ = "payment_links"
    invoice_id: Mapped[Id] = fk("invoices")
    provider: Mapped[Short]
    external_id: Mapped[str] = mapped_column(String(200), unique=True)
    url: Mapped[str] = mapped_column(String(1000))
    amount: Mapped[Money]
    currency: Mapped[str] = mapped_column(String(3))


class Payment(Row, Base):
    __tablename__ = "payments"
    invoice_id: Mapped[Id | None] = fk("invoices")
    source: Mapped[Short]  # provider name | manual
    external_id: Mapped[str] = mapped_column(String(200), unique=True)
    amount: Mapped[Money]
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[Short]  # applied | mismatch
    note: Mapped[Long] = mapped_column(default="")
