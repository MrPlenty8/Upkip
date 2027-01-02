import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Form
from pydantic import AwareDatetime, Field
from sqlalchemy import String, cast, func, select

from app import audit, projections
from app.clock import now
from app.context import Principal, customer, get_or_404, owned, staff
from app.db import Db
from app.errors import Conflict, Forbidden, Invalid
from app.models.core import PortalNotice, User
from app.models.fulfillment import ExceptionCase, Order
from app.models.support import InboundMessage, ReturnRequest, Ticket
from app.routers.admin import customer_org
from app.routers.rfqs import Files, parse
from app.schemas import Input, NameStr, OptText, Text
from app.services import documents, exceptions, fulfillment, inbound, returns, tickets
from app.services.assignment import is_staff_user
from app.services.privacy import check_customer_text
from app.services.rfqs import org_of

router = APIRouter(tags=["support"])
Category = Literal["order_status", "delivery", "damaged_or_wrong_item", "return", "invoice", "quote", "other"]
Priority = Literal["low", "normal", "high", "urgent"]


class TicketIn(Input):
    category: Category
    subject: NameStr
    body: Text
    order_id: uuid.UUID | None = None
    order_line_id: uuid.UUID | None = None
    shipment_id: uuid.UUID | None = None
    package_id: uuid.UUID | None = None


class BodyIn(Input):
    body: Text


# Customer portal

@router.get("/portal/tickets")
def my_tickets(db: Db, me: Principal = customer("portal.view")):
    rows = db.scalars(select(Ticket).where(Ticket.org_id == me.org.id).order_by(Ticket.updated_at.desc()))
    return [projections.ticket_row(t) for t in rows]


@router.post("/portal/tickets", status_code=201)
def create_my_ticket(
    db: Db, payload: Annotated[str, Form(max_length=20_000)], files: Files = [],  # noqa: B006
    me: Principal = customer("portal.ticket"),
):
    data = parse(TicketIn, payload)
    uploads = documents.read_uploads(files)
    t = tickets.open_ticket(db, org_id=me.org.id, actor=me, opened_by=me.user, **data.model_dump())
    documents.store(db, uploads, t, "ticket_attachment", org_id=me.org.id, customer_visible=True, uploaded_by_id=me.user.id)
    return projections.ticket_detail(db, t)


@router.get("/portal/tickets/{ticket_id}")
def my_ticket(ticket_id: uuid.UUID, db: Db, me: Principal = customer("portal.view")):
    return projections.ticket_detail(db, owned(db, Ticket, ticket_id, me, "Ticket"))


@router.post("/portal/tickets/{ticket_id}/messages", status_code=201)
def reply_my_ticket(ticket_id: uuid.UUID, data: BodyIn, db: Db, me: Principal = customer("portal.ticket")):
    t = owned(db, Ticket, ticket_id, me, "Ticket", lock=True)
    tickets.customer_reply(db, t, data.body, author_name=me.user.name, author_id=me.user.id, actor=me)
    db.flush()
    db.expire(t)
    return projections.ticket_detail(db, t)


@router.get("/portal/notices")
def my_notices(db: Db, me: Principal = customer("portal.view")):
    rows = db.scalars(select(PortalNotice).where(PortalNotice.org_id == me.org.id).order_by(PortalNotice.created_at.desc()).limit(20))
    return [{"id": n.id, "title": n.title, "created_at": n.created_at} for n in rows]


# Staff tickets

def staff_row(t: Ticket) -> dict:
    return {
        "id": t.id, "ref": t.ref, "subject": t.subject, "category": t.category, "priority": t.priority, "status": t.status,
        "customer": t.org.name, "org_id": t.org_id, "assignee": t.assignee.name if t.assignee else None,
        "assignee_id": t.assignee_id, "created_at": t.created_at, "sla": tickets.sla(t),
        "order": {"id": t.order.id, "ref": t.order.ref} if t.order else None,
    }


def staff_detail(db, t: Ticket) -> dict:
    db.flush()
    db.expire(t)
    return staff_row(t) | {
        "about": tickets.about(db, t), "resolution_code": t.resolution_code, "resolution_summary": t.resolution_summary,
        "resolution_codes": tickets.RESOLUTION_CODES, "opened_by": t.opened_by.name if t.opened_by else "System",
        "messages": [{"id": m.id, "body": m.body, "author": m.author_name, "from_customer": m.from_customer,
                      "internal": m.internal, "channel": m.channel, "created_at": m.created_at} for m in t.messages],
        "documents": documents.documents_for(db, t),
    }


