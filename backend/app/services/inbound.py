"""Signed webhooks: store the raw event, then process it in a retryable job."""

import re
import uuid
from datetime import datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import audit, jobs
from app.clock import now
from app.models.core import Membership, OutboundMessage, User
from app.models.fulfillment import Order, Shipment
from app.models.support import InboundMessage, IntegrationEvent, Invoice, Ticket
from app.providers import PermanentError, TransientError
from app.security import reply_code
from app.services import billing, fulfillment, tickets
from app.services.contacts import normalize_address, set_consent
from app.services.notify import apply_receipt

OWNER = {kind: "admin" for kind in ("message", "receipt", "tracking", "payment")}
STOP = {"stop", "stopall", "unsubscribe", "opt out", "optout"}
START = {"start", "unstop", "opt in"}


def ingest(db: Session, kind: str, external_id: str, payload: dict) -> bool:
    """Store once per external id. Returns False for a duplicate delivery."""
    event_id, t = uuid.uuid4(), now()
    # Ask for the row back: the driver's row count is not reliable here.
    created = db.scalar(
        insert(IntegrationEvent)
        .values(id=event_id, kind=kind, external_id=external_id, payload=payload, status="received", created_at=t, updated_at=t)
        .on_conflict_do_nothing(index_elements=["kind", "external_id"]).returning(IntegrationEvent.id)
    ) is not None
    if created:
        jobs.enqueue(db, "process_event", {"event_id": str(event_id)}, owner_role=OWNER[kind], dedupe_key=f"event:{event_id}")
    return created


@jobs.handler("process_event")
def process_event(db: Session, payload: dict) -> None:
    event = db.get(IntegrationEvent, uuid.UUID(payload["event_id"]), with_for_update=True)
    if event.status == "processed":
        return
    try:
        _PROCESS[event.kind](db, event)
    except (KeyError, ValueError, TypeError, InvalidOperation) as exc:
        raise PermanentError(f"malformed {event.kind} event: {exc!r}") from exc
    event.status, event.error = "processed", None


@jobs.on_dead("process_event")
def event_dead(db: Session, payload: dict) -> None:
    event = db.get(IntegrationEvent, uuid.UUID(payload["event_id"]))
    event.status, event.error = "failed", "Processing failed; see the failure queue"


def _tracking(db: Session, event: IntegrationEvent) -> None:
    p = event.payload
    shipment = db.scalar(select(Shipment).where(Shipment.tracking_number == p["tracking_number"]))
    if shipment is None:
        raise TransientError("no shipment has this tracking number yet")
    if p["status"] not in fulfillment.STATUS_TEXT:
        raise ValueError(f"unknown status {p['status']}")
    order = fulfillment.lock_order(db, shipment.order_id)
    db.refresh(shipment)
    fulfillment.add_tracking(db, "carrier", order, shipment, p["status"], datetime.fromisoformat(p["occurred_at"]),
                             p.get("location", ""), p.get("description", ""), event.external_id)


def _receipt(db: Session, event: IntegrationEvent) -> None:
    p = event.payload
    if p["status"] not in ("delivered", "read", "failed"):
        raise ValueError("unknown receipt status")
    if not apply_receipt(db, p["message_id"], p["status"], p.get("error", "")):
        raise TransientError("no message has this provider id yet")


def _payment(db: Session, event: IntegrationEvent) -> None:
    p = event.payload
    billing.apply_provider_payment(db, event.external_id, p["link_id"], Decimal(p["amount"]), p["currency"])


