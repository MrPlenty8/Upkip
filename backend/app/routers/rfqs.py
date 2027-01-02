import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, Header, Request, UploadFile
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app import audit, projections
from app.clock import now
from app.context import Principal, customer, get_or_404, owned, staff
from app.db import Db
from app.errors import Forbidden, Invalid, NotFound, validation_fields
from app.models.core import Membership, Organization, User
from app.models.rfq import Document, Rfq
from app.ratelimit import hit
from app.routers.admin import customer_org
from app.routers.auth import client_ip
from app.schemas import Email, Input, NameStr, Phone, Text
from app.services import accounts, documents, rfqs
from app.services.assignment import is_staff_user

router = APIRouter(tags=["rfqs"])

IdempotencyKey = Annotated[str | None, Header(min_length=16, max_length=100)]
Files = Annotated[list[UploadFile], File()]


def parse(model, payload: str):
    try:
        return model.model_validate_json(payload)
    except ValidationError as exc:
        fields = validation_fields(exc.errors())
        raise Invalid(fields.get("request", "Check the highlighted fields."), fields=fields) from exc


# Public

@router.post("/public/rfqs", status_code=201)
def submit_public(
    request: Request, db: Db, payload: Annotated[str, Form(max_length=200_000)], files: Files = [],  # noqa: B006
    website: Annotated[str, Form()] = "", idempotency_key: IdempotencyKey = None,
):
    hit("rfq-ip", client_ip(request), 20, 3600)
    if website:  # hidden field that only bots fill in
        return {"ref": "REQ-RECEIVED"}
    data = parse(rfqs.PublicRfqIn, payload)
    rfq = rfqs.submit_public(db, data, documents.read_uploads(files), idempotency_key)
    return {"ref": rfq.ref}


# Customer portal

@router.get("/portal/rfqs")
def my_rfqs(db: Db, me: Principal = customer("portal.view")):
    rows = db.scalars(
        select(Rfq).where(Rfq.org_id == me.org.id).options(selectinload(Rfq.items)).order_by(Rfq.created_at.desc())
    )
    return [projections.rfq_row(r) for r in rows]


@router.post("/portal/rfqs", status_code=201)
def submit_portal(
    db: Db, payload: Annotated[str, Form(max_length=200_000)], files: Files = [],  # noqa: B006
    idempotency_key: IdempotencyKey = None, me: Principal = customer("portal.request"),
):
    rfq = rfqs.submit_portal(db, me, parse(rfqs.RfqIn, payload), documents.read_uploads(files), idempotency_key)
    return {"id": rfq.id, "ref": rfq.ref}


@router.get("/portal/rfqs/{rfq_id}")
def my_rfq(rfq_id: uuid.UUID, db: Db, me: Principal = customer("portal.view")):
    return projections.rfq_detail(db, owned(db, Rfq, rfq_id, me, "Request"))


class Reply(Input):
    body: Text


@router.post("/portal/rfqs/{rfq_id}/messages", status_code=201)
def reply(rfq_id: uuid.UUID, data: Reply, db: Db, me: Principal = customer("portal.request")):
    rfq = owned(db, Rfq, rfq_id, me, "Request", lock=True)
    rfqs.customer_reply(db, me, rfq, data.body)
    db.expire(rfq)
    return projections.rfq_detail(db, rfq)


@router.post("/portal/rfqs/{rfq_id}/files", status_code=201)
def add_files(rfq_id: uuid.UUID, files: Files, db: Db, me: Principal = customer("portal.request")):
    rfq = owned(db, Rfq, rfq_id, me, "Request")
    documents.store(db, documents.read_uploads(files), rfq, "rfq_attachment", org_id=me.org.id,
                    customer_visible=True, uploaded_by_id=me.user.id)
    audit.record(db, me, "rfq.files_added", rfq, count=len(files))
    return projections.rfq_detail(db, rfq)


@router.get("/portal/documents/{document_id}")
def my_document(document_id: uuid.UUID, db: Db, me: Principal = customer("portal.view")):
    document = owned(db, Document, document_id, me, "File")
    if not document.customer_visible:
        raise NotFound("File")
    return documents.download(document)


# Staff

def staff_row(r: Rfq) -> dict:
    return {
        "id": r.id, "ref": r.ref, "status": r.status, "company_name": r.company_name, "priority": r.priority,
        "source": r.source, "customer": r.org.name if r.org else None, "org_id": r.org_id,
        "owner": r.owner.name if r.owner else None, "owner_id": r.owner_id, "due_at": r.due_at,
        "overdue": r.status in ("new", "sourcing") and r.due_at < now(), "next_action": rfqs.next_action(r),
        "created_at": r.created_at, "summary": r.items[0].description, "item_count": len(r.items),
    }


def staff_detail(db, r: Rfq) -> dict:
    suggestion = None if r.org_id else rfqs.suggested_org(db, r)
    return staff_row(r) | {
        "contact_name": r.contact_name, "contact_email": r.contact_email, "contact_phone": r.contact_phone,
        "destination_country": r.destination_country, "destination_city": r.destination_city,
        "delivery_address": r.delivery_address, "required_date": r.required_date, "currency": r.currency,
        "details": r.details,
        "suggested_customer": {"id": suggestion.id, "name": suggestion.name} if suggestion else None,
        "items": [
            {"id": i.id, "line_no": i.line_no, "description": i.description, "quantity": i.quantity,
             "unit": i.unit, "specifications": i.specifications}
            for i in r.items
        ],
        "messages": [
            {"id": m.id, "body": m.body, "author": m.author_name, "from_customer": m.from_customer,
             "internal": m.internal, "created_at": m.created_at}
            for m in r.messages
        ],
        "documents": documents.documents_for(db, r),
    }