@router.get("/ops/tickets")
def list_tickets(db: Db, me: Principal = staff("ticket.view"), status: str = "active", mine: bool = False):
    query = select(Ticket)
    query = query.where(Ticket.status.not_in(tickets.QUIET)) if status == "active" else query.where(Ticket.status == status)
    if mine:
        query = query.where(Ticket.assignee_id == me.user.id)
    rows = [staff_row(t) for t in db.scalars(query.order_by(Ticket.created_at.desc()).limit(300))]
    return sorted(rows, key=lambda r: (r["sla"]["due_at"] is None, r["sla"]["due_at"] or now()))


@router.post("/ops/tickets", status_code=201)
def create_ticket(data: TicketIn, org_id: uuid.UUID, db: Db, me: Principal = staff("ticket.work")):
    check_customer_text(db, data.subject, data.body)
    t = tickets.open_ticket(db, org_id=customer_org(db, org_id).id, actor=me, author_name=me.user.name,
                            from_customer=False, **data.model_dump())
    return staff_detail(db, t)


@router.get("/ops/tickets/{ticket_id}")
def get_ticket(ticket_id: uuid.UUID, db: Db, _: Principal = staff("ticket.view")):
    return staff_detail(db, get_or_404(db, Ticket, ticket_id, "Ticket"))


class StaffReplyIn(BodyIn):
    internal: bool = False
    wait_for_customer: bool = False


@router.post("/ops/tickets/{ticket_id}/messages", status_code=201)
def reply(ticket_id: uuid.UUID, data: StaffReplyIn, db: Db, me: Principal = staff("ticket.view")):
    if not data.internal and not me.can("ticket.work"):
        raise Forbidden("Your role can add internal notes only.")
    t = get_or_404(db, Ticket, ticket_id, "Ticket", lock=True)
    tickets.staff_reply(db, me, t, data.body, internal=data.internal, wait=data.wait_for_customer)
    return staff_detail(db, t)


class TicketChange(Input):
    priority: Priority | None = None
    assignee_id: uuid.UUID | None = None


@router.patch("/ops/tickets/{ticket_id}")
def change_ticket(ticket_id: uuid.UUID, data: TicketChange, db: Db, me: Principal = staff("ticket.manage")):
    if data.assignee_id and not is_staff_user(db, data.assignee_id):
        raise Invalid("Choose an active staff member.")
    t = get_or_404(db, Ticket, ticket_id, "Ticket", lock=True)
    tickets.change(db, me, t, priority=data.priority, assignee_id=data.assignee_id)
    return staff_detail(db, t)


class ResolveIn(Input):
    code: Literal[tickets.RESOLUTION_CODES]
    summary: Text


@router.post("/ops/tickets/{ticket_id}/resolve")
def resolve_ticket(ticket_id: uuid.UUID, data: ResolveIn, db: Db, me: Principal = staff("ticket.work")):
    t = get_or_404(db, Ticket, ticket_id, "Ticket", lock=True)
    tickets.resolve(db, me, t, data.code, data.summary)
    return staff_detail(db, t)


# Unassigned inbox

@router.get("/ops/inbox")
def inbox(db: Db, _: Principal = staff("message.view"), status: str = "unassigned"):
    rows = db.scalars(select(InboundMessage).where(InboundMessage.status == status).order_by(InboundMessage.created_at).limit(200))
    result = []
    for m in rows:
        user = db.scalar(select(User).where((User.email == m.from_address) | (User.phone == m.from_address)))
        hint = user.memberships[0].org if user and user.memberships else org_of(
            db, *((m.from_address, None) if m.channel == "email" else (None, m.from_address)))
        latest = db.scalar(select(Ticket).join(Order, Ticket.dedupe_key == func.concat("order:", cast(Order.id, String)))
                           .where(Order.org_id == hint.id).order_by(Order.created_at.desc()).limit(1)) if hint else None
        result.append({"id": m.id, "channel": m.channel, "from": m.from_address, "body": m.body, "reason": m.reason,
                       "created_at": m.created_at,
                       "possible_ticket": {"ref": latest.ref, "subject": latest.subject} if latest else None,
                       "possible_customer": {"id": hint.id, "name": hint.name} if hint and hint.kind == "customer" else None})
    return result


