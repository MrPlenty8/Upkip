"""Webhooks, alerts, failure queue, dashboard and reconciliation."""

import hmac
import json
import uuid
from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Header, Request
from sqlalchemy import func, or_, select
from starlette.concurrency import run_in_threadpool

from app import audit
from app.clock import now
from app.context import Principal, get_or_404, staff
from app.db import Db, SessionLocal
from app.errors import Conflict, Invalid, Unauthenticated
from app.models.core import Job, OutboundMessage, StaffAlert
from app.models.fulfillment import ExceptionCase, InventoryItem, Order, OrderLine, Task
from app.models.quoting import QuoteVersion
from app.models.rfq import Rfq
from app.models.support import InboundMessage, IntegrationEvent, Payment, Ticket
from app.schemas import Input, Text
from app.security import webhook_signature
from app.services import fulfillment, inbound, pipeline, worklist

router = APIRouter(tags=["operations"])
MAX_WEBHOOK_BYTES = 256 * 1024


@router.post("/webhooks/{kind}", status_code=202)
async def webhook(
    kind: Literal["message", "receipt", "tracking", "payment"], request: Request,
    x_upkip_signature: Annotated[str, Header()] = "",
):
    raw = b""
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > MAX_WEBHOOK_BYTES:
            raise Invalid("Payload too large.")
    if not hmac.compare_digest(webhook_signature(raw).encode(), x_upkip_signature.encode()):
        raise Unauthenticated("Invalid signature.")
    try:
        payload = json.loads(raw)
        external_id = payload["external_id"]
        if not isinstance(external_id, str) or not 0 < len(external_id) <= 200:
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise Invalid("Expected a JSON object with an external_id.") from None

    def save() -> bool:
        with SessionLocal.begin() as db:
            return inbound.ingest(db, kind, external_id, payload)

    return {"accepted": True, "duplicate": not await run_in_threadpool(save)}


# Alerts

def _my_alerts(me: Principal):
    query = select(StaffAlert).where(StaffAlert.acknowledged_at.is_(None))
    if me.role in ("ops_manager", "sysadmin"):
        return query
    return query.where(or_(StaffAlert.assignee_id == me.user.id,
                           (StaffAlert.owner_role == me.role) & StaffAlert.assignee_id.is_(None)))


@router.get("/ops/alerts")
def alerts(db: Db, me: Principal = staff("alert.view")):
    rows = db.scalars(_my_alerts(me).order_by(StaffAlert.created_at.desc()).limit(100))
    return [{"id": a.id, "kind": a.kind, "title": a.title, "severity": a.severity, "entity_type": a.entity_type,
             "entity_id": a.entity_id, "owner_role": a.owner_role, "created_at": a.created_at} for a in rows]


@router.post("/ops/alerts/{alert_id}/acknowledge", status_code=204)
def acknowledge(alert_id: uuid.UUID, db: Db, me: Principal = staff("alert.view")):
    a = get_or_404(db, StaffAlert, alert_id, "Alert")
    if a.acknowledged_at is None:
        a.acknowledged_at, a.acknowledged_by_id = now(), me.user.id


@router.get("/ops/dashboard")
def dashboard(db: Db, me: Principal = staff("staff.view")):
    """Counts of open work, limited to what this role can open."""
    t = now()

    def count(model, *where) -> int:
        return db.scalar(select(func.count()).select_from(model).where(*where))

    result = {"alerts": db.scalar(select(func.count()).select_from(_my_alerts(me).subquery()))}
    if me.can("rfq.view"):
        result["requests"] = count(Rfq, Rfq.status.in_(["new", "sourcing"]))
        result["requests_overdue"] = count(Rfq, Rfq.status.in_(["new", "sourcing"]), Rfq.due_at < t)
    if me.can("quote.view"):
        result["quotes_to_approve"] = count(QuoteVersion, QuoteVersion.status == "pending_approval")
    if me.can("task.view"):
        result["tasks"] = count(Task, Task.status.in_(fulfillment.ACTIVE))
        result["tasks_overdue"] = count(Task, Task.status.in_(fulfillment.ACTIVE), Task.due_at < t)
    result["orders"] = count(Order, Order.status == "open")
    result["tickets"] = count(Ticket, Ticket.status == "open")
    result["exceptions"] = count(ExceptionCase, ExceptionCase.status == "open")
    if me.can("message.view"):
        result["inbox"] = count(InboundMessage, InboundMessage.status == "unassigned")
    if me.can("failure.view"):
        result["failures"] = count(Job, Job.status == "dead")
    return result


