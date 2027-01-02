"""Everything a customer can see, built field by field.

Never pass a model through as-is here. Suppliers, costs, margins, internal notes and
staff-only states must not appear in this module's output.
"""

from sqlalchemy.orm import Session, object_session

from app.models.fulfillment import Order, Shipment
from app.models.quoting import QuoteVersion
from app.models.rfq import Rfq
from app.models.support import Invoice, ReturnRequest, Ticket
from app.services.billing import paid_amount
from app.services.business import seller
from app.services.documents import documents_for
from app.services.fulfillment import MILESTONES, customer_status
from app.services.rfqs import place
from app.services.tickets import about as ticket_about

RFQ_STATUS = {
    "new": "Quote submitted", "info_needed": "We need more details", "sourcing": "Sourcing",
    "quoted": "Quote ready", "won": "Approved", "lost": "Declined", "cancelled": "Cancelled",
}


def rfq_row(rfq: Rfq) -> dict:
    return {
        "id": rfq.id, "ref": rfq.ref, "status": rfq.status, "status_label": RFQ_STATUS[rfq.status],
        "created_at": rfq.created_at, "required_date": rfq.required_date,
        "destination": place(rfq.destination_city, rfq.destination_country),
        "summary": rfq.items[0].description, "item_count": len(rfq.items),
    }


def rfq_detail(db: Session, rfq: Rfq) -> dict:
    return rfq_row(rfq) | {
        "delivery_address": rfq.delivery_address, "currency": rfq.currency, "details": rfq.details,
        "contact_name": rfq.contact_name,
        "items": [
            {"line_no": i.line_no, "description": i.description, "quantity": i.quantity, "unit": i.unit,
             "specifications": i.specifications}
            for i in rfq.items
        ],
        "messages": [
            {"id": m.id, "body": m.body, "from_customer": m.from_customer, "created_at": m.created_at,
             "author": m.author_name if m.from_customer else "Upkip team"}
            for m in rfq.messages if not m.internal
        ],
        "documents": documents_for(db, rfq, customer=True),
    }


# Quotes

QUOTE_STATUS = {
    "sent": "Awaiting approval", "accepted": "Approved", "declined": "Declined",
    "revision_requested": "Revision requested", "expired": "Expired", "superseded": "Replaced by a newer version",
}
TAX_NOTE = "Prices exclude tax. Tax treatment will be confirmed on your invoice."
INVOICE_TAX_NOTE = "Prices exclude tax. This is a pro forma invoice, not a tax invoice."


def quote_row(v: QuoteVersion) -> dict:
    return {
        "id": v.id, "ref": v.quote.ref, "version": v.version, "status": v.status,
        "status_label": QUOTE_STATUS[v.status], "currency": v.currency, "total": v.total,
        "valid_until": v.valid_until, "expected_delivery": v.expected_delivery, "sent_at": v.approved_at,
        "rfq_id": v.quote.rfq_id, "rfq_ref": v.quote.rfq.ref,
    }


def quote_detail(v: QuoteVersion, order=None) -> dict:
    return quote_row(v) | {
        "seller": seller(object_session(v)), "tracking_code": order.tracking_code if order else None,
        "company_name": v.quote.org.name, "freight": v.freight_price, "terms": v.assumptions, "tax_note": TAX_NOTE,
        "can_decide": v.status == "sent",
        "order": {"id": order.id, "ref": order.ref} if order else None,
        "lines": [
            {"line_no": li.line_no, "description": li.description, "quantity": li.quantity, "unit": li.unit,
             "unit_price": li.unit_price, "line_total": li.line_total}
            for li in v.lines
        ],
    }


# Orders

def order_row(o: Order) -> dict:
    return {
        "id": o.id, "ref": o.ref, "status_label": customer_status(o), "created_at": o.created_at,
        "promised_date": o.promised_date, "currency": o.currency, "total": o.total, "po_number": o.po_number,
        "tracking_code": o.tracking_code,
        "summary": o.lines[0].description, "item_count": len(o.lines),
    }


def shipment_out(s) -> dict:
    return {
        "id": s.id, "ref": s.ref, "carrier": s.carrier, "tracking_number": s.tracking_number,
        "status_label": {"exception": "Delivery problem"}.get(s.status, s.status.replace("_", " ").capitalize()),
        "dispatched_at": s.dispatched_at, "expected_date": s.expected_date, "delivered_at": s.delivered_at,
        "received_by": s.received_by,
        "packages": [{"id": p.id, "ref": p.ref, "weight_kg": p.weight_kg} for p in s.packages],
        "events": [
            {"status_label": {"exception": "Delivery problem"}.get(e.status, e.status.replace("_", " ").capitalize()),
             "occurred_at": e.occurred_at, "location": e.location}
            for e in sorted(s.tracking, key=lambda e: e.occurred_at, reverse=True)
        ],
    }


def return_out(r: ReturnRequest) -> dict:
    return {
        "id": r.id, "ref": r.ref, "status": r.status, "reason": r.reason, "note": r.customer_note,
        "resolution": r.resolution, "created_at": r.created_at,
        "lines": [{"description": li.order_line.description, "quantity": li.quantity, "unit": li.order_line.unit} for li in r.lines],
    }


