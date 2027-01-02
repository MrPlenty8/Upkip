import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Form, Request
from pydantic import Field
from sqlalchemy import select

from app import audit, projections
from app.clock import now
from app.context import Principal, customer, get_or_404, staff
from app.db import Db
from app.errors import Conflict, Invalid, NotFound
from app.models.core import AccessLink
from app.models.quoting import Quote, QuoteVersion, Supplier, SupplierOfferLine, SupplierRequest
from app.models.rfq import Rfq
from app.ratelimit import hit
from app.refs import next_ref
from app.routers.auth import client_ip
from app.routers.rfqs import Files, parse
from app.schemas import Currency, Email, Input, NameStr, OptText, Phone, Text
from app.security import link_url, resolve_link
from app.services import documents, drafting, quotes
from app.services.notify import Contact, notify
from app.services.rfqs import Quantity

router = APIRouter(tags=["sourcing and quotes"])


# Suppliers

class SupplierIn(Input):
    name: NameStr
    contact_name: str = Field("", max_length=200)
    email: Email
    phone: Phone | None = None
    country: str = Field("", max_length=80)
    notes: OptText = ""
    is_active: bool = True


def supplier_out(s: Supplier) -> dict:
    return {k: getattr(s, k) for k in ("id", *SupplierIn.model_fields)}


@router.get("/ops/suppliers")
def list_suppliers(db: Db, _: Principal = staff("supplier.view")):
    return [supplier_out(s) for s in db.scalars(select(Supplier).order_by(Supplier.name))]


@router.post("/ops/suppliers", status_code=201)
def create_supplier(data: SupplierIn, db: Db, me: Principal = staff("supplier.manage")):
    s = Supplier(**data.model_dump())
    db.add(s)
    audit.record(db, me, "supplier.created", s, name=s.name)
    return supplier_out(s)


@router.put("/ops/suppliers/{supplier_id}")
def change_supplier(supplier_id: uuid.UUID, data: SupplierIn, db: Db, me: Principal = staff("supplier.manage")):
    s = get_or_404(db, Supplier, supplier_id, "Supplier")
    for k, v in data.model_dump().items():
        setattr(s, k, v)
    audit.record(db, me, "supplier.changed", s, name=s.name, is_active=s.is_active)
    return supplier_out(s)


# Price requests

class PriceRequestIn(Input):
    supplier_id: uuid.UUID
    deadline: date


class OfferLineIn(Input):
    rfq_item_id: uuid.UUID
    unit_cost: quotes.Amount
    lead_time_days: int | None = Field(None, ge=0, le=730)
    minimum_quantity: Quantity | None = None


class OfferIn(Input):
    currency: Currency
    freight_cost: quotes.CashAmount = 0
    valid_until: date | None = None
    notes: OptText = ""
    lines: list[OfferLineIn] = Field(min_length=1, max_length=100)


def request_out(r: SupplierRequest) -> dict:
    return {
        "id": r.id, "ref": r.ref, "supplier": {"id": r.supplier.id, "name": r.supplier.name}, "status": r.status,
        "deadline": r.deadline, "overdue": r.status == "requested" and r.deadline < now().date(),
        "currency": r.currency, "freight_cost": r.freight_cost, "valid_until": r.valid_until, "notes": r.notes,
        "lines": [
            {"rfq_item_id": li.rfq_item_id, "description": li.item.description, "unit_cost": li.unit_cost,
             "lead_time_days": li.lead_time_days, "minimum_quantity": li.minimum_quantity}
            for li in sorted(r.lines, key=lambda x: x.item.line_no)
        ],
    }


@router.get("/ops/rfqs/{rfq_id}/supplier-requests")
def list_requests(rfq_id: uuid.UUID, db: Db, _: Principal = staff("cost.view")):
    rows = db.scalars(select(SupplierRequest).where(SupplierRequest.rfq_id == rfq_id).order_by(SupplierRequest.created_at))
    return [request_out(r) for r in rows]


@router.post("/ops/rfqs/{rfq_id}/supplier-requests", status_code=201)
def request_price(rfq_id: uuid.UUID, data: PriceRequestIn, db: Db, me: Principal = staff("supplier.manage")):
    rfq = get_or_404(db, Rfq, rfq_id, "Request", lock=True)
    supplier = get_or_404(db, Supplier, data.supplier_id, "Supplier")
    if rfq.status not in ("new", "sourcing"):
        raise Conflict("Prices can be requested only while a request is being sourced.")
    if not supplier.is_active:
        raise Conflict("This supplier is inactive.")
    if data.deadline < now().date():
        raise Invalid("Choose a deadline that is not in the past.", fields={"deadline": "In the past."})
    row = SupplierRequest(ref=next_ref(db, "SRQ"), rfq_id=rfq.id, supplier=supplier, deadline=data.deadline)
    db.add(row)
    rfq.status = "sourcing"
    db.flush()
    items = "\n".join(f"- {i.quantity.normalize():f} {i.unit}: {i.description}. {i.specifications}".strip() for i in rfq.items)
    notify(db, "supplier_request", Contact(supplier.contact_name or supplier.name, supplier.email), row, ref=row.ref,
           deadline=data.deadline.isoformat(), items=items)
    audit.record(db, me, "supplier_request.sent", row, org_id=rfq.org_id, rfq=rfq.ref, supplier=supplier.name)
    return request_out(row)


