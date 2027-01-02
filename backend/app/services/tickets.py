from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit, jobs
from app.clock import add_business_minutes, now
from app.context import Principal
from app.errors import Conflict, Invalid
from app.models.core import User
from app.models.fulfillment import Order, OrderLine, Package, Shipment
from app.models.support import Ticket, TicketMessage
from app.refs import next_ref
from app.security import reply_code
from app.services import automation
from app.services.assignment import least_loaded
from app.services.customers import way_in
from app.services.fulfillment import contact_for
from app.services.notify import Contact, notify
from app.services.privacy import check_customer_text

CATEGORY_PRIORITY = {
    "delivery": "high", "damaged_or_wrong_item": "high", "return": "normal", "order_status": "normal",
    "invoice": "normal", "quote": "normal", "other": "normal",
}
SLA_MINUTES = {"urgent": (60, 480), "high": (240, 1080), "normal": (540, 2700), "low": (1080, 5400)}
RESOLUTION_CODES = ("answered", "redelivered", "replaced", "refunded", "corrected", "no_fault_found", "withdrawn")


QUIET = ("resolved", "following")  # nobody is waiting for an answer


def _deadlines(ticket: Ticket, start: datetime | None = None) -> None:
    first, final = SLA_MINUTES[ticket.priority]
    ticket.first_response_due = add_business_minutes(start or ticket.created_at, first)
    ticket.resolution_due = add_business_minutes(start or ticket.created_at, final)


def order_ticket(db: Session, order: Order) -> Ticket:
    """The ticket that goes with an order. It stays quiet until the customer writes."""
    key = f"order:{order.id}"
    ticket = db.scalar(select(Ticket).where(Ticket.dedupe_key == key))
    if ticket is None:
        ticket = Ticket(ref=next_ref(db, "TKT"), dedupe_key=key, org_id=order.org_id, order_id=order.id,
                        category="order_status", priority="normal", subject=f"Order {order.ref}", status="following",
                        assignee_id=order.owner_id, created_at=now())
        _deadlines(ticket)
        db.add(ticket)
        db.flush()
    return ticket


def stop_following(db: Session, order: Order) -> None:
    """The order is over, so its quiet ticket is too. An open conversation is left alone."""
    for ticket in db.scalars(select(Ticket).where(Ticket.order_id == order.id, Ticket.status == "following")):
        ticket.status, ticket.resolved_at = "resolved", now()
        ticket.resolution_code, ticket.resolution_summary = "answered", f"Order {order.ref} is {order.status}."


def _link_ids(db: Session, org_id, order_id, order_line_id, shipment_id, package_id) -> dict:
    """Check that everything a ticket points at belongs to the same customer and order."""
    if order_id is None:
        if order_line_id or shipment_id or package_id:
            raise Invalid("Choose the order first.", fields={"order_id": "Required."})
        return {}
    order = db.get(Order, order_id)
    if order is None or order.org_id != org_id:
        raise Invalid("Choose one of your orders.", fields={"order_id": "Not found."})
    for model, record_id, field in ((OrderLine, order_line_id, "order_line_id"), (Shipment, shipment_id, "shipment_id"),
                                    (Package, package_id, "package_id")):
        if record_id and ((row := db.get(model, record_id)) is None or row.order_id != order.id):
            raise Invalid("Choose an item from that order.", fields={field: "Not part of this order."})
    return {"order_id": order_id, "order_line_id": order_line_id, "shipment_id": shipment_id, "package_id": package_id}


def open_ticket(
    db: Session, *, org_id, category: str, subject: str, body: str, actor: Principal | str, opened_by: User | None = None,
    author_name: str | None = None, from_customer: bool = True, channel: str = "portal", dedupe: str | None = None,
    priority: str | None = None, order_id: UUID | None = None, order_line_id=None, shipment_id=None, package_id=None,
    tell: bool = True,
) -> Ticket:
    links = _link_ids(db, org_id, order_id, order_line_id, shipment_id, package_id)
    assignee = least_loaded(db, "admin", Ticket.assignee_id, Ticket.status.not_in(QUIET))
    ticket = Ticket(
        ref=next_ref(db, "TKT"), org_id=org_id, category=category, priority=priority or CATEGORY_PRIORITY[category],
        subject=subject, opened_by_id=opened_by.id if opened_by else None, dedupe_key=dedupe, created_at=now(),
        assignee_id=assignee.id if assignee else None, **links,
    )
    _deadlines(ticket)
    db.add(ticket)
    db.flush()
    db.add(TicketMessage(ticket_id=ticket.id, author_id=opened_by.id if opened_by else None, body=body, channel=channel,
                         author_name=author_name or (opened_by.name if opened_by else "Upkip"), from_customer=from_customer))
    audit.record(db, actor, "ticket.opened", ticket, ref=ticket.ref, category=category, priority=ticket.priority)
    jobs.alert(db, "ticket_new", f"{ticket.ref}: {subject}", ticket, owner_role="admin", assignee_id=ticket.assignee_id,
               severity="high" if ticket.priority in ("high", "urgent") else "normal")
    if tell:
        tell_customer(db, ticket, "ticket_opened")
    return ticket


