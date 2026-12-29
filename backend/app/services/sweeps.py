"""Scheduled checks. Each is idempotent: alerts and notices are raised once per occurrence."""

import logging
from datetime import timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import audit, jobs
from app.clock import add_business_minutes, now
from app.db import SessionLocal
from app.models.core import AccessLink
from app.models.fulfillment import ExceptionCase, InventoryItem, Order, Shipment, Task
from app.models.quoting import Quote, QuoteVersion, SupplierRequest
from app.models.rfq import Rfq
from app.models.support import InboundMessage, Invoice, ReturnRequest, Ticket
from app.services.exceptions import open_exception
from app.services.notify import notify
from app.services.quotes import end_of_day
from app.services.rfqs import contact

log = logging.getLogger("upkip.sweeps")
DAY = 540  # working minutes


def rfqs(db: Session) -> None:
    t = now()
    for r in db.scalars(select(Rfq).where(Rfq.status.in_(["new", "sourcing"]), Rfq.due_at < t)):
        jobs.alert(db, "rfq_idle", f"{r.ref} is overdue for action", r, owner_role="admin", assignee_id=r.owner_id,
                   dedupe=r.due_at.isoformat())
        if add_business_minutes(r.due_at, DAY) < t:
            jobs.alert(db, "rfq_escalated", f"{r.ref} has been overdue for a working day", r, owner_role="admin",
                       severity="high", dedupe=r.due_at.isoformat())
    for r in db.scalars(select(Rfq).where(Rfq.status == "info_needed", Rfq.updated_at < t - timedelta(days=3))):
        jobs.alert(db, "rfq_info_waiting", f"{r.ref}: no answer from the customer for 3 days", r, owner_role="admin",
                   assignee_id=r.owner_id, dedupe=r.updated_at.isoformat())
    late = select(SupplierRequest).where(SupplierRequest.status == "requested", SupplierRequest.deadline < t.date())
    for s in db.scalars(late):
        jobs.alert(db, "supplier_late", f"{s.ref}: supplier has not answered", s, owner_role="admin")


def quotes(db: Session) -> None:
    t = now()
    soon = (t + timedelta(days=3)).date()
    for v in db.scalars(select(QuoteVersion).where(QuoteVersion.status == "sent", QuoteVersion.valid_until <= soon)):
        quote = db.scalar(select(Quote).where(Quote.id == v.quote_id).with_for_update())
        db.refresh(v)
        if v.status != "sent":
            continue
        if end_of_day(v.valid_until) <= t:
            v.status, quote.rfq.status = "expired", "sourcing"
            audit.record(db, "system", "quote.expired", v, org_id=quote.org_id)
            jobs.alert(db, "quote_expired", f"{quote.ref} expired without an answer", v, owner_role="admin",
                       assignee_id=quote.rfq.owner_id, severity="high")
        elif v.approved_at < t - timedelta(days=1):  # skip quotes that were short-dated from the start
            notify(db, "quote_expiring", contact(quote.rfq), v, org_id=quote.org_id, ref=quote.ref,
                   link=db.get(AccessLink, v.link_id), valid_until=v.valid_until.isoformat())
            jobs.alert(db, "quote_expiring", f"{quote.ref} expires on {v.valid_until}", v, owner_role="admin",
                       assignee_id=quote.rfq.owner_id)


