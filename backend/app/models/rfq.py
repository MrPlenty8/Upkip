from datetime import date, datetime

from sqlalchemy import CheckConstraint, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Id, Long, Name, Qty, Row, Short, fk
from app.models.core import Organization, User


class Rfq(Row, Base):
    __tablename__ = "rfqs"
    ref: Mapped[Short] = mapped_column(unique=True)
    # Empty until staff confirm which customer sent a public request.
    org_id: Mapped[Id | None] = fk("organizations")
    idempotency_key: Mapped[str | None] = mapped_column(String(100), unique=True)
    source: Mapped[Short]  # public | portal | website
    content_hash: Mapped[str | None] = mapped_column(String(64))  # website only: spots a reused id
    company_name: Mapped[Name]
    contact_name: Mapped[Name]
    contact_email: Mapped[str] = mapped_column(String(254), index=True)  # empty when only a phone was given
    contact_phone: Mapped[str | None] = mapped_column(String(20))
    preferred_channel: Mapped[Short] = mapped_column(default="email")
    destination_country: Mapped[str] = mapped_column(String(80))
    destination_city: Mapped[str] = mapped_column(String(120))
    delivery_address: Mapped[Long]
    required_date: Mapped[date | None]
    currency: Mapped[str] = mapped_column(String(3))
    details: Mapped[Long]
    status: Mapped[Short] = mapped_column(default="new", index=True)
    # new | info_needed | sourcing | quoted | won | lost | cancelled
    resume_status: Mapped[Short | None]
    priority: Mapped[Short] = mapped_column(default="normal")
    owner_id: Mapped[Id | None] = fk("users")
    due_at: Mapped[datetime]
    org: Mapped[Organization | None] = relationship()
    owner: Mapped[User | None] = relationship()
    items: Mapped[list["RfqItem"]] = relationship(order_by="RfqItem.line_no", back_populates="rfq")
    messages: Mapped[list["RfqMessage"]] = relationship(order_by="RfqMessage.created_at")


class RfqItem(Row, Base):
    __tablename__ = "rfq_items"
    rfq_id: Mapped[Id] = fk("rfqs")
    line_no: Mapped[int]
    description: Mapped[str] = mapped_column(String(500))
    quantity: Mapped[Qty]
    unit: Mapped[Short]
    specifications: Mapped[Long]
    rfq: Mapped[Rfq] = relationship(back_populates="items")
    __table_args__ = (UniqueConstraint("rfq_id", "line_no"), CheckConstraint("quantity > 0", name="quantity_positive"))


class RfqMessage(Row, Base):
    __tablename__ = "rfq_messages"
    rfq_id: Mapped[Id] = fk("rfqs")
    author_id: Mapped[Id | None] = fk("users", index=False)
    author_name: Mapped[Name]
    from_customer: Mapped[bool]
    internal: Mapped[bool] = mapped_column(default=False)
    body: Mapped[Long]


class Document(Row, Base):
    __tablename__ = "documents"
    org_id: Mapped[Id | None] = fk("organizations")
    entity_type: Mapped[Short]
    entity_id: Mapped[Id] = mapped_column(index=True)
    kind: Mapped[Short]
    filename: Mapped[Name]
    content_type: Mapped[str] = mapped_column(String(120))
    size: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(100), unique=True)
    customer_visible: Mapped[bool]
    scan_status: Mapped[Short] = mapped_column(default="not_scanned")
    uploaded_by_id: Mapped[Id | None] = fk("users", index=False)
