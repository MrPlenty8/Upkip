"""Company details for quotes and invoices, and messages a person sends by hand."""

import uuid
from decimal import Decimal
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import select

from app import audit
from app.context import Principal, get_or_404, staff
from app.db import Db
from app.errors import Conflict
from app.models.core import BusinessProfile, OutboundMessage
from app.schemas import Email, Input, NameStr, OptText
from app.services import business
from app.services.contacts import consent_status
from app.services.notify import text_of
from app.services.templates import ESSENTIAL

router = APIRouter(tags=["business"])


class ProfileIn(Input):
    company_name: NameStr
    address: OptText = ""
    email: Email | Literal[""] = ""
    phone: str = Field("", max_length=40)
    registration_number: str = Field("", max_length=200)
    vat_number: str = Field("", max_length=200)
    bank_details: OptText = ""
    quote_terms: OptText = ""
    quote_valid_days: int = Field(14, ge=1, le=365)
    delivery_days: int | None = Field(None, ge=0, le=730)
    markup_pct: Annotated[Decimal, Field(ge=0, le=1000, decimal_places=2)] = Decimal(30)
    freight_price: Annotated[Decimal, Field(ge=0, le=Decimal("99999999"), decimal_places=2)] = Decimal(0)
    invoice_when: Literal["accepted", "delivered"] = "accepted"
    invoice_due_days: int = Field(30, ge=0, le=365)
    send_invoices: bool = True


def profile_out(p: BusinessProfile) -> dict:
    return {k: getattr(p, k) for k in ProfileIn.model_fields}


@router.get("/ops/business")
def get_profile(db: Db, _: Principal = staff("staff.view")):
    return profile_out(business.profile(db))


@router.put("/ops/business")
def save_profile(data: ProfileIn, db: Db, me: Principal = staff("settings.manage")):
    row = db.scalar(select(BusinessProfile).with_for_update())
    if row is None:
        row = BusinessProfile()
        db.add(row)
    before = row.bank_details
    for k, v in data.model_dump().items():
        setattr(row, k, v)
    # Changed bank details redirect money, so the log always says that it happened.
    audit.record(db, me, "business.changed", row, bank_details_changed=before != data.bank_details)
    return profile_out(row)


def _ready(db) -> list[OutboundMessage]:
    rows = db.scalars(select(OutboundMessage).where(OutboundMessage.status == "ready").order_by(OutboundMessage.created_at).limit(200))
    return [m for m in rows if m.event in ESSENTIAL or consent_status(db, m.channel, m.address) == "opted_in"]


@router.get("/ops/outbox")
def outbox(db: Db, _: Principal = staff("message.manage")):
    """Ready-written messages, each with a link that opens WhatsApp or an email with the text filled in."""
    result = []
    for m in _ready(db):
        subject, body = text_of(db, m)
        if m.channel == "whatsapp":
            url = f"https://wa.me/{m.address.lstrip('+')}?text={quote(body, safe='')}"
        else:
            url = f"mailto:{quote(m.address, safe='@')}?subject={quote(subject, safe='')}&body={quote(body, safe='')}"
        result.append({"id": m.id, "channel": m.channel, "to": m.address, "name": m.vars.get("name", ""), "subject": subject,
                       "body": body, "url": url, "created_at": m.created_at})
    return result


def _waiting(db, message_id) -> OutboundMessage:
    m = get_or_404(db, OutboundMessage, message_id, "Message", lock=True)
    if m.status != "ready":
        raise Conflict("Someone already handled this message.")
    return m


@router.post("/ops/outbox/{message_id}/sent", status_code=204)
def mark_sent(message_id: uuid.UUID, db: Db, me: Principal = staff("message.manage")):
    m = _waiting(db, message_id)
    m.status = "accepted"
    audit.record(db, me, "message.sent_by_hand", m, channel=m.channel, event=m.event)


@router.post("/ops/outbox/{message_id}/skip", status_code=204)
def skip(message_id: uuid.UUID, db: Db, me: Principal = staff("message.manage")):
    m = _waiting(db, message_id)
    m.status = "suppressed"
    audit.record(db, me, "message.skipped", m, channel=m.channel, event=m.event)
