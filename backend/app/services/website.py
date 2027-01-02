"""Enquiries from the public website, sent here directly or passed on by Outreach. Both sign them the same way."""

import hashlib
import hmac
import json
import time
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from app import audit
from app.config import get_settings
from app.errors import Conflict, Invalid
from app.models.core import Membership, Organization, User
from app.models.rfq import Rfq
from app.services import rfqs
from app.services.contacts import normalize_phone, set_consent
from app.services.outreach import signature

MAX_AGE = 300  # seconds


class _In(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore", coerce_numbers_to_str=True)


class _Contact(_In):
    name: str = Field(min_length=1, max_length=200)
    company: str = Field("", max_length=200)
    email: str = Field("", max_length=254)
    phone: str = Field("", max_length=60)


class _Consent(_In):
    email: bool = False
    sms: bool = False
    whatsapp: bool = False


class _Destination(_In):
    city: str = Field("", max_length=120)
    country: str = Field("", max_length=80)
    address: str = Field("", max_length=2000)


class _Item(_In):
    description: str = Field(min_length=1, max_length=500)
    quantity: str = Field("", max_length=60)
    unit: str = Field("", max_length=40)
    specifications: str = Field("", max_length=5000)


class WebsiteRequest(_In):
    id: str = Field(pattern=r"^[A-Za-z0-9._:-]{8,80}$")
    ref: str = Field(pattern=r"^[A-Z0-9-]{4,40}$")
    contact: _Contact
    consent: _Consent = _Consent()
    destination: _Destination = _Destination()
    currency: str = ""
    details: str = Field("", max_length=5000)
    items: list[_Item] = Field(min_length=1, max_length=100)
    file_count: int = Field(0, ge=0, le=1000)
    admin_url: str = Field("", max_length=500)


def signed(raw: bytes, stamp: str, given: str) -> bool:
    fresh = stamp.isascii() and stamp.isdecimal() and len(stamp) < 12 and abs(time.time() - int(stamp)) <= MAX_AGE
    expected = signature(get_settings().intake_secret, stamp, raw)
    return fresh and hmac.compare_digest(expected.encode(), given.encode())


def _item(item: _Item) -> dict:
    notes = [item.specifications] if item.specifications else []
    try:
        quantity = Decimal(item.quantity.replace(" ", "").replace(",", "."))
        if not quantity.is_finite() or not 0 < quantity < 100_000_000:
            raise InvalidOperation
        quantity = quantity.quantize(Decimal("0.001"))
        if not quantity:
            raise InvalidOperation
    except InvalidOperation:
        quantity = Decimal(1)
        notes.append(f"Quantity as typed: {item.quantity or 'not given'}")
    return {"description": item.description, "quantity": quantity, "unit": item.unit or "each",
            "specifications": "\n".join(notes)}


def _known(db: Session, email: str, phone: str | None) -> bool:
    """Whether these details already belong to a customer. Staff then confirm who it is."""
    if email and db.scalar(select(User.id).join(Membership).join(Organization).where(
            User.email == email, Organization.kind == "customer").limit(1)):
        return True
    same = [c for c in (Rfq.contact_email == email if email else None, Rfq.contact_phone == phone if phone else None)
            if c is not None]
    return bool(same) and db.scalar(select(Rfq.id).where(or_(*same)).limit(1)) is not None


def receive(db: Session, raw: bytes) -> tuple[Rfq, bool]:
    """Store one enquiry. Returns the request and whether it is new."""
    try:
        message = json.loads(raw)
        if message["type"] != "request.created":
            raise Invalid("Only new requests are accepted here.")
        data = WebsiteRequest.model_validate(message["request"])
    except (ValueError, KeyError, TypeError, ValidationError):
        raise Invalid("This is not a request we understand.") from None
    digest = hashlib.sha256(json.dumps(message["request"], sort_keys=True).encode()).hexdigest()
    key = f"website:{data.id}"
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": key})
    if existing := db.scalar(select(Rfq).where(Rfq.idempotency_key == key)):
        if existing.content_hash != digest:
            raise Conflict("This id was already used for a different request.")
        return existing, False
    if db.scalar(select(Rfq.id).where(Rfq.ref == data.ref)):
        raise Conflict("This reference is already in use.")

    settings, email, phone = get_settings(), data.contact.email.lower(), None
    details = [data.details] if data.details else []
    if data.contact.phone:
        try:
            phone = normalize_phone(data.contact.phone)
        except ValueError:  # the country is never guessed
            details.append(f"Phone as typed: {data.contact.phone}")
    if data.file_count:
        details.append(f"{data.file_count} file(s) are on the website: {data.admin_url}")
    for channel, address in (("email", email), ("sms", phone), ("whatsapp", phone)):
        if getattr(data.consent, channel) and address:
            set_consent(db, channel, address, "opted_in", "rfq_form")
    known = _known(db, email, phone)
    rfq = rfqs.create(
        db, actor="website", org_id=None, source="website", key=key, ref=data.ref, content_hash=digest, files=[],
        in_outreach=message.get("via") == "outreach",  # it came through Outreach, which keeps its own copy
        items=[_item(i) for i in data.items],
        fields={
            "company_name": data.contact.company or data.contact.name, "contact_name": data.contact.name,
            "contact_email": email, "contact_phone": phone, "preferred_channel": "email" if email else "whatsapp",
            "destination_country": data.destination.country, "destination_city": data.destination.city,
            "delivery_address": data.destination.address, "required_date": None,
            "currency": data.currency if data.currency in settings.currencies else settings.currencies[0],
            "details": "\n".join(details),
        },
    )
    if not known:  # nobody to confuse them with, so there is nothing to confirm
        org = Organization(kind="customer", name=rfq.company_name, country=rfq.destination_country, currency=rfq.currency)
        db.add(org)
        audit.record(db, "website", "customer.created", org, org_id=org.id, name=org.name)
        rfqs.link_org(db, "website", rfq, org)
    return rfq, True
