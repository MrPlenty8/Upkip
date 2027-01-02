from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import audit, jobs
from app.clock import add_business_minutes, now
from app.context import Principal
from app.errors import Conflict, Invalid
from app.models.core import Membership, Organization, User
from app.models.rfq import Document, Rfq, RfqItem, RfqMessage
from app.refs import next_ref
from app.schemas import Currency, Email, Input, NameStr, OptText, Phone, Text
from app.services import documents, outreach
from app.services.assignment import least_loaded
from app.services.contacts import set_consent
from app.services.customers import way_in
from app.services.notify import Contact, notify
from app.services.privacy import check_customer_text

OPEN = ("new", "info_needed", "sourcing", "quoted")
REVIEW_MINUTES = 240  # one half working day to look at a new request

Quantity = Annotated[Decimal, Field(gt=0, le=Decimal("99999999"), decimal_places=3)]


class ItemIn(Input):
    description: str = Field(min_length=2, max_length=500)
    quantity: Quantity
    unit: str = Field("each", min_length=1, max_length=40)
    specifications: OptText = ""


class RfqIn(Input):
    destination_country: str = Field(min_length=2, max_length=80)
    destination_city: str = Field(min_length=1, max_length=120)
    delivery_address: OptText = ""
    required_date: date | None = None
    currency: Currency = "ZAR"
    details: OptText = ""
    items: list[ItemIn] = Field(min_length=1, max_length=100)

    @field_validator("required_date")
    @classmethod
    def not_past(cls, value):
        if value and value < now().date():
            raise ValueError("Choose a date that is not in the past.")
        return value


class PublicRfqIn(RfqIn):
    company_name: NameStr
    contact_name: NameStr
    contact_email: Email
    contact_phone: Phone | None = None
    preferred_channel: Literal["email", "sms", "whatsapp"] = "email"
    consent_email: bool
    consent_sms: bool = False
    consent_whatsapp: bool = False

    @model_validator(mode="after")
    def contactable(self):
        if not (self.consent_email or self.consent_sms or self.consent_whatsapp):
            raise ValueError("Allow at least one way for us to contact you about this request.")
        if (self.consent_sms or self.consent_whatsapp) and not self.contact_phone:
            raise ValueError("Add a phone number to receive SMS or WhatsApp updates.")
        return self


def contact(rfq: Rfq) -> Contact:
    return Contact(rfq.contact_name, rfq.contact_email, rfq.contact_phone, rfq.preferred_channel)


def place(*parts: str) -> str:
    """City and country for reading. The website does not ask for a country."""
    return ", ".join(p for p in parts if p) or "Not given"


def _create(db: Session, data: RfqIn, files, *, actor, org_id, source: str, key: str | None, person: dict) -> Rfq:
    if key and (existing := db.scalar(select(Rfq).where(Rfq.idempotency_key == key))):
        if existing.contact_email != person["contact_email"] or existing.org_id != org_id and source == "portal":
            raise Conflict("This submission key was already used.")
        return existing
    return create(db, actor=actor, org_id=org_id, source=source, key=key, files=files,
                  fields=person | data.model_dump(include=set(RfqIn.model_fields) - {"items"}),
                  items=[i.model_dump() for i in data.items])


def create(db: Session, *, fields: dict, items: list[dict], files, actor, org_id, source: str, key: str | None,
           ref: str | None = None, content_hash: str | None = None, in_outreach: bool = False) -> Rfq:
    owner = least_loaded(db, "admin", Rfq.owner_id, Rfq.status.in_(OPEN))
    rfq = Rfq(
        ref=ref or next_ref(db, "REQ"), org_id=org_id, source=source, idempotency_key=key, content_hash=content_hash,
        owner_id=owner.id if owner else None, due_at=add_business_minutes(now(), REVIEW_MINUTES), **fields,
        items=[RfqItem(line_no=i, **item) for i, item in enumerate(items, 1)],
    )
    db.add(rfq)
    documents.store(db, files, rfq, "rfq_attachment", org_id=org_id, customer_visible=True,
                    uploaded_by_id=None if isinstance(actor, str) else actor.user.id)
    audit.record(db, actor, "rfq.submitted", rfq, ref=rfq.ref, source=source, items=len(rfq.items), files=len(files))
    jobs.alert(db, "rfq_new", f"New request {rfq.ref} from {rfq.company_name}", rfq, owner_role="admin",
               assignee_id=rfq.owner_id)
    notify(db, "rfq_received", contact(rfq), rfq, org_id=org_id, ref=rfq.ref)
    if not in_outreach:
        outreach.queue(db, "request.created", rfq)
    return rfq


def submit_public(db: Session, data: PublicRfqIn, files, key: str | None) -> Rfq:
    for channel in ("email", "sms", "whatsapp"):
        address = data.contact_email if channel == "email" else data.contact_phone
        if getattr(data, f"consent_{channel}") and address:
            set_consent(db, channel, address, "opted_in", "rfq_form")
    person = data.model_dump(include={"company_name", "contact_name", "contact_email", "contact_phone", "preferred_channel"})
    return _create(db, data, files, actor="public form", org_id=None, source="public", key=key, person=person)