def orders(db: Session) -> None:
    t = now()
    overdue = select(Task).join(Order).where(Task.status.in_(["open", "blocked"]), Task.due_at < t)
    for task in db.scalars(overdue):
        jobs.alert(db, "task_overdue", f"{task.kind.replace('_', ' ').capitalize()} is overdue on {task.order.ref}", task,
                   owner_role=task.owner_role, assignee_id=task.assignee_id)
        if add_business_minutes(task.due_at, DAY) < t:
            jobs.alert(db, "task_escalated", f"{task.kind} has been overdue for a working day on {task.order.ref}", task,
                       owner_role="admin", severity="high")
    late = select(Order).where(Order.status == "open", Order.promised_date < t.date())
    for order in db.scalars(late):
        if any(li.shipped < li.quantity for li in order.lines):
            open_exception(db, "late_dispatch", f"{order.ref} was promised for {order.promised_date} and has not fully shipped.",
                           order=order, dedupe=f"late:{order.id}")
    untracked = select(Shipment).where(Shipment.status != "delivered", Shipment.tracking_number.is_(None),
                                       Shipment.dispatched_at < t - timedelta(days=1))
    for s in db.scalars(untracked):
        jobs.alert(db, "missing_tracking", f"{s.ref} has no tracking number", s, owner_role="admin", severity="high")


def support(db: Session) -> None:
    t = now()
    for ticket in db.scalars(select(Ticket).where(Ticket.status == "open")):
        if ticket.assignee_id is None:
            jobs.alert(db, "ticket_unassigned", f"{ticket.ref} has no owner", ticket, owner_role="admin", severity="high")
        stage = "resolution" if ticket.first_responded_at else "first_response"
        due = ticket.resolution_due if ticket.first_responded_at else ticket.first_response_due
        key = f"{stage}:{due.isoformat()}"
        if due < t:
            jobs.alert(db, "sla_breached", f"{ticket.ref} missed its {stage.replace('_', ' ')} deadline", ticket,
                       owner_role="admin", severity="high", dedupe=key)
        elif due < t + timedelta(hours=1):
            jobs.alert(db, "sla_at_risk", f"{ticket.ref} is close to its {stage.replace('_', ' ')} deadline", ticket,
                       owner_role="admin", assignee_id=ticket.assignee_id, dedupe=key)
    for m in db.scalars(select(InboundMessage).where(InboundMessage.status == "unassigned", InboundMessage.created_at < t - timedelta(hours=4))):
        jobs.alert(db, "inbox_aging", "An unassigned message has waited 4 hours", m, owner_role="admin", severity="high")
    for e in db.scalars(select(ExceptionCase).where(ExceptionCase.status == "open", ExceptionCase.due_at < t)):
        jobs.alert(db, "exception_overdue", f"{e.ref} is overdue", e, owner_role="admin", severity="high",
                   dedupe=e.due_at.isoformat())
    aged = select(ReturnRequest).where(ReturnRequest.status.in_(["approved", "received", "inspected"]),
                                       ReturnRequest.updated_at < t - timedelta(days=7))
    for r in db.scalars(aged):
        jobs.alert(db, "return_aging", f"{r.ref} has not moved for 7 days", r, owner_role="admin", dedupe=r.status)


def invoices(db: Session) -> None:
    for i in db.scalars(select(Invoice).where(Invoice.status == "issued", Invoice.due_date < now().date())):
        jobs.alert(db, "invoice_overdue", f"{i.ref} is overdue", i, owner_role="admin")


def stock(db: Session) -> None:
    low = select(InventoryItem).where(InventoryItem.reorder_level > 0,
                                      InventoryItem.on_hand - InventoryItem.reserved <= InventoryItem.reorder_level)
    for item in db.scalars(low):
        jobs.alert(db, "low_stock", f"{item.sku} is running low: {item.name}", item, owner_role="admin",
                   dedupe=now().date().isoformat())


SWEEPS = (rfqs, quotes, orders, support, invoices, stock)


def run_all() -> None:
    """Run each sweep in its own transaction. Safe with several workers."""
    for sweep in SWEEPS:
        with SessionLocal() as db:
            try:
                key = f"upkip-sweep-{sweep.__name__}"
                if not db.scalar(text("SELECT pg_try_advisory_xact_lock(hashtext(:k))"), {"k": key}):
                    continue
                sweep(db)
                db.commit()
            except Exception:
                db.rollback()
                log.exception("sweep %s failed", sweep.__name__)
