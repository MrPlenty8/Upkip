import re

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.clock import now
from app.models.core import ConsentEvent, ContactConsent
from app.services.channels import ChannelConsent

CHANNELS = ("email", "sms", "whatsapp")


def normalize_phone(value: str) -> str:
    """Return E.164, or raise ValueError. The country code is never guessed."""
    cleaned = re.sub(r"[\s().-]", "", value)
    if not re.fullmatch(r"\+[1-9]\d{7,14}", cleaned):
        raise ValueError("Use the international format, for example +27 82 123 4567.")
    return cleaned


def normalize_address(channel: str, address: str) -> str:
    return address.strip().lower() if channel == "email" else normalize_phone(address)


def consent_status(db: Session, channel: str, address: str) -> str | None:
    return db.scalar(
        select(ContactConsent.status).where(
            ContactConsent.channel == channel, ContactConsent.address == normalize_address(channel, address)
        )
    )


def set_consent(db: Session, channel: str, address: str, status: str, source: str) -> str:
    """Record an opt-in or opt-out and its history.

    A form or a staff member cannot undo an opt-out: only the person can, by signing in
    or by sending START from that address.
    """
    address = normalize_address(channel, address)
    current = consent_status(db, channel, address)
    if current == "opted_out" and status == "opted_in" and source in ("rfq_form", "staff"):
        return current
    if current != status:
        t = now()
        values = {"status": status, "source": source, "changed_at": t, "updated_at": t}
        db.execute(
            insert(ContactConsent)
            .values(channel=channel, address=address, created_at=t, **values)
            .on_conflict_do_update(index_elements=["channel", "address"], set_=values)
        )
        db.add(ConsentEvent(channel=channel, address=address, status=status, source=source))
    return status


def consent_for(db: Session, email: str | None, phone: str | None) -> ChannelConsent:
    def ok(channel: str, address: str | None) -> bool:
        return bool(address) and consent_status(db, channel, address) == "opted_in"

    return ChannelConsent(whatsapp=ok("whatsapp", phone), sms=ok("sms", phone), email=ok("email", email))