@router.get("/ops/pipeline")
def process(db: Db, _: Principal = staff("rfq.view")):
    return pipeline.pipeline(db)


@router.get("/ops/queue")
def queue(db: Db, me: Principal = staff("staff.view")):
    return worklist.worklist(db, me)


# Failure queue

@router.get("/ops/failures")
def failures(db: Db, _: Principal = staff("failure.view")):
    rows = db.scalars(select(Job).where(Job.status == "dead").order_by(Job.updated_at.desc()).limit(200))
    result = []
    for j in rows:
        about = {}
        if j.kind == "send_message" and (m := db.get(OutboundMessage, uuid.UUID(j.payload["message_id"]))):
            about = {"event": m.event, "channel": m.channel, "to": m.address}
        elif j.kind == "process_event" and (e := db.get(IntegrationEvent, uuid.UUID(j.payload["event_id"]))):
            about = {"kind": e.kind, "external_id": e.external_id, "payload": e.payload}
        result.append({"id": j.id, "kind": j.kind, "owner_role": j.owner_role, "attempts": j.attempts,
                       "error": j.last_error, "failed_at": j.updated_at, "about": about})
    return result


def _dead(db, job_id) -> Job:
    job = get_or_404(db, Job, job_id, "Failure", lock=True)
    if job.status != "dead":
        raise Conflict("Someone already handled this failure.")
    return job


@router.post("/ops/failures/{job_id}/retry", status_code=202)
def retry(job_id: uuid.UUID, db: Db, me: Principal = staff("failure.manage")):
    job = _dead(db, job_id)
    job.status, job.attempts, job.run_at = "queued", 0, now()
    audit.record(db, me, "job.retried", job, kind=job.kind)
    return {"queued": True}


class DismissIn(Input):
    note: Text


@router.post("/ops/failures/{job_id}/dismiss", status_code=204)
def dismiss(job_id: uuid.UUID, data: DismissIn, db: Db, me: Principal = staff("failure.manage")):
    job = _dead(db, job_id)
    job.status, job.resolution_note = "dismissed", data.note
    audit.record(db, me, "job.dismissed", job, kind=job.kind, note=data.note)


@router.get("/ops/reconciliation")
def reconciliation(db: Db, _: Principal = staff("failure.view")):
    """Differences between records that should agree. Every list should be empty."""
    t = now()
    held = dict(db.execute(
        select(OrderLine.inventory_item_id, func.sum(OrderLine.reserved)).where(OrderLine.inventory_item_id.is_not(None))
        .group_by(OrderLine.inventory_item_id)
    ).all())
    stock = [{"sku": i.sku, "reserved": i.reserved, "held_by_orders": held.get(i.id, 0)}
             for i in db.scalars(select(InventoryItem)) if i.reserved != held.get(i.id, 0)]
    events = db.scalars(select(IntegrationEvent).where(
        or_(IntegrationEvent.status == "failed",
            (IntegrationEvent.status == "received") & (IntegrationEvent.created_at < t - timedelta(hours=1)))).limit(200))
    messages = db.scalars(select(OutboundMessage).where(
        OutboundMessage.status == "accepted", OutboundMessage.provider != "fake",
        OutboundMessage.updated_at < t - timedelta(days=1)).limit(200))
    payments = db.scalars(select(Payment).where(Payment.status == "mismatch").limit(200))
    return {
        "stock": stock,
        "integration_events": [{"kind": e.kind, "external_id": e.external_id, "status": e.status} for e in events],
        "messages_without_receipt": [{"event": m.event, "channel": m.channel, "sent": m.updated_at} for m in messages],
        "payments": [{"reference": p.external_id, "amount": p.amount, "currency": p.currency, "note": p.note} for p in payments],
    }
