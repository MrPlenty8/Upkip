"""Fills in a quote before a person looks at it. Suggestions only: nothing is saved or sent here."""

from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.clock import now
from app.config import get_settings
from app.models.fulfillment import InventoryItem
from app.models.quoting import Quote, QuoteLine, QuoteVersion, SupplierRequest
from app.models.rfq import Rfq, RfqItem
from app.services import business

CENT = Decimal("0.01")
LINE_KEYS = ("description", "quantity", "unit", "unit_price", "unit_cost", "cost_currency", "fx_rate",
             "supplier_request_id", "inventory_item_id")


def _last_price(db: Session, item: RfqItem, currency: str) -> QuoteLine | None:
    """The newest price a customer was sent for an item with the same name."""
    return db.scalar(
        select(QuoteLine).join(QuoteVersion, QuoteVersion.id == QuoteLine.version_id)
        .where(func.lower(QuoteLine.description) == item.description.strip().lower(),
               QuoteVersion.approved_at.is_not(None), QuoteVersion.currency == currency)
        .order_by(QuoteVersion.approved_at.desc()).limit(1)
    )


def _in_stock(db: Session, item: RfqItem) -> InventoryItem | None:
    name = item.description.strip().lower()
    return db.scalar(
        select(InventoryItem).where(
            or_(func.lower(InventoryItem.name) == name, func.lower(InventoryItem.sku) == name),
            InventoryItem.on_hand - InventoryItem.reserved >= item.quantity).limit(1)
    )


def _line(db: Session, rfq: Rfq, item: RfqItem, offers: list[SupplierRequest], markup: Decimal) -> tuple[dict, str]:
    offer, offered = next(((o, li) for o in offers for li in o.lines if li.rfq_item_id == item.id), (None, None))
    last, stock = _last_price(db, item, rfq.currency), _in_stock(db, item)
    line = {"description": item.description, "quantity": item.quantity, "unit": item.unit, "unit_price": None,
            "unit_cost": None, "cost_currency": rfq.currency, "fx_rate": Decimal(1), "supplier_request_id": None,
            "inventory_item_id": stock.id if stock else None}
    if offered:
        line |= {"unit_cost": offered.unit_cost, "cost_currency": offer.currency, "supplier_request_id": offer.id}
        if offer.currency == rfq.currency:
            line["unit_price"] = (offered.unit_cost * (1 + markup / 100)).quantize(CENT, ROUND_HALF_UP)
        return line, "Offer plus your markup"
    if last:
        line |= {"unit_cost": last.unit_cost, "cost_currency": last.cost_currency, "fx_rate": last.fx_rate,
                 "unit_price": last.unit_price}
        return line, "Same price as last time"
    return line, "New item: enter your cost"


def draft_for(db: Session, rfq: Rfq) -> dict:
    p, today = business.profile(db), now().date()
    previous = db.scalar(select(QuoteVersion).join(Quote).where(Quote.rfq_id == rfq.id)
                         .order_by(QuoteVersion.version.desc()).limit(1))
    draft = {"currency": rfq.currency, "valid_until": today + timedelta(days=p.quote_valid_days), "markup_pct": p.markup_pct,
             "assumptions": p.quote_terms, "expected_delivery": None, "internal_notes": ""}
    if previous:  # a revision starts from what the customer already saw
        late = previous.expected_delivery is None or previous.expected_delivery < today
        return draft | {
            "fulfillment_mode": previous.fulfillment_mode, "currency": previous.currency,
            "assumptions": previous.assumptions, "internal_notes": previous.internal_notes,
            "expected_delivery": None if late else previous.expected_delivery,
            "freight_cost": previous.freight_cost, "freight_price": previous.freight_price,
            "lines": [{k: getattr(li, k) for k in LINE_KEYS} | {"source": f"From version {previous.version}"}
                      for li in previous.lines],
        }

    offers = list(db.scalars(select(SupplierRequest).where(
        SupplierRequest.rfq_id == rfq.id, SupplierRequest.status == "responded").order_by(SupplierRequest.created_at)))
    lines = []
    for item in rfq.items:
        line, source = _line(db, rfq, item, offers, p.markup_pct)
        lines.append(line | {"source": source})
    owned = all(li["inventory_item_id"] for li in lines)
    used = {li["supplier_request_id"] for li in lines} - {None}
    chosen = [] if owned else [o for o in offers if o.id in used]
    freight = sum((o.freight_cost or Decimal(0) for o in chosen if o.currency == rfq.currency), Decimal(0))
    usual = p.freight_price if rfq.currency == get_settings().currencies[0] else Decimal(0)
    if owned:
        for li in lines:
            li["supplier_request_id"] = None
    lead = [x.lead_time_days for o in chosen for x in o.lines if x.lead_time_days is not None]
    if p.delivery_days is not None or lead:
        draft["expected_delivery"] = today + timedelta(days=(p.delivery_days or 0) + max(lead, default=0))
    return draft | {"fulfillment_mode": "owned" if owned else "procure", "freight_cost": freight,
                    "freight_price": max(freight, usual), "lines": lines}