def match_ticket(db: Session, sender: str, body: str) -> tuple[Ticket | None, str]:
    """Find a ticket safely. A phone number, email or name alone is never enough."""
    found = re.search(r"\b(TKT-\d{4}-\d{6})(?:-([0-9a-f]{16}))?\b", body, re.IGNORECASE)
    if not found:
        return None, "No ticket number or reply code"
    ref = found.group(1).upper()
    ticket = db.scalar(select(Ticket).where(Ticket.ref == ref).with_for_update())
    if ticket is None:
        return None, f"Unknown ticket {ref}"
    if found.group(2) and found.group(0).lower() == reply_code(ref).lower():
        return ticket, ""
    known = db.scalar(
        select(User.id).join(Membership)
        .where(Membership.org_id == ticket.org_id, Membership.is_active, User.is_active,
               (User.email == sender) | (User.phone == sender))
    )
    return (ticket, "") if known else (None, f"Mentions {ref}, but the sender is not a known contact")


def replied_ticket(db: Session, sender: str, message_id: str | None) -> Ticket | None:
    """The ticket behind a message of ours that this same number answered, as confirmed by the channel."""
    sent = message_id and db.scalar(select(OutboundMessage).where(
        OutboundMessage.provider_message_id == message_id, OutboundMessage.address == sender))
    if not sent:
        return None
    if sent.entity_type == "tickets":
        return db.get(Ticket, uuid.UUID(sent.entity_id), with_for_update=True)
    order = None
    if sent.entity_type == "orders":
        order = db.get(Order, uuid.UUID(sent.entity_id))
    elif sent.entity_type == "invoices":
        order = db.get(Invoice, uuid.UUID(sent.entity_id)).order
    return tickets.order_ticket(db, order) if order else None


def _message(db: Session, event: IntegrationEvent) -> None:
    p = event.payload
    channel = p["channel"]
    if channel not in ("email", "sms", "whatsapp"):
        raise ValueError("unknown channel")
    sender, body = normalize_address(channel, p["from"]), str(p["body"])[:5000].strip()
    row = InboundMessage(event_id=event.id, channel=channel, from_address=sender, body=body, status="unassigned")
    db.add(row)
    word = " ".join(re.sub(r"[^a-z ]", " ", body.lower()).split())
    if word in STOP | START:
        status = "opted_out" if word in STOP else "opted_in"
        set_consent(db, channel, sender, status, "stop_reply" if word in STOP else "start_reply")
        row.status, row.reason = "consent", status
        audit.record(db, sender, "consent.changed", row, channel=channel, status=status)
        return
    ticket, reason = match_ticket(db, sender, body)
    ticket = ticket or replied_ticket(db, sender, p.get("reply_to"))
    if ticket is None:
        row.reason = reason
        db.flush()
        jobs.alert(db, "inbox_unassigned", f"Unassigned {channel} message", row, owner_role="admin")
        return
    attach(db, row, ticket, actor=sender)


def attach(db: Session, row: InboundMessage, ticket: Ticket, *, actor) -> None:
    row.status, row.ticket_id, row.reason = "attached", ticket.id, ""
    tickets.customer_reply(db, ticket, row.body, author_name=row.from_address, channel=row.channel, actor=actor)


def ingest_whatsapp(db: Session, body: dict) -> int:
    """Turn one signed Meta webhook into our own events. Returns how many were new."""
    count = 0
    for change in (c for entry in body.get("entry", []) for c in entry.get("changes", [])):
        value = change.get("value", {})
        for m in value.get("messages", []):
            if m.get("type") == "reaction":
                continue
            text = m["text"]["body"] if m.get("type") == "text" else f"[{m.get('type', 'unknown')}: open WhatsApp to see it]"
            count += ingest(db, "message", m["id"][:200], {
                "channel": "whatsapp", "from": f"+{m['from'].lstrip('+')}", "body": text,
                "reply_to": m.get("context", {}).get("id")})
        for s in value.get("statuses", []):
            if s["status"] not in ("delivered", "read", "failed"):
                continue
            errors = "; ".join(f"{e.get('code')} {e.get('title', '')}" for e in s.get("errors", []))
            count += ingest(db, "receipt", f"{s['id']}:{s['status']}"[:200],
                            {"message_id": s["id"], "status": s["status"], "error": errors})
    return count


_PROCESS = {"tracking": _tracking, "receipt": _receipt, "payment": _payment, "message": _message}
