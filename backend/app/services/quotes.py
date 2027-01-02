import hashlib
import json
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit, jobs
from app.clock import now
from app.config import get_settings
from app.context import Principal
from app.errors import Conflict, Invalid
from app.models.core import AccessLink
from app.models.fulfillment import InventoryItem, Order
from app.models.quoting import Quote, QuoteDecision, QuoteLine, QuoteVersion, SupplierRequest
from app.models.rfq import Rfq
from app.refs import next_ref
from app.schemas import Currency, Input, OptText
from app.security import create_link
from app.services import fulfillment
from app.services.notify import notify
from app.services.privacy import check_customer_text
from app.services.rfqs import Quantity, contact

CENT = Decimal("0.01")
Amount = Annotated[Decimal, Field(ge=0, le=Decimal("99999999"), decimal_places=4)]
CashAmount = Annotated[Decimal, Field(ge=0, le=Decimal("99999999"), decimal_places=2)]


def cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, ROUND_HALF_UP)


class LineIn(Input):
    description: str = Field(min_length=2, max_length=500)
    quantity: Quantity
    unit: str = Field("each", min_length=1, max_length=40)
    unit_price: Amount
    unit_cost: Amount
    cost_currency: Currency
    fx_rate: Annotated[Decimal, Field(gt=0, le=Decimal("1000000"))] = Decimal(1)
    supplier_request_id: UUID | None = None
    inventory_item_id: UUID | None = None


class VersionIn(Input):
    fulfillment_mode: Literal["owned", "procure"]
    currency: Currency
    valid_until: date
    expected_delivery: date | None = None
    assumptions: OptText = ""
    internal_notes: OptText = ""
    freight_cost: CashAmount = Decimal(0)
    freight_price: CashAmount = Decimal(0)
    lines: list[LineIn] = Field(min_length=1, max_length=100)


def end_of_day(day: date) -> datetime:
    return datetime.combine(day + timedelta(days=1), time(0), ZoneInfo(get_settings().business_timezone))


def quote_for(db: Session, rfq: Rfq) -> Quote:
    if rfq.org_id is None:
        raise Conflict("Link this request to a customer before quoting.")
    if rfq.status not in ("new", "sourcing", "info_needed", "quoted"):
        raise Conflict("This request is closed.")
    quote = db.scalar(select(Quote).where(Quote.rfq_id == rfq.id).with_for_update())
    if quote is None:
        quote = Quote(ref=next_ref(db, "QUO"), rfq_id=rfq.id, org_id=rfq.org_id)
        db.add(quote)
        db.flush()
    return quote


def _apply(db: Session, version: QuoteVersion, data: VersionIn, quote: Quote) -> None:
    errors = {}
    if data.valid_until < now().date():
        errors["valid_until"] = "Choose a date that is not in the past."
    lines = []
    cost = data.freight_cost
    for i, line in enumerate(data.lines):
        if line.cost_currency == data.currency and line.fx_rate != 1:
            errors[f"lines.{i}.fx_rate"] = "Must be 1 when cost and quote use the same currency."
        if line.cost_currency != data.currency and line.fx_rate == 1:
            errors[f"lines.{i}.fx_rate"] = f"Enter how many {data.currency} one {line.cost_currency} costs."
        if data.fulfillment_mode == "owned" and (
            line.inventory_item_id is None or db.get(InventoryItem, line.inventory_item_id) is None
        ):
            errors[f"lines.{i}.inventory_item_id"] = "Choose a stock item."
        if data.fulfillment_mode == "procure":
            line.inventory_item_id = None
        if line.supplier_request_id:
            source = db.get(SupplierRequest, line.supplier_request_id)
            if source is None or source.rfq_id != quote.rfq_id or source.status != "responded":
                errors[f"lines.{i}.supplier_request_id"] = "Choose an offer received for this request."
        cost += line.quantity * line.unit_cost * line.fx_rate
        lines.append(QuoteLine(line_no=i + 1, line_total=cents(line.quantity * line.unit_price), **line.model_dump()))
    if errors:
        raise Invalid("Check the highlighted fields.", fields=errors)
    for key, value in data.model_dump(exclude={"lines"}).items():
        setattr(version, key, value)
    version.lines.clear()
    db.flush()
    version.lines.extend(lines)
    version.total = cents(sum((li.line_total for li in lines), data.freight_price))
    version.total_cost = cents(cost)
    version.margin_pct = (
        max(cents((version.total - version.total_cost) / version.total * 100), Decimal("-999999"))
        if version.total else Decimal(0)
    )


