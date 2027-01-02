"""What one staff member should do next, across every area they can act in. No prices, costs or suppliers."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.clock import now
from app.context import Principal
from app.models.core import Job, OutboundMessage
from app.models.fulfillment import ExceptionCase, InventoryItem, Order, PurchaseOrder, Task
from app.models.quoting import Quote, QuoteVersion
from app.models.rfq import Rfq
from app.models.support import InboundMessage, Invoice, ReturnRequest, Ticket
from app.services.fulfillment import ACTIVE, TASKS

LIMIT = 200


def worklist(db: Session, me: Principal) -> list[dict]:
    moment = now()
    items: list[dict] = []

    def add(area, action, ref, href, customer=None, due=None, owner=None):
        items.append({"area": area, "action": action, "ref": ref, "href": href, "customer": customer,
                      "due_at": due, "overdue": bool(due and due < moment), "owner": owner})

    if me.can("rfq.manage") or me.can("quote.manage"):
        latest = dict(db.execute(
            select(Quote.rfq_id, QuoteVersion.status).join(QuoteVersion, QuoteVersion.quote_id == Quote.id)
            .order_by(QuoteVersion.version)
        ).all())
        for r in db.scalars(select(Rfq).where(Rfq.status.in_(["new", "sourcing"]))
                            .options(selectinload(Rfq.org), selectinload(Rfq.owner))):
            quote = latest.get(r.id)
            if quote == "pending_approval" or not me.can("rfq.manage" if r.status == "new" else "quote.manage"):
                continue
            if r.org_id is None:
                action = "Confirm which customer this is"
            elif quote == "draft":
                action = "Finish and submit the quote"
            elif quote == "revision_requested":
                action = "Revise the quote"
            elif r.status == "new":
                action = "Review and start sourcing"
            else:
                action = "Collect supplier offers and quote"
            add("Sales", action, r.ref, f"/ops/rfqs/{r.id}", r.org.name if r.org else r.company_name, r.due_at,
                r.owner.name if r.owner else None)

    if me.can("quote.approve"):
        for v in db.scalars(select(QuoteVersion).where(QuoteVersion.status == "pending_approval")
                            .options(selectinload(QuoteVersion.quote).selectinload(Quote.org))):
            add("Sales", "Approve the quote", v.quote.ref, f"/ops/quotes/{v.id}", v.quote.org.name)

    if me.can("task.work") or me.can("procurement.manage"):
        query = select(Task, Order).join(Order, Order.id == Task.order_id).where(Task.status.in_(ACTIVE))
        drafted = set(db.scalars(select(PurchaseOrder.order_id).where(PurchaseOrder.status == "draft")))
        for task, order in db.execute(query.options(selectinload(Order.org), selectinload(Task.assignee))):
            action = f"Blocked: {task.note}" if task.status == "blocked" else TASKS[task.kind][2]
            if task.kind == "procure" and order.id in drafted:
                action = "Check and send the purchase order"
            href = "/ops/returns" if task.kind == "inspect_return" else f"/ops/orders/{order.id}"
            add("Fulfilment", action, order.ref, href, order.org.name, task.due_at,
                task.assignee.name if task.assignee else None)

    if me.can("inventory.manage"):
        for item in db.scalars(select(InventoryItem).where(
                InventoryItem.reorder_level > 0,
                InventoryItem.on_hand - InventoryItem.reserved <= InventoryItem.reorder_level)):
            add("Fulfilment", "Restock this item", item.sku, "/ops/inventory")

    if me.can("return.manage"):
        for r in db.scalars(select(ReturnRequest).where(ReturnRequest.status.in_(["requested", "inspected"]))
                            .options(selectinload(ReturnRequest.org))):
            action = "Approve or reject the return" if r.status == "requested" else "Resolve the return"
            add("Fulfilment", action, r.ref, "/ops/returns", r.org.name)

    if me.can("ticket.work"):
        for t in db.scalars(select(Ticket).where(Ticket.status == "open")
                            .options(selectinload(Ticket.org), selectinload(Ticket.assignee))):
            replied = t.first_responded_at is not None
            add("Support", "Resolve the ticket" if replied else "Send a first reply", t.ref, f"/ops/tickets/{t.id}",
                t.org.name, t.resolution_due if replied else t.first_response_due,
                t.assignee.name if t.assignee else None)

    cases = select(ExceptionCase).where(ExceptionCase.status == "open").options(selectinload(ExceptionCase.owner))
    for c in db.scalars(cases):
        add("Support", c.next_action, c.ref, "/ops/exceptions", due=c.due_at, owner=c.owner.name if c.owner else None)

    if me.can("message.manage"):
        ready = db.scalar(select(func.count()).select_from(OutboundMessage).where(OutboundMessage.status == "ready"))
        if ready:
            add("Support", "Send the ready messages", f"{ready} waiting", "/ops/outbox")
        for m in db.scalars(select(InboundMessage).where(InboundMessage.status == "unassigned")):
            add("Support", "Match an incoming message", m.from_address, "/ops/inbox")

    if me.can("invoice.manage"):
        for i in db.scalars(select(Invoice).where(Invoice.status == "draft").options(selectinload(Invoice.org))):
            add("Money", "Check and issue the invoice", i.ref, f"/ops/invoices/{i.id}", i.org.name)
        billed = select(Invoice.order_id).where(Invoice.status != "void")
        for o in db.scalars(select(Order).where(Order.status.in_(["delivered", "closed"]), Order.id.not_in(billed))
                            .options(selectinload(Order.org))):
            add("Money", "Create the invoice", o.ref, f"/ops/orders/{o.id}", o.org.name)

    if me.can("failure.manage"):
        for j in db.scalars(select(Job).where(Job.status == "dead")):
            add("Admin", "Retry or dismiss a failed automation", j.kind.replace("_", " "), "/ops/failures")

    items.sort(key=lambda i: (not i["overdue"], i["due_at"] is None, i["due_at"] or moment))
    return items[:LIMIT]
