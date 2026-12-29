import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import select

from app import projections
from app.context import Principal, customer, get_or_404, staff
from app.db import Db
from app.errors import NotFound
from app.models.fulfillment import Order
from app.models.support import Invoice, PaymentLink
from app.schemas import Input, Text
from app.services import billing, inbound

router = APIRouter(tags=["invoices"])


@router.get("/portal/invoices")
def my_invoices(db: Db, me: Principal = customer("portal.invoice")):
    rows = db.scalars(select(Invoice).where(Invoice.org_id == me.org.id, Invoice.status.in_(["issued", "paid"]))
                      .order_by(Invoice.issued_at.desc()))
    return [projections.invoice_row(i) for i in rows]


@router.get("/portal/invoices/{invoice_id}")
def my_invoice(invoice_id: uuid.UUID, db: Db, me: Principal = customer("portal.invoice")):
    i = db.scalar(select(Invoice).where(Invoice.id == invoice_id, Invoice.org_id == me.org.id,
                                        Invoice.status.in_(["issued", "paid"])))
    if i is None:
        raise NotFound("Invoice")
    return projections.invoice_detail(i)


def staff_out(i: Invoice) -> dict:
    return projections.invoice_detail(i) | {
        "customer": i.org.name, "created_at": i.created_at,
        "payments": [{"at": p.created_at, "source": p.source, "reference": p.external_id, "amount": p.amount,
                      "currency": p.currency, "status": p.status, "note": p.note} for p in i.payments],
    }


@router.get("/ops/invoices")
def list_invoices(db: Db, _: Principal = staff("invoice.view")):
    rows = db.scalars(select(Invoice).order_by(Invoice.created_at.desc()).limit(200))
    return [projections.invoice_row(i) | {"customer": i.org.name} for i in rows]


@router.get("/ops/invoices/{invoice_id}")
def get_invoice(invoice_id: uuid.UUID, db: Db, _: Principal = staff("invoice.view")):
    return staff_out(get_or_404(db, Invoice, invoice_id, "Invoice"))


class InvoiceIn(Input):
    due_date: date


@router.post("/ops/orders/{order_id}/invoice", status_code=201)
def create_invoice(order_id: uuid.UUID, data: InvoiceIn, db: Db, me: Principal = staff("invoice.manage")):
    i = billing.create(db, me, get_or_404(db, Order, order_id, "Order", lock=True), data.due_date)
    db.flush()
    return staff_out(i)


@router.post("/ops/invoices/{invoice_id}/issue")
def issue(invoice_id: uuid.UUID, db: Db, me: Principal = staff("invoice.manage")):
    i = get_or_404(db, Invoice, invoice_id, "Invoice", lock=True)
    billing.issue(db, me, i)
    return staff_out(i)


class VoidIn(Input):
    reason: Text


@router.post("/ops/invoices/{invoice_id}/void")
def void(invoice_id: uuid.UUID, data: VoidIn, db: Db, me: Principal = staff("invoice.manage")):
    i = get_or_404(db, Invoice, invoice_id, "Invoice", lock=True)
    billing.void(db, me, i, data.reason)
    return staff_out(i)


class PaymentIn(Input):
    amount: Annotated[Decimal, Field(gt=0, le=Decimal("999999999"), decimal_places=2)]
    reference: str = Field(min_length=1, max_length=100)


@router.post("/ops/invoices/{invoice_id}/payments", status_code=201)
def record_payment(invoice_id: uuid.UUID, data: PaymentIn, db: Db, me: Principal = staff("invoice.manage")):
    i = get_or_404(db, Invoice, invoice_id, "Invoice", lock=True)
    billing.record_manual(db, me, i, data.amount, data.reference)
    return staff_out(i)


# Practice payments exist only while the fake provider is configured. No money moves.

def _practice_link(db, external_id: str) -> PaymentLink:
    from app.config import get_settings

    link = db.scalar(select(PaymentLink).where(PaymentLink.external_id == external_id, PaymentLink.provider == "fake"))
    if link is None or get_settings().payment_provider != "fake":
        raise NotFound("Payment page")
    return link


@router.get("/public/practice-payments/{external_id}")
def practice_payment(external_id: str, db: Db):
    link = _practice_link(db, external_id)
    invoice = db.get(Invoice, link.invoice_id)
    return {"reference": invoice.ref, "amount": link.amount, "currency": link.currency, "paid": invoice.status == "paid"}


@router.post("/public/practice-payments/{external_id}", status_code=202)
def practice_pay(external_id: str, db: Db):
    link = _practice_link(db, external_id)
    inbound.ingest(db, "payment", f"practice-{external_id}",
                   {"link_id": external_id, "amount": str(link.amount), "currency": link.currency})
    return {"accepted": True}