@router.put("/ops/supplier-requests/{request_id}/offer")
def record_offer(request_id: uuid.UUID, data: OfferIn, db: Db, me: Principal = staff("supplier.manage")):
    row = get_or_404(db, SupplierRequest, request_id, "Price request", lock=True)
    known = {i.id for i in row.rfq.items}
    ids = [li.rfq_item_id for li in data.lines]
    if not set(ids) <= known or len(set(ids)) != len(ids):
        raise Invalid("Each line must match one item of the request.")
    for k in ("currency", "freight_cost", "valid_until", "notes"):
        setattr(row, k, getattr(data, k))
    row.lines.clear()
    db.flush()
    row.lines.extend(SupplierOfferLine(**li.model_dump()) for li in data.lines)
    row.status = "responded"
    audit.record(db, me, "supplier_request.offer_recorded", row, org_id=row.rfq.org_id,
                 currency=data.currency, lines=[li.model_dump() for li in data.lines])
    db.flush()
    db.expire(row, ["lines"])
    return request_out(row)


@router.post("/ops/supplier-requests/{request_id}/decline")
def supplier_declined(request_id: uuid.UUID, db: Db, me: Principal = staff("supplier.manage")):
    row = get_or_404(db, SupplierRequest, request_id, "Price request", lock=True)
    if row.status != "requested":
        raise Conflict("This supplier already answered.")
    row.status = "declined"
    audit.record(db, me, "supplier_request.declined", row, org_id=row.rfq.org_id)
    return request_out(row)


# Staff quotes

def version_out(v: QuoteVersion) -> dict:
    keys = ("id", "version", "status", "fulfillment_mode", "currency", "valid_until", "expected_delivery", "assumptions",
            "internal_notes", "freight_cost", "freight_price", "total", "total_cost", "margin_pct",
            "needs_exception_approval", "approval_reasons", "review_note", "created_by_id", "submitted_by_id",
            "approved_at", "created_at")
    line_keys = ("line_no", "description", "quantity", "unit", "unit_price", "line_total", "unit_cost", "cost_currency",
                 "fx_rate", "supplier_request_id", "inventory_item_id")
    return {k: getattr(v, k) for k in keys} | {
        "ref": v.quote.ref, "rfq": {"id": v.quote.rfq.id, "ref": v.quote.rfq.ref}, "customer": v.quote.org.name,
        "lines": [{k: getattr(li, k) for k in line_keys} for li in v.lines],
    }


@router.get("/ops/quotes")
def list_quotes(db: Db, _: Principal = staff("quote.view"), status: str | None = None):
    query = select(QuoteVersion).order_by(QuoteVersion.created_at.desc()).limit(200)
    if status:
        query = query.where(QuoteVersion.status == status)
    return [
        {k: x for k, x in version_out(v).items() if k not in ("lines", "internal_notes", "assumptions")}
        for v in db.scalars(query)
    ]


@router.get("/ops/rfqs/{rfq_id}/quote-versions")
def rfq_quotes(rfq_id: uuid.UUID, db: Db, _: Principal = staff("quote.view")):
    rows = db.scalars(select(QuoteVersion).join(Quote).where(Quote.rfq_id == rfq_id).order_by(QuoteVersion.version.desc()))
    return [version_out(v) for v in rows]


@router.get("/ops/rfqs/{rfq_id}/quote-draft")
def ready_draft(rfq_id: uuid.UUID, db: Db, me: Principal = staff("quote.manage")):
    """A quote filled in from offers, past prices, stock and the company's usual terms. Nothing is saved."""
    return drafting.draft_for(db, get_or_404(db, Rfq, rfq_id, "Request"))


@router.post("/ops/rfqs/{rfq_id}/quote-versions", status_code=201)
def create_version(rfq_id: uuid.UUID, data: quotes.VersionIn, db: Db, me: Principal = staff("quote.manage"), send: bool = False):
    rfq = get_or_404(db, Rfq, rfq_id, "Request", lock=True)
    v = quotes.create_version(db, me, rfq, data)
    db.flush()
    if send:
        quotes.send_now(db, me, v)
        db.flush()
    db.refresh(v)
    return version_out(v)


def _version(db, version_id) -> QuoteVersion:
    return get_or_404(db, QuoteVersion, version_id, "Quote")


@router.get("/ops/quotes/{version_id}")
def get_version(version_id: uuid.UUID, db: Db, _: Principal = staff("quote.view")):
    return version_out(_version(db, version_id))


@router.put("/ops/quotes/{version_id}")
def update_version(version_id: uuid.UUID, data: quotes.VersionIn, db: Db, me: Principal = staff("quote.manage"), send: bool = False):
    v = _version(db, version_id)
    quotes.update_version(db, me, v, data)
    db.flush()
    if send:
        quotes.send_now(db, me, v)
        db.flush()
    db.refresh(v)
    return version_out(v)