def open_for_delivery_problem(db: Session, order: Order, shipment: Shipment, key: str) -> None:
    if db.scalar(select(Ticket.id).where(Ticket.dedupe_key == key)):
        return
    open_ticket(db, org_id=order.org_id, category="delivery", subject=f"Delivery problem with {shipment.ref}",
                body=f"There is a problem delivering {shipment.ref}. We are contacting the carrier and will reply here.",
                actor="system", from_customer=False, author_name="Upkip", dedupe=key, order_id=order.id,
                shipment_id=shipment.id, tell=False)


def contact_of(db: Session, ticket: Ticket) -> Contact | None:
    if ticket.opened_by:
        return Contact.of(ticket.opened_by)
    return contact_for(db, ticket.order) if ticket.order else None


def tell_customer(db: Session, ticket: Ticket, event: str, dedupe: str = "") -> None:
    contact = contact_of(db, ticket)
    if contact is None:
        return
    values = {} if event == "ticket_resolved" else {"code": reply_code(ticket.ref)}
    notify(db, event, contact, ticket, org_id=ticket.org_id, dedupe=dedupe, ref=ticket.ref, **values,
           **way_in(db, ticket.org_id, contact.email, f"/portal/tickets/{ticket.id}", "ticket", ticket.id))


def customer_reply(db: Session, ticket: Ticket, body: str, *, author_name: str, author_id=None, channel="portal",
                   actor: Principal | str) -> TicketMessage:
    message = TicketMessage(ticket_id=ticket.id, author_id=author_id, author_name=author_name, from_customer=True,
                            channel=channel, body=body)
    db.add(message)
    if ticket.status == "resolved":
        ticket.status, ticket.resolved_at, ticket.resolution_code, ticket.resolution_summary = "open", None, None, None
        ticket.resolution_due = add_business_minutes(now(), SLA_MINUTES[ticket.priority][1])
        audit.record(db, actor, "ticket.reopened", ticket)
    elif ticket.status == "following":
        ticket.status, ticket.first_responded_at = "open", None
        _deadlines(ticket, now())
    elif ticket.status == "waiting_customer":
        ticket.status = "open"
        ticket.resolution_due += now() - ticket.waiting_since  # the clock stops while we wait for the customer
    ticket.waiting_since = None
    audit.record(db, actor, "ticket.customer_replied", ticket, channel=channel)
    jobs.alert(db, "ticket_reply", f"New reply on {ticket.ref}", ticket, owner_role="admin",
               assignee_id=ticket.assignee_id, dedupe=str(message.id))
    return message


def staff_reply(db: Session, me: Principal, ticket: Ticket, body: str, *, internal: bool, wait: bool) -> None:
    if not internal:
        if ticket.status == "resolved":
            raise Conflict("This ticket is resolved.")
        check_customer_text(db, body)
    message = TicketMessage(ticket_id=ticket.id, author_id=me.user.id, author_name=me.user.name, from_customer=False,
                            internal=internal, body=body)
    db.add(message)
    audit.record(db, me, "ticket.note_added" if internal else "ticket.replied", ticket)
    db.flush()
    if internal:
        return
    ticket.first_responded_at = ticket.first_responded_at or now()
    if wait and ticket.status == "open":
        ticket.status, ticket.waiting_since = "waiting_customer", now()
    tell_customer(db, ticket, "ticket_reply", dedupe=str(message.id))


def change(db: Session, me: Principal, ticket: Ticket, *, priority: str | None, assignee_id: UUID | None) -> None:
    if priority and priority != ticket.priority:
        ticket.priority = priority
        _deadlines(ticket)
    if assignee_id:
        ticket.assignee_id = assignee_id
    audit.record(db, me, "ticket.changed", ticket, priority=priority, assignee=assignee_id)


def resolve(db: Session, me: Principal, ticket: Ticket, code: str, summary: str) -> None:
    if ticket.status == "resolved":
        raise Conflict("This ticket is already resolved.")
    check_customer_text(db, summary)
    ticket.status, ticket.resolution_code, ticket.resolution_summary = "resolved", code, summary
    ticket.resolved_at, ticket.waiting_since = now(), None
    ticket.first_responded_at = ticket.first_responded_at or now()
    audit.record(db, me, "ticket.resolved", ticket, code=code)
    tell_customer(db, ticket, "ticket_resolved", dedupe=ticket.resolved_at.isoformat())
    if ticket.order_id:
        automation.queue(db, "close_order", ticket.order_id)

def about(db: Session, ticket: Ticket) -> str | None:
    """Name the exact line, shipment or package a ticket concerns. Safe for customers."""
    if ticket.order_line_id:
        return db.get(OrderLine, ticket.order_line_id).description
    if ticket.shipment_id:
        return db.get(Shipment, ticket.shipment_id).ref
    if ticket.package_id:
        return db.get(Package, ticket.package_id).ref
    return None


def sla(ticket: Ticket) -> dict:
    """The deadline that matters now, for staff queues."""
    if ticket.status == "resolved":
        return {"state": "met" if ticket.resolved_at <= ticket.resolution_due else "missed", "due_at": None}
    if ticket.status == "following":
        return {"state": "none", "due_at": None, "next_action": "Nobody is waiting"}
    if ticket.first_responded_at is None:
        due, action = ticket.first_response_due, "Send a first reply"
    elif ticket.status == "waiting_customer":
        return {"state": "paused", "due_at": None, "next_action": "Waiting for the customer"}
    else:
        due, action = ticket.resolution_due, "Resolve"
    left = due - now()
    state = "breached" if left < timedelta(0) else "at_risk" if left < timedelta(hours=1) else "on_track"
    return {"state": state, "due_at": due, "next_action": action}