class AttachIn(Input):
    ticket_ref: str | None = Field(None, max_length=40)
    org_id: uuid.UUID | None = None
    subject: str = Field("", max_length=200)


def _waiting(db, message_id) -> InboundMessage:
    m = get_or_404(db, InboundMessage, message_id, "Message", lock=True)
    if m.status != "unassigned":
        raise Conflict("Someone already handled this message.")
    return m


@router.post("/ops/inbox/{message_id}/attach")
def attach(message_id: uuid.UUID, data: AttachIn, db: Db, me: Principal = staff("message.manage")):
    """Add the message to an existing ticket, or open a ticket for the chosen customer."""
    m = _waiting(db, message_id)
    if data.ticket_ref:
        t = db.scalar(select(Ticket).where(Ticket.ref == data.ticket_ref.upper()).with_for_update())
        if t is None:
            raise Invalid("No ticket has that number.", fields={"ticket_ref": "Not found."})
        inbound.attach(db, m, t, actor=me)
    elif data.org_id:
        org = customer_org(db, data.org_id)
        t = tickets.open_ticket(db, org_id=org.id, category="other", subject=data.subject or f"Message by {m.channel}",
                                body=m.body, actor=me, author_name=m.from_address, channel=m.channel)
        m.status, m.ticket_id, m.reason = "attached", t.id, ""
    else:
        raise Invalid("Choose a ticket or a customer.")
    audit.record(db, me, "inbox.attached", m, ticket=t.ref)
    return {"ticket_id": t.id, "ref": t.ref}


@router.post("/ops/inbox/{message_id}/dismiss", status_code=204)
def dismiss(message_id: uuid.UUID, data: BodyIn, db: Db, me: Principal = staff("message.manage")):
    m = _waiting(db, message_id)
    m.status, m.reason = "dismissed", data.body[:200]
    audit.record(db, me, "inbox.dismissed", m, reason=data.body)


# Exceptions

Kind = Literal[tuple(exceptions.PLAYBOOK)]
Severity = Literal["low", "normal", "high", "critical"]


class ExceptionIn(Input):
    kind: Kind
    description: Text
    order_id: uuid.UUID | None = None
    severity: Severity | None = None
    owner_id: uuid.UUID | None = None
    next_action: OptText = ""
    communication_plan: OptText = ""
    due_at: AwareDatetime | None = None


class ExceptionChange(Input):
    severity: Severity | None = None
    owner_id: uuid.UUID | None = None
    next_action: Text | None = None
    communication_plan: Text | None = None
    due_at: AwareDatetime | None = None


def exception_out(c: ExceptionCase) -> dict:
    return {
        "id": c.id, "ref": c.ref, "kind": c.kind, "severity": c.severity, "status": c.status, "description": c.description,
        "owner_role": c.owner_role, "owner": c.owner.name if c.owner else None, "owner_id": c.owner_id,
        "next_action": c.next_action, "communication_plan": c.communication_plan, "due_at": c.due_at,
        "overdue": c.status == "open" and c.due_at < now(), "resolution": c.resolution, "created_at": c.created_at,
        "order": {"id": c.order.id, "ref": c.order.ref} if c.order else None,
    }


@router.get("/ops/exceptions")
def list_exceptions(db: Db, _: Principal = staff("exception.view"), status: str = "open"):
    rows = db.scalars(select(ExceptionCase).where(ExceptionCase.status == status).order_by(ExceptionCase.due_at).limit(200))
    return [exception_out(c) for c in rows]


def _check_owner(db, owner_id) -> None:
    if owner_id and not is_staff_user(db, owner_id):
        raise Invalid("Choose an active staff member.", fields={"owner_id": "Not staff."})


@router.post("/ops/exceptions", status_code=201)
def create_exception(data: ExceptionIn, db: Db, me: Principal = staff("exception.manage")):
    _check_owner(db, data.owner_id)
    order = get_or_404(db, Order, data.order_id, "Order") if data.order_id else None
    values = data.model_dump(exclude={"kind", "description", "order_id"})
    c = exceptions.open_exception(db, data.kind, data.description, order=order, actor=me, **values)
    db.flush()
    return exception_out(c)


