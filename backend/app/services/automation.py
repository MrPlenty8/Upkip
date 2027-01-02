"""Moves work to its next step. Nothing here sends to a supplier. The one thing sent to a customer is an
invoice for the quote they accepted, and only after the owner filled in the bank details to pay into.

Each job handles one order, so locks are always taken as order first, then stock.
"""

import uuid
from collections import defaultdict
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import jobs
from app.clock import now
from app.models.fulfillment import Order, OrderLine
from app.models.quoting import QuoteLine, SupplierOfferLine, SupplierRequest
from app.models.support import Invoice, ReturnRequest, Ticket
from app.services import business

ACTOR = "system"
DEFAULT_LEAD_DAYS = 14
PRIORITY = {"urgent": 0, "high": 1, "normal": 2, "low": 3}


def queue(db: Session, kind: str, order_id: uuid.UUID, *, once: bool = False) -> None:
    jobs.enqueue(db, kind, {"order_id": str(order_id)}, owner_role="admin",
                 dedupe_key=f"{kind}:{order_id}" if once else None)


def stock_increased(db: Session, item_ids, *, exclude: uuid.UUID | None = None) -> None:
    """Offer new or freed stock to the orders waiting for it, most pressing first."""
    waiting = db.scalars(
        select(Order).join(OrderLine).where(
            Order.status == "open", Order.fulfillment_mode == "owned", OrderLine.inventory_item_id.in_(set(item_ids)),
            OrderLine.reserved + OrderLine.shipped < OrderLine.quantity,
        )
    ).unique().all()
    for order in sorted(waiting, key=lambda o: (PRIORITY.get(o.priority, 2), o.promised_date is None,
                                                o.promised_date or now().date(), o.created_at)):
        if order.id != exclude:
            queue(db, "reserve_order", order.id)


def _order(db: Session, payload: dict) -> Order:
    from app.services import fulfillment

    return fulfillment.lock_order(db, uuid.UUID(payload["order_id"]))


@jobs.handler("draft_purchase_orders")
def draft_purchase_orders(db: Session, payload: dict) -> None:
    from app.services import fulfillment

    order = _order(db, payload)
    if order.status != "open" or order.fulfillment_mode != "procure":
        return
    quoted = {li.line_no: li for li in db.scalars(select(QuoteLine).where(QuoteLine.version_id == order.quote_version_id))}
    covered = fulfillment.covered(db, order, ("draft", "sent", "received"))
    groups, requests = defaultdict(list), {}
    for line in order.lines:
        source = quoted[line.line_no]
        needed = line.quantity - covered[line.id]
        if source.supplier_request_id is None or needed <= 0:
            continue  # someone still has to choose a supplier
        request = db.get(SupplierRequest, source.supplier_request_id)
        if not request.supplier.is_active:
            continue
        requests[request.id] = request
        groups[(request.supplier_id, source.cost_currency)].append((line.id, needed, source.unit_cost, request.id))
    for (_, currency), rows in groups.items():
        lead = db.scalars(select(SupplierOfferLine.lead_time_days).where(
            SupplierOfferLine.request_id.in_({r[3] for r in rows}), SupplierOfferLine.lead_time_days.is_not(None))).all()
        expected = now().date() + timedelta(days=max(lead, default=DEFAULT_LEAD_DAYS))
        fulfillment.create_purchase_order(db, ACTOR, order, requests[rows[0][3]].supplier, currency, expected,
                                          [r[:3] for r in rows])


@jobs.handler("reserve_order")
def reserve_order(db: Session, payload: dict) -> None:
    from app.services import fulfillment

    order = _order(db, payload)
    if order.status == "open" and any(li.reserved + li.shipped < li.quantity for li in order.lines):
        fulfillment.reserve(db, order, ACTOR)


@jobs.handler("draft_invoice")
def draft_invoice(db: Session, payload: dict) -> None:
    from app.services import billing

    order = _order(db, payload)
    live = db.scalar(select(Invoice.id).where(Invoice.order_id == order.id, Invoice.status != "void"))
    if order.status == "cancelled" or live:
        return
    profile = business.profile(db)
    invoice = billing.create(db, ACTOR, order, now().date() + timedelta(days=profile.invoice_due_days))
    if profile.send_invoices and profile.bank_details:
        db.flush()
        billing.issue(db, ACTOR, invoice)


@jobs.handler("close_order")
def close_order(db: Session, payload: dict) -> None:
    from app.services import fulfillment

    order = _order(db, payload)
    paid = db.scalar(select(Invoice.id).where(Invoice.order_id == order.id, Invoice.status == "paid"))
    ticket = db.scalar(select(Ticket.id).where(
        Ticket.order_id == order.id, Ticket.status.not_in(["resolved", "following"])).limit(1))
    returning = db.scalar(select(ReturnRequest.id).where(
        ReturnRequest.order_id == order.id, ReturnRequest.status.not_in(["resolved", "rejected"])).limit(1))
    if order.status == "delivered" and paid and not ticket and not returning:
        fulfillment.close(db, ACTOR, order)