@router.post("/ops/quotes/{version_id}/submit")
def submit(version_id: uuid.UUID, db: Db, me: Principal = staff("quote.manage")):
    v = _version(db, version_id)
    quotes.submit(db, me, v)
    return version_out(v)


@router.post("/ops/quotes/{version_id}/send")
def send_now(version_id: uuid.UUID, db: Db, me: Principal = staff("quote.manage")):
    """Send a draft to the customer, or hold it for approval when its margin or total needs a second look."""
    v = _version(db, version_id)
    quotes.send_now(db, me, v)
    return version_out(v)


class OptionalNote(Input):
    note: OptText = ""


class RequiredNote(Input):
    note: Text


@router.post("/ops/quotes/{version_id}/approve")
def approve(version_id: uuid.UUID, data: OptionalNote, db: Db, me: Principal = staff("quote.approve")):
    v = _version(db, version_id)
    quotes.approve_and_send(db, me, v, data.note)
    return version_out(v)


@router.post("/ops/quotes/{version_id}/reject")
def reject(version_id: uuid.UUID, data: RequiredNote, db: Db, me: Principal = staff("quote.approve")):
    v = _version(db, version_id)
    quotes.reject(db, me, v, data.note)
    return version_out(v)


@router.post("/ops/quotes/{version_id}/link")
def share_link(version_id: uuid.UUID, db: Db, me: Principal = staff("quote.manage")):
    """The customer's secure link, for sending by hand when a message fails."""
    v = _version(db, version_id)
    if v.status != "sent":
        raise Conflict("Only a sent quote has a link.")
    audit.record(db, me, "quote.link_viewed", v, org_id=v.quote.org_id)
    return {"url": link_url(db.get(AccessLink, v.link_id))}


# Customer decisions

class DecisionIn(quotes.Decision):
    decision: Literal["accepted", "declined", "revision_requested"]


class LinkDecisionIn(DecisionIn):
    name: NameStr
    email: Email


def decide(db, v: QuoteVersion, data: DecisionIn, files, *, actor, **who):
    uploads = documents.read_uploads(files)
    if data.decision != "accepted":
        quotes.refuse(db, v, data.decision, data, actor=actor, **who)
        return projections.quote_detail(v)
    already = quotes.order_for(db, v)
    order = quotes.accept(db, v, data, actor=actor, **who)
    if not already:
        documents.store(db, uploads, order, "order_document", org_id=order.org_id, customer_visible=True,
                        uploaded_by_id=who["user_id"])
    return projections.quote_detail(v, order)


def my_version(db, version_id, me: Principal) -> QuoteVersion:
    v = db.scalar(
        select(QuoteVersion).join(Quote)
        .where(QuoteVersion.id == version_id, Quote.org_id == me.org.id, QuoteVersion.approved_at.is_not(None))
    )
    if v is None:
        raise NotFound("Quote")
    return v


@router.get("/portal/quotes")
def my_quotes(db: Db, me: Principal = customer("portal.view")):
    rows = db.scalars(
        select(QuoteVersion).join(Quote).where(Quote.org_id == me.org.id, QuoteVersion.approved_at.is_not(None))
        .order_by(QuoteVersion.approved_at.desc())
    )
    return [projections.quote_row(v) for v in rows]


@router.get("/portal/quotes/{version_id}")
def my_quote(version_id: uuid.UUID, db: Db, me: Principal = customer("portal.view")):
    v = my_version(db, version_id, me)
    return projections.quote_detail(v, quotes.order_for(db, v))


@router.post("/portal/quotes/{version_id}/decision")
def portal_decision(
    version_id: uuid.UUID, request: Request, db: Db, payload: Annotated[str, Form(max_length=20_000)],
    files: Files = [], me: Principal = customer("portal.quote_decide"),  # noqa: B006
):
    return decide(db, my_version(db, version_id, me), parse(DecisionIn, payload), files, actor=me, name=me.user.name,
                  email=me.user.email, user_id=me.user.id, via="portal", ip=client_ip(request))


def linked_version(db, token: str) -> QuoteVersion:
    return db.get(QuoteVersion, resolve_link(db, token, "quote").subject_id)


@router.get("/public/quotes/{token}")
def linked_quote(token: str, request: Request, db: Db):
    hit("quote-link", client_ip(request), 120, 900)
    v = linked_version(db, token)
    return projections.quote_detail(v, quotes.order_for(db, v))


@router.post("/public/quotes/{token}/decision")
def linked_decision(
    token: str, request: Request, db: Db, payload: Annotated[str, Form(max_length=20_000)], files: Files = [],  # noqa: B006
):
    hit("quote-decision", client_ip(request), 30, 900)
    data = parse(LinkDecisionIn, payload)
    return decide(db, linked_version(db, token), data, files, actor=f"{data.name} (secure link)", name=data.name,
                  email=data.email, user_id=None, via="secure_link", ip=client_ip(request))