@router.get("/ops/rfqs")
def queue(
    db: Db, me: Principal = staff("rfq.view"), status: str | None = None, mine: bool = False,
):
    query = select(Rfq).options(selectinload(Rfq.items), selectinload(Rfq.org), selectinload(Rfq.owner))
    query = query.where(Rfq.status == status) if status else query.where(Rfq.status.in_(rfqs.OPEN))
    if mine:
        query = query.where(Rfq.owner_id == me.user.id)
    return [staff_row(r) for r in db.scalars(query.order_by(Rfq.due_at).limit(200))]


@router.get("/ops/rfqs/{rfq_id}")
def get_rfq(rfq_id: uuid.UUID, db: Db, _: Principal = staff("rfq.view")):
    return staff_detail(db, get_or_404(db, Rfq, rfq_id, "Request"))


class RfqChange(Input):
    owner_id: uuid.UUID | None = None
    priority: Literal["low", "normal", "high", "urgent"] | None = None


class ContactChange(Input):
    contact_name: NameStr
    contact_email: Email | Literal[""] = ""
    contact_phone: Phone | None = None
    whatsapp_ok: bool = False  # the customer told a person that WhatsApp is fine


@router.put("/ops/rfqs/{rfq_id}/contact")
def change_contact(rfq_id: uuid.UUID, data: ContactChange, db: Db, me: Principal = staff("rfq.manage")):
    r = get_or_404(db, Rfq, rfq_id, "Request", lock=True)
    rfqs.change_contact(db, me, r, name=data.contact_name, email=data.contact_email, phone=data.contact_phone,
                        whatsapp_ok=data.whatsapp_ok)
    return staff_detail(db, r)


@router.patch("/ops/rfqs/{rfq_id}")
def change_rfq(rfq_id: uuid.UUID, data: RfqChange, db: Db, me: Principal = staff("rfq.manage")):
    r = get_or_404(db, Rfq, rfq_id, "Request", lock=True)
    if data.owner_id:
        if not is_staff_user(db, data.owner_id):
            raise Invalid("Choose an active staff member.", fields={"owner_id": "Not staff."})
        r.owner_id = data.owner_id
    if data.priority:
        r.priority = data.priority
    audit.record(db, me, "rfq.changed", r, **data.model_dump(exclude_none=True))
    db.refresh(r)
    return staff_detail(db, r)


class LinkCustomer(Input):
    org_id: uuid.UUID | None = None  # empty creates a customer from the request
    invite_contact: bool = False


@router.post("/ops/rfqs/{rfq_id}/customer")
def link_customer(rfq_id: uuid.UUID, data: LinkCustomer, db: Db, me: Principal = staff("rfq.manage")):
    r = get_or_404(db, Rfq, rfq_id, "Request", lock=True)
    if not me.can("customer.manage"):
        raise Forbidden
    if data.org_id:
        org = customer_org(db, data.org_id)
    else:
        org = Organization(kind="customer", name=r.company_name, country=r.destination_country, currency=r.currency)
        db.add(org)
        audit.record(db, me, "customer.created", org, org_id=org.id, name=org.name)
    if data.invite_contact and not r.contact_email:
        raise Invalid("This person gave no email address, so there is nobody to invite.", fields={"invite": "No email."})
    rfqs.link_org(db, me, r, org)
    if data.invite_contact:
        existing = db.scalar(
            select(Membership).join(User).where(User.email == r.contact_email, Membership.org_id == org.id)
        )
        if existing is None:
            accounts.invite(db, me, org, r.contact_email, r.contact_name, "client", r.contact_phone)
    return staff_detail(db, r)


@router.post("/ops/rfqs/{rfq_id}/request-info")
def request_info(rfq_id: uuid.UUID, data: Reply, db: Db, me: Principal = staff("rfq.manage")):
    r = get_or_404(db, Rfq, rfq_id, "Request", lock=True)
    rfqs.request_info(db, me, r, data.body)
    db.expire(r)
    return staff_detail(db, r)


@router.post("/ops/rfqs/{rfq_id}/notes", status_code=201)
def add_note(rfq_id: uuid.UUID, data: Reply, db: Db, me: Principal = staff("rfq.view")):
    r = get_or_404(db, Rfq, rfq_id, "Request")
    rfqs.add_message(db, me, r, data.body, internal=True)
    db.flush()
    db.expire(r)
    return staff_detail(db, r)


class Reason(Input):
    reason: Text


@router.post("/ops/rfqs/{rfq_id}/cancel")
def cancel(rfq_id: uuid.UUID, data: Reason, db: Db, me: Principal = staff("rfq.manage")):
    r = get_or_404(db, Rfq, rfq_id, "Request", lock=True)
    rfqs.cancel(db, me, r, data.reason)
    return staff_detail(db, r)


@router.get("/ops/documents/{document_id}")
def staff_document(document_id: uuid.UUID, db: Db, me: Principal = staff("staff.view")):
    document = get_or_404(db, Document, document_id, "File")
    if not me.can(documents.KIND_PERMISSION[document.kind]):
        raise Forbidden
    return documents.download(document)
