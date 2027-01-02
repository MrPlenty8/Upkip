"""Pages that open with a code or a private link instead of a login."""

import re
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Form, Request
from pydantic import Field
from sqlalchemy import select

from app import projections
from app.context import get_or_404
from app.db import Db
from app.errors import NotFound
from app.models.fulfillment import Order, Shipment
from app.models.rfq import Rfq
from app.models.support import Invoice, Ticket
from app.ratelimit import hit
from app.routers.auth import client_ip
from app.routers.rfqs import Files, parse
from app.schemas import Input, NameStr, OptText, Text
from app.security import LinkInvalid, resolve_link
from app.services import documents, drivers, fulfillment, rfqs, tickets

router = APIRouter(prefix="/public", tags=["public pages"])
TEN_MINUTES = 600


def _tracked(db, request: Request, code: str) -> Order:
    hit("track", client_ip(request), 60, TEN_MINUTES)
    found = re.fullmatch(r"(?:TRK)?([0-9A-Z]{5})([0-9A-Z]{5})\d{0,3}", re.sub(r"[^0-9A-Z]", "", code.upper()))
    order = found and db.scalar(select(Order).where(Order.tracking_code == f"TRK-{found[1]}-{found[2]}"))
    if not order:
        raise NotFound("Tracking number")
    return order


@router.get("/track/{code}")
def track(code: str, request: Request, db: Db):
    return projections.tracking_view(_tracked(db, request, code))


class TrackMessage(Input):
    name: NameStr
    body: Text


@router.post("/track/{code}/messages", status_code=201)
def write_about_order(code: str, data: TrackMessage, request: Request, db: Db):
    """Goes to the ticket of this order. The code alone never shows the conversation."""
    order = _tracked(db, request, code)
    hit("track-message", client_ip(request), 10, 3600)
    ticket = get_or_404(db, Ticket, tickets.order_ticket(db, order).id, "Ticket", lock=True)
    tickets.customer_reply(db, ticket, data.body, author_name=data.name, channel="tracking page",
                           actor=f"{data.name} (tracking page)"[:200])
    return {"ref": ticket.ref}


@router.get("/invoices/{token}")
def linked_invoice(token: str, request: Request, db: Db):
    hit("invoice-link", client_ip(request), 120, TEN_MINUTES)
    invoice = db.get(Invoice, resolve_link(db, token, "invoice").subject_id)
    if invoice.status not in ("issued", "paid"):
        raise LinkInvalid
    return projections.invoice_detail(invoice)


# Conversations: one request or one ticket

def _conversation(db, token: str, *, lock: bool = False) -> Rfq | Ticket:
    link = resolve_link(db, token, "request", "ticket")
    return get_or_404(db, Rfq if link.kind == "request" else Ticket, link.subject_id, "Conversation", lock=lock)


def _conversation_out(db, row: Rfq | Ticket) -> dict:
    db.flush()
    db.expire(row)
    if isinstance(row, Rfq):
        return projections.conversation(f"Request {row.ref}", projections.RFQ_STATUS[row.status], row.messages,
                                        row.status in rfqs.OPEN)
    return projections.conversation(row.subject, projections.TICKET_STATUS[row.status], row.messages, True)


@router.get("/conversations/{token}")
def conversation(token: str, request: Request, db: Db):
    hit("conversation-link", client_ip(request), 120, TEN_MINUTES)
    return _conversation_out(db, _conversation(db, token))


class Reply(Input):
    body: Text


@router.post("/conversations/{token}/messages", status_code=201)
def reply(token: str, data: Reply, request: Request, db: Db):
    hit("conversation-reply", client_ip(request), 30, 3600)
    row = _conversation(db, token, lock=True)
    if isinstance(row, Rfq):
        rfqs.customer_reply(db, row.contact_name, row, data.body)
    else:
        contact = tickets.contact_of(db, row)
        name = contact.name if contact else row.org.name
        tickets.customer_reply(db, row, data.body, author_name=name, channel="private link", actor=f"{name} (link)"[:200])
    return _conversation_out(db, row)


# Drivers

def _delivery(db, token: str, *, lock: bool = False) -> tuple[Order, Shipment]:
    shipment_id: uuid.UUID = resolve_link(db, token, "driver").subject_id
    shipment = get_or_404(db, Shipment, shipment_id, "Delivery")
    if not lock:
        return shipment.order, shipment
    order = fulfillment.lock_order(db, shipment.order_id)
    resolve_link(db, token, "driver")  # it may have been replaced while we waited
    return order, get_or_404(db, Shipment, shipment_id, "Delivery", lock=True)


def _delivery_out(db, order: Order, shipment: Shipment) -> dict:
    db.flush()
    db.expire(shipment)
    return projections.driver_view(shipment, db.get(Rfq, order.rfq_id))


@router.get("/driver/{token}")
def delivery(token: str, request: Request, db: Db):
    hit("driver-link", client_ip(request), 120, TEN_MINUTES)
    return _delivery_out(db, *_delivery(db, token))


class DriverUpdate(Input):
    request_key: str = Field(pattern=r"^[0-9a-f]{16,60}$")
    status: Literal["in_transit", "out_for_delivery", "delivered", "exception"]
    location: str = Field("", max_length=150)
    note: OptText = ""
    received_by: str = Field("", max_length=200)


@router.post("/driver/{token}/updates", status_code=201)
def driver_update(token: str, request: Request, db: Db, payload: Annotated[str, Form(max_length=20_000)], files: Files = []):  # noqa: B006
    hit("driver-update", client_ip(request), 60, TEN_MINUTES)
    data = parse(DriverUpdate, payload)
    photos = documents.read_uploads(files)
    order, shipment = _delivery(db, token, lock=True)
    drivers.update(db, order, shipment, data.request_key, data.status, location=data.location, note=data.note,
                   received_by=data.received_by, photos=photos)
    return _delivery_out(db, order, shipment)