def create_version(db: Session, me: Principal, rfq: Rfq, data: VersionIn) -> QuoteVersion:
    quote = quote_for(db, rfq)
    if any(v.status in ("draft", "pending_approval") for v in quote.versions):
        raise Conflict("Finish the version already in progress first.")
    version = QuoteVersion(version=len(quote.versions) + 1, created_by_id=me.user.id,
                           freight_cost=0, freight_price=0, total=0, total_cost=0, margin_pct=0,
                           currency=data.currency, valid_until=data.valid_until, assumptions="", internal_notes="",
                           fulfillment_mode=data.fulfillment_mode)
    quote.versions.append(version)
    db.flush()
    _apply(db, version, data, quote)
    if rfq.status == "new":
        rfq.status = "sourcing"
    audit.record(db, me, "quote.version_created", version, org_id=quote.org_id, ref=quote.ref, version=version.version,
                 total=version.total, margin_pct=version.margin_pct)
    return version


def _lock(db: Session, version: QuoteVersion) -> Quote:
    """Serialize every state change of one quote."""
    quote = db.scalar(select(Quote).where(Quote.id == version.quote_id).with_for_update())
    db.refresh(version)
    return quote


def update_version(db: Session, me: Principal, version: QuoteVersion, data: VersionIn) -> None:
    quote = _lock(db, version)
    if version.status != "draft":
        raise Conflict("Only a draft can be edited. Create a new version instead.")
    _apply(db, version, data, quote)
    audit.record(db, me, "quote.version_changed", version, org_id=quote.org_id, total=version.total,
                 margin_pct=version.margin_pct)


def approval_reasons(version: QuoteVersion) -> list[str]:
    s = get_settings()
    limit = {"ZAR": s.high_value_zar, "USD": s.high_value_usd}.get(version.currency, Decimal(0))
    reasons = []
    if version.margin_pct < s.margin_floor_pct:
        reasons.append(f"Margin {version.margin_pct}% is below {s.margin_floor_pct}%")
    if version.total > limit:
        reasons.append(f"Total is above {version.currency} {limit}")
    return reasons


def send_now(db: Session, me: Principal, version: QuoteVersion) -> None:
    """Submit and send in one step. A low margin or a high total still waits for someone to look twice."""
    submit(db, me, version, alert=False)
    if version.approval_reasons or not me.can("quote.approve"):
        _ask_for_approval(db, version)
    else:
        approve_and_send(db, me, version, "")


def _ask_for_approval(db: Session, version: QuoteVersion) -> None:
    jobs.alert(db, "quote_approval", f"Approve quote {version.quote.ref} v{version.version}", version, owner_role="admin",
               dedupe=now().isoformat())


def submit(db: Session, me: Principal, version: QuoteVersion, *, alert: bool = True) -> None:
    quote = _lock(db, version)
    if version.status != "draft":
        raise Conflict("Only a draft can be submitted.")
    if version.valid_until < now().date():
        raise Invalid("The quote has already expired. Change its validity date.", fields={"valid_until": "In the past."})
    check_customer_text(db, version.assumptions, *(li.description for li in version.lines))
    version.approval_reasons = approval_reasons(version)
    version.needs_exception_approval = bool(version.approval_reasons)
    version.status, version.submitted_by_id, version.review_note = "pending_approval", me.user.id, None
    audit.record(db, me, "quote.submitted", version, org_id=quote.org_id, reasons=version.approval_reasons)
    if alert:
        _ask_for_approval(db, version)


def _check_approver(me: Principal, version: QuoteVersion) -> None:
    if version.status != "pending_approval":
        raise Conflict("This version is not waiting for approval.")


def approve_and_send(db: Session, me: Principal, version: QuoteVersion, note: str) -> None:
    quote = _lock(db, version)
    _check_approver(me, version)
    if quote.rfq.status not in ("new", "sourcing", "info_needed", "quoted"):
        raise Conflict("The request behind this quote is closed.")
    if version.valid_until < now().date():
        raise Conflict("The validity date has passed. Reject this version so it can be corrected.")
    for other in quote.versions:
        if other.status in ("sent", "revision_requested"):
            other.status = "superseded"
            _revoke_link(db, other)
    version.status, version.approved_by_id, version.approved_at = "sent", me.user.id, now()
    version.review_note = note or None
    link = create_link(db, "quote", version.id, end_of_day(version.valid_until) - now())
    version.link_id = link.id
    quote.rfq.status, quote.rfq.resume_status = "quoted", None
    audit.record(db, me, "quote.approved_and_sent", version, org_id=quote.org_id, total=version.total,
                 margin_pct=version.margin_pct, exception=version.needs_exception_approval)
    notify(db, "quote_ready", contact(quote.rfq), version, org_id=quote.org_id, link=link, ref=quote.ref,
           valid_until=version.valid_until.isoformat())