def submit_portal(db: Session, me: Principal, data: RfqIn, files, key: str | None) -> Rfq:
    person = {
        "company_name": me.org.name, "contact_name": me.user.name, "contact_email": me.user.email,
        "contact_phone": me.user.phone, "preferred_channel": me.user.preferred_channel,
    }
    return _create(db, data, files, actor=me, org_id=me.org.id, source="portal", key=key, person=person)


def suggested_org(db: Session, rfq: Rfq) -> Organization | None:
    """A customer who used these contact details before. A hint only: staff must confirm."""
    member = db.scalar(
        select(Organization).join(Membership).join(User)
        .where(User.email == rfq.contact_email, Organization.kind == "customer")
    )
    return member or org_of(db, rfq.contact_email, rfq.contact_phone)


def org_of(db: Session, email: str | None, phone: str | None) -> Organization | None:
    """The customer behind the newest request with this email or phone."""
    same = [c for c, v in ((Rfq.contact_email == email, email), (Rfq.contact_phone == phone, phone)) if v]
    return db.scalar(select(Organization).join(Rfq, Rfq.org_id == Organization.id).where(or_(*same))
                     .order_by(Rfq.created_at.desc()).limit(1)) if same else None


def change_contact(db: Session, me: Principal, rfq: Rfq, *, name: str, email: str, phone: str | None,
                   whatsapp_ok: bool) -> None:
    if not email and not phone:
        raise Invalid("Keep an email address or a phone number.", fields={"contact_email": "Required without a phone."})
    if whatsapp_ok and not phone:
        raise Invalid("Add the phone number first.", fields={"contact_phone": "Required for WhatsApp."})
    rfq.contact_name, rfq.contact_email, rfq.contact_phone = name, email, phone
    rfq.preferred_channel = rfq.preferred_channel if email else "whatsapp"
    if whatsapp_ok:
        set_consent(db, "whatsapp", phone, "opted_in", "staff")
    audit.record(db, me, "rfq.contact_changed", rfq, whatsapp_ok=whatsapp_ok)


def link_org(db: Session, me: Principal | str, rfq: Rfq, org: Organization) -> None:
    if rfq.org_id and rfq.org_id != org.id and rfq.status not in ("new", "info_needed", "sourcing"):
        raise Conflict("This request already has a quote, so its customer cannot change.")
    before = rfq.org_id
    rfq.org = org
    for d in db.scalars(select(Document).where(Document.entity_type == "rfqs", Document.entity_id == rfq.id)):
        d.org_id = org.id
    audit.record(db, me, "rfq.customer_linked", rfq, org_id=org.id, before=before, after=org.id)


def add_message(db: Session, me: Principal | str, rfq: Rfq, body: str, *, internal: bool = False) -> RfqMessage:
    """`me` is a name when the customer answers through their private link."""
    linked = isinstance(me, str)
    message = RfqMessage(rfq_id=rfq.id, author_id=None if linked else me.user.id, author_name=me if linked else me.user.name,
                         from_customer=linked or not me.is_staff, internal=internal, body=body)
    db.add(message)
    audit.record(db, me, "rfq.note_added" if internal else "rfq.message_added", rfq)
    return message


def request_info(db: Session, me: Principal, rfq: Rfq, question: Text) -> None:
    if rfq.status not in ("new", "sourcing", "info_needed"):
        raise Conflict("Questions can only be asked before a quote is sent.")
    if rfq.org_id is None:
        raise Conflict("Link this request to a customer first, so they can answer in the portal.")
    check_customer_text(db, question)
    message = add_message(db, me, rfq, question)
    if rfq.status != "info_needed":
        rfq.resume_status, rfq.status = rfq.status, "info_needed"
    db.flush()
    notify(db, "rfq_info_needed", contact(rfq), rfq, org_id=rfq.org_id, dedupe=str(message.id), ref=rfq.ref,
           question=question,
           **way_in(db, rfq.org_id, rfq.contact_email, f"/portal/requests/{rfq.id}", "request", rfq.id))


def customer_reply(db: Session, me: Principal | str, rfq: Rfq, body: str) -> None:
    if rfq.status not in OPEN:
        raise Conflict("This request is closed.")
    message = add_message(db, me, rfq, body)
    if rfq.status == "info_needed":
        rfq.status, rfq.resume_status = rfq.resume_status or "new", None
        rfq.due_at = add_business_minutes(now(), REVIEW_MINUTES)
    db.flush()
    jobs.alert(db, "rfq_reply", f"{rfq.company_name} replied on {rfq.ref}", rfq, owner_role="admin",
               assignee_id=rfq.owner_id, dedupe=str(message.id))


def cancel(db: Session, me: Principal, rfq: Rfq, reason: str) -> None:
    if rfq.status not in OPEN:
        raise Conflict("This request is already closed.")
    if not reason:
        raise Invalid("Give a reason.", fields={"reason": "Required."})
    rfq.status = "cancelled"
    audit.record(db, me, "rfq.cancelled", rfq, reason=reason)


def next_action(rfq: Rfq) -> str:
    if rfq.status in ("new", "sourcing") and rfq.org_id is None:
        return "Confirm which customer this is"
    return {
        "new": "Review and start sourcing", "info_needed": "Waiting for the customer",
        "sourcing": "Collect supplier offers and build a quote", "quoted": "Follow up on the quote",
    }.get(rfq.status, "None")
