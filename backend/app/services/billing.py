"""Pro forma invoices and payments. Tax invoices wait for confirmed accounting rules."""

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit, jobs
from app.clock import now
from app.context import Principal
from app.errors import Conflict, Invalid
from app.models.fulfillment import Order
from app.models.support import Invoice, Payment, PaymentLink
from app.providers import PermanentError
from app.providers.payments import payment_provider
from app.refs import next_ref
from app.services import automation
from app.services.customers import way_in
from app.services.exceptions import open_exception
from app.services.fulfillment import contact_for
from app.services.notify import notify


def create(db: Session, me: Principal, order: Order, due_date: date) -> Invoice:
    if order.status == "cancelled":
        raise Conflict("This order is cancelled.")
    if db.scalar(select(Invoice.id).where(Invoice.order_id == order.id, Invoice.status != "void")):
        raise Conflict("This order already has an invoice.")
    if due_date < now().date():
        raise Invalid("Choose a due date that is not in the past.", fields={"due_date": "In the past."})
    invoice = Invoice(ref=next_ref(db, "INV"), org_id=order.org_id, order_id=order.id, currency=order.currency,
                      total=order.total, due_date=due_date)
    db.add(invoice)
    audit.record(db, me, "invoice.created", invoice, ref=invoice.ref, order=order.ref, total=order.total)
    return invoice


def issue(db: Session, me: Principal | str, invoice: Invoice) -> None:
    if invoice.status != "draft":
        raise Conflict("Only a draft can be issued.")
    invoice.status, invoice.issued_at = "issued", now()
    audit.record(db, me, "invoice.issued", invoice)
    if payment_provider():
        jobs.enqueue(db, "create_payment_link", {"invoice_id": str(invoice.id)}, owner_role="admin",
                     dedupe_key=f"paylink:{invoice.id}")
    contact = contact_for(db, invoice.order)
    notify(db, "invoice_issued", contact, invoice, org_id=invoice.org_id, ref=invoice.ref,
           **way_in(db, invoice.org_id, contact.email, f"/portal/invoices/{invoice.id}", "invoice", invoice.id))


@jobs.handler("create_payment_link")
def create_payment_link(db: Session, payload: dict) -> None:
    invoice = db.get(Invoice, uuid.UUID(payload["invoice_id"]), with_for_update=True)
    if invoice.status != "issued" or invoice.links:
        return
    provider = payment_provider()
    if provider is None:
        raise PermanentError("No payment provider is configured")
    link = provider.create_link(idempotency_key=invoice.id.hex, reference=invoice.ref, amount=invoice.total,
                                currency=invoice.currency)
    db.add(PaymentLink(invoice_id=invoice.id, provider=provider.name, external_id=link.external_id, url=link.url,
                       amount=invoice.total, currency=invoice.currency))


def paid_amount(invoice: Invoice) -> Decimal:
    return sum((p.amount for p in invoice.payments if p.status == "applied"), Decimal(0))


def void(db: Session, me: Principal, invoice: Invoice, reason: str) -> None:
    if invoice.status not in ("draft", "issued") or paid_amount(invoice):
        raise Conflict("An invoice with payments cannot be voided.")
    invoice.status = "void"
    audit.record(db, me, "invoice.voided", invoice, reason=reason)


def order_cancelled(db: Session, me: Principal, order: Order) -> None:
    """Nobody should pay for a cancelled order. Money already received needs a person."""
    invoice = db.scalar(select(Invoice).where(Invoice.order_id == order.id, Invoice.status != "void"))
    if invoice is None:
        return
    if invoice.status == "paid" or paid_amount(invoice):
        jobs.alert(db, "refund_needed", f"{order.ref} was cancelled after a payment on {invoice.ref}", invoice,
                   owner_role="admin", severity="high")
    else:
        void(db, me, invoice, "Order cancelled")


def _settle(db: Session, invoice: Invoice, actor: Principal | str) -> None:
    db.flush()
    db.refresh(invoice, ["payments"])
    if invoice.status == "issued" and paid_amount(invoice) >= invoice.total:
        invoice.status, invoice.paid_at = "paid", now()
        audit.record(db, actor, "invoice.paid", invoice)
        automation.queue(db, "close_order", invoice.order_id)
        notify(db, "payment_received", contact_for(db, invoice.order), invoice, org_id=invoice.org_id, ref=invoice.ref)


def record_manual(db: Session, me: Principal, invoice: Invoice, amount: Decimal, reference: str) -> None:
    """Money seen in the bank account, for example an EFT."""
    if invoice.status != "issued":
        raise Conflict("Only an issued, unpaid invoice can receive a payment.")
    outstanding = invoice.total - paid_amount(invoice)
    if amount > outstanding:
        raise Invalid(f"Only {invoice.currency} {outstanding} is outstanding.", fields={"amount": "Too high."})
    external_id = f"manual:{invoice.id}:{reference}"
    if db.scalar(select(Payment.id).where(Payment.external_id == external_id)):
        raise Conflict("That bank reference is already recorded on this invoice.")
    db.add(Payment(invoice_id=invoice.id, source="manual", external_id=external_id, amount=amount,
                   currency=invoice.currency, status="applied"))
    audit.record(db, me, "payment.recorded", invoice, amount=amount, reference=reference)
    _settle(db, invoice, me)


def apply_provider_payment(db: Session, external_id: str, link_id: str, amount: Decimal, currency: str) -> None:
    """Apply a verified provider event. Anything unexpected becomes a finance exception, never a silent change."""
    if db.scalar(select(Payment.id).where(Payment.external_id == external_id)):
        return
    link = db.scalar(select(PaymentLink).where(PaymentLink.external_id == link_id))
    if link is None:
        raise PermanentError(f"unknown payment link {link_id}")
    invoice = db.get(Invoice, link.invoice_id, with_for_update=True)
    problem = ""
    if invoice.status != "issued":
        problem = f"invoice is {invoice.status}"
    elif (amount, currency) != (link.amount, link.currency):
        problem = f"expected {link.currency} {link.amount}"
    elif paid_amount(invoice) + amount > invoice.total:
        problem = "invoice was already partly paid"
    db.add(Payment(invoice_id=invoice.id, source=link.provider, external_id=external_id, amount=amount,
                   currency=currency, status="mismatch" if problem else "applied", note=problem))
    if problem:
        open_exception(db, "payment_mismatch", f"{invoice.ref}: received {currency} {amount}, but {problem}.",
                       order=invoice.order, dedupe=f"payment:{external_id}")
    else:
        audit.record(db, link.provider, "payment.applied", invoice, amount=amount)
        _settle(db, invoice, link.provider)
