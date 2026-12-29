"""Customer notifications: portal notice plus the first consented channel, with fallbacks."""

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import audit, jobs
from app.clock import now
from app.config import get_settings
from app.models.core import AccessLink, OutboundMessage, PortalNotice, User
from app.providers.messages import Outgoing, provider_for
from app.security import link_url
from app.services.channels import select_channels
from app.services.contacts import consent_for, consent_status
from app.services.templates import ESSENTIAL, TEMPLATES, render, variables


@dataclass(frozen=True)
class Contact:
    name: str
    email: str
    phone: str | None = None
    preferred: str = "email"

    @classmethod
    def of(cls, user: User) -> "Contact":
        return cls(user.name, user.email, user.phone, user.preferred_channel)


def _insert_message(db: Session, **values) -> None:
    t = now()
    message_id = uuid.uuid4()
    inserted = db.execute(
        insert(OutboundMessage)
        .values(id=message_id, created_at=t, updated_at=t, **values)
        .on_conflict_do_nothing(index_elements=["idempotency_key"])
    ).rowcount
    if inserted and values["status"] == "queued":
        jobs.enqueue(db, "send_message", {"message_id": str(message_id)}, owner_role="ops_manager",
                     dedupe_key=f"send:{message_id}")


def notify(
    db: Session, event: str, contact: Contact, entity, *, org_id=None, dedupe: str = "",
    link: AccessLink | None = None, path: str | None = None, **values: str,
) -> None:
    """Queue one notification. Calling twice with the same entity and dedupe is harmless."""
    values = {"name": contact.name} | {k: str(v) for k, v in values.items()}
    if path:
        values["link"] = get_settings().public_base_url + path
    provided = set(values) | ({"link"} if link else set())
    if wrong := (variables(event) - provided) | (provided - variables(event) - {"name"}):
        raise ValueError(f"{event}: missing or undeclared variables {sorted(wrong)}")
    db.flush()
    key = f"{event}:{entity.id}:{dedupe}"

    if org_id and event not in ESSENTIAL:
        title = TEMPLATES[event][0].format(**values)
        t = now()
        db.execute(
            insert(PortalNotice)
            .values(id=uuid.uuid4(), org_id=org_id, dedupe_key=key, title=title[:300],
                    entity_type=entity.__tablename__, entity_id=str(entity.id), created_at=t, updated_at=t)
            .on_conflict_do_nothing(index_elements=["dedupe_key"])
        )

    if event in ESSENTIAL:
        channels = ["email"]
    else:
        channels = select_channels(consent_for(db, contact.email, contact.phone), contact.preferred)
    targets = [{"channel": c, "address": contact.email if c == "email" else contact.phone} for c in channels]
    first = targets[0] if targets else {"channel": "none", "address": contact.email}
    _insert_message(
        db, idempotency_key=f"{key}:{contact.email}", correlation_id=uuid.uuid4(), event=event,
        channel=first["channel"], address=first["address"], fallbacks=targets[1:], vars=values,
        link_id=link.id if link else None, org_id=org_id, entity_type=entity.__tablename__,
        entity_id=str(entity.id), status="queued" if targets else "suppressed",
    )


def _use_fallback(db: Session, message: OutboundMessage) -> None:
    if not message.fallbacks:
        return
    target, *rest = message.fallbacks
    _insert_message(
        db, idempotency_key=f"{message.correlation_id}:{target['channel']}",
        correlation_id=message.correlation_id, event=message.event, channel=target["channel"],
        address=target["address"], fallbacks=rest, vars=message.vars, link_id=message.link_id,
        org_id=message.org_id, entity_type=message.entity_type, entity_id=message.entity_id, status="queued",
    )


@jobs.handler("send_message")
def send_message(db: Session, payload: dict) -> None:
    message = db.get(OutboundMessage, uuid.UUID(payload["message_id"]), with_for_update=True)
    if message is None or message.status not in ("queued", "failed"):
        return
    if message.event not in ESSENTIAL and consent_status(db, message.channel, message.address) != "opted_in":
        message.status = "opted_out"
        _use_fallback(db, message)
        return
    values = dict(message.vars)
    if message.link_id:
        values["link"] = link_url(db.get(AccessLink, message.link_id))
    subject, body = render(message.event, values, message.channel)
    provider = provider_for(message.channel)
    message.provider = provider.name
    message.provider_message_id = provider.send(
        Outgoing(str(message.id), message.channel, message.address, subject, body)
    )
    message.status, message.last_error = "accepted", None


@jobs.on_dead("send_message")
def message_dead(db: Session, payload: dict) -> None:
    fail_message(db, db.get(OutboundMessage, uuid.UUID(payload["message_id"])), "all attempts failed")


def fail_message(db: Session, message: OutboundMessage, error: str) -> None:
    message.status, message.last_error = "failed", error
    audit.record(db, "system", "message.failed", message, channel=message.channel, event=message.event)
    _use_fallback(db, message)


# A late or repeated receipt must not move a message backwards.
_RANK = {"queued": 0, "accepted": 1, "failed": 2, "delivered": 3, "read": 4}


def apply_receipt(db: Session, provider_message_id: str, status: str, error: str = "") -> bool:
    message = db.scalar(
        select(OutboundMessage)
        .where(OutboundMessage.provider_message_id == provider_message_id)
        .with_for_update()
    )
    if message is None:
        return False
    if _RANK[status] > _RANK.get(message.status, 9):
        if status == "failed":
            fail_message(db, message, error or "provider reported failure")
        else:
            message.status = status
    return True