def reject(db: Session, me: Principal, version: QuoteVersion, note: str) -> None:
    quote = _lock(db, version)
    _check_approver(me, version)
    version.status, version.review_note = "draft", note
    audit.record(db, me, "quote.rejected", version, org_id=quote.org_id, note=note)
    jobs.alert(db, "quote_rejected", f"Quote {quote.ref} v{version.version} needs changes", version,
               owner_role="admin", assignee_id=version.submitted_by_id, dedupe=now().isoformat())


def _revoke_link(db: Session, version: QuoteVersion) -> None:
    if version.link_id:
        db.get(AccessLink, version.link_id).revoked_at = now()


class Decision(Input):
    po_number: str = Field("", max_length=100)
    comment: OptText = ""


def order_for(db: Session, version: QuoteVersion) -> Order | None:
    return db.scalar(select(Order).where(Order.quote_version_id == version.id))


def _decidable(version: QuoteVersion) -> None:
    if version.status == "expired" or version.status == "sent" and end_of_day(version.valid_until) <= now():
        raise Conflict("This quote has expired. Ask us for an updated one.", code="quote_expired")
    if version.status != "sent":
        raise Conflict("This quote can no longer be changed.")


def _decide(db, version, decision, *, name, email, user_id, via, ip, data: Decision) -> QuoteDecision:
    row = QuoteDecision(version_id=version.id, decision=decision, name=name, email=email, user_id=user_id, via=via,
                        ip=ip, po_number=data.po_number, comment=data.comment)
    db.add(row)
    return row


def accept(db: Session, version: QuoteVersion, data: Decision, *, actor: Principal | str, **who) -> Order:
    """Accept a quote and create its order in one transaction. Repeating returns the same order."""
    quote = _lock(db, version)
    if version.status == "accepted":
        return order_for(db, version)
    _decidable(version)
    _decide(db, version, "accepted", data=data, **who)
    for other in quote.versions:
        if other.id != version.id and other.status in ("draft", "pending_approval"):
            other.status = "superseded"
    quote.rfq.status = "won"
    snapshot = {
        "ref": quote.ref, "version": version.version, "currency": version.currency, "total": str(version.total),
        "freight": str(version.freight_price), "terms": version.assumptions, "po_number": data.po_number,
        "lines": [[li.description, str(li.quantity), li.unit, str(li.unit_price), str(li.line_total)] for li in version.lines],
    }
    version.status, version.frozen_at, version.snapshot = "accepted", now(), snapshot
    version.snapshot_hash = hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()
    db.flush()
    order = fulfillment.create_order(db, quote, version, data.po_number, actor)
    audit.record(db, actor, "quote.accepted", version, org_id=quote.org_id, order=order.ref, via=who["via"], by=who["email"],
                 snapshot=version.snapshot_hash)
    jobs.alert(db, "quote_accepted", f"{quote.ref} accepted; {order.ref} created", order, owner_role="admin")
    notify(db, "quote_accepted", contact(quote.rfq), version, org_id=quote.org_id, ref=quote.ref, order_ref=order.ref,
           path=fulfillment.customer_path(db, order))
    return order


def refuse(db: Session, version: QuoteVersion, decision: str, data: Decision, *, actor: Principal | str, **who) -> None:
    quote = _lock(db, version)
    if version.status == decision:
        return
    _decidable(version)
    if decision == "revision_requested" and not data.comment:
        raise Invalid("Tell us what to change.", fields={"comment": "Required."})
    _decide(db, version, decision, data=data, **who)
    version.status = decision
    quote.rfq.status = "lost" if decision == "declined" else "sourcing"
    audit.record(db, actor, f"quote.{decision}", version, org_id=quote.org_id, via=who["via"], by=who["email"])
    what = "declined" if decision == "declined" else "needs a revision"
    jobs.alert(db, f"quote_{decision}", f"Quote {quote.ref} {what}", version, owner_role="admin",
               assignee_id=quote.rfq.owner_id)