def order_detail(db: Session, o: Order, returns: list[ReturnRequest], returnable: dict) -> dict:
    status = customer_status(o)
    return order_row(o) | {
        "delivery_address": o.delivery_address, "freight": o.freight_price,
        "milestones": MILESTONES, "milestone": MILESTONES.index(status) if status in MILESTONES else None,
        "lines": [
            {"id": li.id, "line_no": li.line_no, "description": li.description, "quantity": li.quantity, "unit": li.unit,
             "unit_price": li.unit_price, "line_total": li.line_total, "shipped": li.shipped,
             "returnable": returnable.get(li.id, 0)}
            for li in o.lines
        ],
        "shipments": [shipment_out(s) for s in o.shipments],
        "timeline": [{"at": e.created_at, "text": e.customer_text} for e in reversed(o.events) if e.customer_text],
        "documents": documents_for(db, o, customer=True),
        "returns": [return_out(r) for r in returns],
    }


# Public tracking and drivers

def tracking_view(o: Order) -> dict:
    """What anyone holding the tracking code sees: no prices, names, address or documents."""
    status = customer_status(o)
    return {
        "ref": o.ref, "tracking_code": o.tracking_code, "status_label": status,
        "milestones": MILESTONES, "milestone": MILESTONES.index(status) if status in MILESTONES else None,
        "promised_date": o.promised_date,
        "lines": [{"description": li.description, "quantity": li.quantity, "unit": li.unit} for li in o.lines],
        "shipments": [
            {k: v for k, v in shipment_out(s).items()
             if k in ("id", "ref", "carrier", "tracking_number", "status_label", "expected_date", "events")}
            for s in o.shipments
        ],
    }


def driver_view(s: Shipment, rfq: Rfq) -> dict:
    """What a driver needs for one delivery. Contact details go once the goods are delivered."""
    done = s.status == "delivered"
    return {
        "ref": s.ref, "order_ref": s.order.ref, "driver": s.driver_name, "status": s.status, "delivered": done,
        "received_by": s.received_by if done else "", "expected_date": s.expected_date,
        "address": "" if done else s.order.delivery_address, "contact_name": "" if done else rfq.contact_name,
        "contact_phone": None if done else rfq.contact_phone,
        "packages": [{"ref": p.ref, "weight_kg": p.weight_kg} for p in s.packages],
        "lines": [{"description": li.order_line.description, "quantity": li.quantity, "unit": li.order_line.unit}
                  for p in s.packages for li in p.lines],
        "events": [{"status": e.status, "occurred_at": e.occurred_at, "location": e.location} for e in reversed(s.tracking)],
    }


def conversation(title: str, status_label: str, messages, can_reply: bool) -> dict:
    return {
        "title": title, "status_label": status_label, "can_reply": can_reply,
        "messages": [{"id": m.id, "body": m.body, "from_customer": m.from_customer, "created_at": m.created_at,
                      "author": m.author_name if m.from_customer else "Upkip team"} for m in messages if not m.internal],
    }


# Tickets

TICKET_STATUS = {"following": "Nothing open", "open": "Open", "waiting_customer": "Waiting for you", "resolved": "Resolved"}


def ticket_row(t: Ticket) -> dict:
    return {
        "id": t.id, "ref": t.ref, "subject": t.subject, "category": t.category, "status": t.status,
        "status_label": TICKET_STATUS[t.status], "created_at": t.created_at, "updated_at": t.updated_at,
        "order": {"id": t.order.id, "ref": t.order.ref} if t.order else None,
    }


def ticket_detail(db: Session, t: Ticket) -> dict:
    return ticket_row(t) | {
        "resolution_summary": t.resolution_summary, "about": ticket_about(db, t),
        "messages": [
            {"id": m.id, "body": m.body, "from_customer": m.from_customer, "created_at": m.created_at,
             "channel": m.channel, "author": m.author_name if m.from_customer else "Upkip support"}
            for m in t.messages if not m.internal
        ],
        "documents": documents_for(db, t, customer=True),
    }


# Invoices

def invoice_row(i: Invoice) -> dict:
    return {
        "id": i.id, "ref": i.ref, "status": i.status, "currency": i.currency, "total": i.total,
        "due_date": i.due_date, "issued_at": i.issued_at, "paid_at": i.paid_at,
        "order": {"id": i.order.id, "ref": i.order.ref},
    }


def invoice_detail(i: Invoice) -> dict:
    paid = paid_amount(i)
    return invoice_row(i) | {
        "seller": seller(object_session(i), bank=True), "company_name": i.org.name, "paid_amount": paid, "outstanding": i.total - paid, "tax_note": INVOICE_TAX_NOTE,
        "po_number": i.order.po_number, "freight": i.order.freight_price,
        "payment_url": i.links[-1].url if i.links and i.status == "issued" and not paid else None,
        "lines": [
            {"line_no": li.line_no, "description": li.description, "quantity": li.quantity, "unit": li.unit,
             "unit_price": li.unit_price, "line_total": li.line_total}
            for li in i.order.lines
        ],
    }
