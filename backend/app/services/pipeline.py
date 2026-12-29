"""Where every request is, from received to delivered. No prices, costs or suppliers."""

from datetime import timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.clock import now
from app.models.fulfillment import ExceptionCase, Order, Task
from app.models.quoting import Quote, QuoteVersion
from app.models.rfq import Rfq
from app.services.fulfillment import ACTIVE

DELIVERED_DAYS = 30
STEPS = {  # earliest unfinished warehouse or buying task decides the step
    "procure": "Buying stock", "receive": "Waiting for the supplier's goods", "pick": "Picking", "pack": "Packing",
    "quality": "Quality check", "dispatch": "Ready to dispatch",
}
QUOTE_STEPS = {
    "draft": "Quote being prepared", "pending_approval": "Quote waiting for approval",
    "revision_requested": "Customer asked for changes", "expired": "Quote expired",
}


def pipeline(db: Session) -> dict:
    moment = now()
    versions = {}  # latest quote version per request
    for rfq_id, version_id, status in db.execute(
        select(Quote.rfq_id, QuoteVersion.id, QuoteVersion.status)
        .join(QuoteVersion, QuoteVersion.quote_id == Quote.id).order_by(QuoteVersion.version)
    ):
        versions[rfq_id] = (version_id, status)

    items = []
    open_rfqs = db.scalars(
        select(Rfq).where(Rfq.status.in_(["new", "info_needed", "sourcing", "quoted"]))
        .options(selectinload(Rfq.org), selectinload(Rfq.owner))
    )
    for rfq in open_rfqs:
        status = rfq.resume_status or "new" if rfq.status == "info_needed" else rfq.status
        version_id, version_status = versions.get(rfq.id, (None, None))
        stage = {"new": "received", "sourcing": "sourcing", "quoted": "quoted"}[status]
        href = f"/ops/rfqs/{rfq.id}"
        if rfq.status == "info_needed":
            step = "Waiting for the customer to answer"
        elif status == "quoted":
            step, href = "Waiting for the customer to decide", f"/ops/quotes/{version_id}"
        elif version_status in QUOTE_STEPS:
            step, href = QUOTE_STEPS[version_status], f"/ops/quotes/{version_id}"
        elif status == "new":
            step = "Confirm which customer this is" if rfq.org_id is None else "Review and start sourcing"
        else:
            step = "Collecting supplier offers"
        late = rfq.status in ("new", "sourcing") and rfq.due_at < moment
        items.append(_item(rfq, stage, rfq.ref, step, href, rfq.owner, "Overdue" if late else None))

    orders = list(db.execute(
        select(Order, Rfq).join(Rfq, Rfq.id == Order.rfq_id)
        .where(or_(Order.status == "open", Order.status.in_(["delivered", "closed"])
                   & (Order.updated_at >= moment - timedelta(days=DELIVERED_DAYS))))
        .options(selectinload(Order.org), selectinload(Order.owner), selectinload(Order.lines))
    ))
    ids = [order.id for order, _ in orders]
    tasks, problems = {}, {}
    for task in db.scalars(select(Task).where(Task.order_id.in_(ids), Task.status.in_(ACTIVE), Task.kind.in_(STEPS))):
        tasks.setdefault(task.order_id, []).append(task)
    for case in db.scalars(select(ExceptionCase).where(ExceptionCase.order_id.in_(ids), ExceptionCase.status == "open")
                           .order_by(ExceptionCase.created_at)):
        problems.setdefault(case.order_id, f"Exception: {case.kind.replace('_', ' ')}")

    order_of = list(STEPS)
    for order, rfq in orders:
        waiting = sorted(tasks.get(order.id, []), key=lambda t: order_of.index(t.kind))
        problem = problems.get(order.id)
        if order.status != "open":
            stage, step = "delivered", "Delivered"
        else:
            stage = "shipped" if any(line.shipped for line in order.lines) else "processing"
            step = STEPS[waiting[0].kind] if waiting else "On the way" if stage == "shipped" else "Waiting to start"
            blocked = next((t for t in waiting if t.status == "blocked"), None)
            if not problem and blocked:
                problem = f"Blocked: {blocked.note}"
            if not problem and (any(t.due_at < moment for t in waiting)
                                or (order.promised_date and order.promised_date < moment.date())):
                problem = "Overdue"
        items.append(_item(rfq, stage, order.ref, step, f"/ops/orders/{order.id}", order.owner or rfq.owner, problem,
                           customer=order.org.name))

    closed = db.scalar(select(func.count()).select_from(Rfq).where(Rfq.status.in_(["cancelled", "lost"])))
    closed += db.scalar(select(func.count()).select_from(Order).where(Order.status == "cancelled"))
    items.sort(key=lambda i: (i["problem"] is None, i["received_at"]))
    return {"items": items, "closed_without_order": closed, "delivered_days": DELIVERED_DAYS}


def _item(rfq: Rfq, stage: str, ref: str, step: str, href: str, owner, problem: str | None, customer: str | None = None) -> dict:
    return {
        "id": rfq.id, "stage": stage, "ref": ref, "step": step, "href": href, "problem": problem,
        "customer": customer or (rfq.org.name if rfq.org else rfq.company_name),
        "owner": owner.name if owner else None, "received_at": rfq.created_at,
    }