@router.patch("/ops/exceptions/{case_id}")
def change_exception(case_id: uuid.UUID, data: ExceptionChange, db: Db, me: Principal = staff("exception.manage")):
    c = get_or_404(db, ExceptionCase, case_id, "Exception", lock=True)
    _check_owner(db, data.owner_id)
    changes = data.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(c, k, v)
    audit.record(db, me, "exception.changed", c, **changes)
    db.refresh(c)
    return exception_out(c)


class ResolutionIn(Input):
    resolution: Text


@router.post("/ops/exceptions/{case_id}/resolve")
def resolve_exception(case_id: uuid.UUID, data: ResolutionIn, db: Db, me: Principal = staff("exception.manage")):
    c = get_or_404(db, ExceptionCase, case_id, "Exception", lock=True)
    exceptions.resolve(db, me, c, data.resolution)
    return exception_out(c)


@router.post("/ops/exceptions/{case_id}/notify-customer")
def notify_customer(case_id: uuid.UUID, data: BodyIn, db: Db, me: Principal = staff("exception.manage")):
    c = get_or_404(db, ExceptionCase, case_id, "Exception", lock=True)
    if c.order is None:
        raise Conflict("This exception is not linked to an order.")
    check_customer_text(db, data.body)
    fulfillment.tell_customer(db, c.order, "delivery_delay", dedupe=f"{c.id}:{now().date()}", detail=data.body)
    fulfillment.add_event(db, c.order, f"Customer told about {c.ref}", me, data.body)
    audit.record(db, me, "exception.customer_notified", c, message=data.body)
    return exception_out(c)


# Returns

def return_out(r: ReturnRequest) -> dict:
    return {
        "id": r.id, "ref": r.ref, "status": r.status, "customer": r.org.name, "reason": r.reason,
        "customer_note": r.customer_note, "inspection_note": r.inspection_note, "resolution": r.resolution,
        "created_at": r.created_at, "order": {"id": r.order.id, "ref": r.order.ref},
        "next_action": {"requested": "Approve or reject", "approved": "Wait for the goods, then mark received",
                        "received": "Inspect the goods", "inspected": "Decide the outcome"}.get(r.status, "None"),
        "lines": [{"id": li.id, "description": li.order_line.description, "quantity": li.quantity,
                   "unit": li.order_line.unit, "disposition": li.disposition} for li in r.lines],
    }


@router.get("/ops/returns")
def list_returns(db: Db, _: Principal = staff("return.view")):
    return [return_out(r) for r in db.scalars(select(ReturnRequest).order_by(ReturnRequest.created_at.desc()).limit(200))]


def _return(db, return_id) -> ReturnRequest:
    # Lock the order first: the same order as every other fulfillment change.
    fulfillment.lock_order(db, get_or_404(db, ReturnRequest, return_id, "Return").order_id)
    return get_or_404(db, ReturnRequest, return_id, "Return", lock=True)


class ReturnDecision(Input):
    approve: bool
    note: Text


@router.post("/ops/returns/{return_id}/decide")
def decide_return(return_id: uuid.UUID, data: ReturnDecision, db: Db, me: Principal = staff("return.manage")):
    r = _return(db, return_id)
    returns.decide(db, me, r, data.approve, data.note)
    return return_out(r)


@router.post("/ops/returns/{return_id}/receive")
def receive_return(return_id: uuid.UUID, db: Db, me: Principal = staff("return.inspect")):
    r = _return(db, return_id)
    returns.receive(db, me, r)
    return return_out(r)


class InspectLine(Input):
    line_id: uuid.UUID
    disposition: Literal["restock", "scrap"]


class InspectIn(Input):
    lines: list[InspectLine]
    note: Text


@router.post("/ops/returns/{return_id}/inspect")
def inspect_return(return_id: uuid.UUID, data: InspectIn, db: Db, me: Principal = staff("return.inspect")):
    r = _return(db, return_id)
    returns.inspect(db, me, r, {li.line_id: li.disposition for li in data.lines}, data.note)
    return return_out(r)


class OutcomeIn(Input):
    resolution: Literal["refund", "credit", "replacement", "none"]
    note: Text


@router.post("/ops/returns/{return_id}/resolve")
def resolve_return(return_id: uuid.UUID, data: OutcomeIn, db: Db, me: Principal = staff("return.manage")):
    r = _return(db, return_id)
    returns.resolve(db, me, r, data.resolution, data.note)
    return return_out(r)
