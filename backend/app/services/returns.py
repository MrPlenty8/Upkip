from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import audit, jobs
from app.context import Principal
from app.errors import Conflict, Invalid
from app.models.core import User
from app.models.fulfillment import Order
from app.models.support import ReturnLine, ReturnRequest
from app.refs import next_ref
from app.services import automation, fulfillment
from app.services.notify import Contact, notify
from app.services.privacy import check_customer_text


def returnable(db: Session, order: Order) -> dict[UUID, Decimal]:
    """Quantity per line that shipped and is not already in a live return."""
    if order.status not in ("delivered", "closed"):
        return {}
    used = dict(db.execute(
        select(ReturnLine.order_line_id, func.sum(ReturnLine.quantity)).join(ReturnRequest)
        .where(ReturnRequest.order_id == order.id, ReturnRequest.status != "rejected").group_by(ReturnLine.order_line_id)
    ).all())
    return {li.id: li.shipped - used.get(li.id, Decimal(0)) for li in order.lines}


def request(db: Session, me: Principal, order: Order, reason: str, lines: list[tuple[UUID, Decimal]]) -> ReturnRequest:
    available = returnable(db, order)
    if not available:
        raise Conflict("Returns open once the order is delivered.")
    if len({i for i, _ in lines}) != len(lines):
        raise Invalid("List each item once.")
    for line_id, quantity in lines:
        if line_id not in available:
            raise Invalid("Choose an item from this order.")
        if quantity > available[line_id]:
            raise Invalid(f"You can return at most {available[line_id].normalize():f} of that item.")
    row = ReturnRequest(ref=next_ref(db, "RMA"), org_id=order.org_id, order_id=order.id, requested_by_id=me.user.id,
                        reason=reason, lines=[ReturnLine(order_line_id=i, quantity=q) for i, q in lines])
    db.add(row)
    audit.record(db, me, "return.requested", row, ref=row.ref, order=order.ref)
    jobs.alert(db, "return_new", f"Return {row.ref} for {order.ref}", row, owner_role="admin")
    return row


def _expect(row: ReturnRequest, *statuses: str) -> None:
    if row.status not in statuses:
        raise Conflict(f"This return is {row.status}.")


def _tell(db: Session, row: ReturnRequest, event: str) -> None:
    contact = Contact.of(db.get(User, row.requested_by_id)) if row.requested_by_id else fulfillment.contact_for(db, row.order)
    path = {} if event == "return_received" else {"path": f"/portal/orders/{row.order_id}"}
    notify(db, event, contact, row, org_id=row.org_id, ref=row.ref, **path)


def decide(db: Session, me: Principal, row: ReturnRequest, approve: bool, note: str) -> None:
    _expect(row, "requested")
    check_customer_text(db, note)
    row.status, row.customer_note = "approved" if approve else "rejected", note
    audit.record(db, me, f"return.{row.status}", row)
    if approve:
        fulfillment.ensure_task(db, row.order, "inspect_return", subject_id=row.id)
    _tell(db, row, f"return_{row.status}")


def receive(db: Session, me: Principal, row: ReturnRequest) -> None:
    _expect(row, "approved")
    row.status = "received"
    audit.record(db, me, "return.received", row)
    _tell(db, row, "return_received")


def inspect(db: Session, me: Principal, row: ReturnRequest, dispositions: dict[UUID, str], note: str) -> None:
    _expect(row, "received")
    if set(dispositions) != {li.id for li in row.lines}:
        raise Invalid("Choose what happens to every returned item.")
    items = fulfillment.lock_items(db, [li.order_line.inventory_item_id for li in row.lines])
    for line in row.lines:
        line.disposition = dispositions[line.id]
        if line.disposition == "restock":
            item = items[line.order_line.inventory_item_id]
            item.on_hand += line.quantity
            fulfillment.move(db, item, "return", line.quantity, me, line=line.order_line, reason=row.ref)
    row.status, row.inspection_note = "inspected", note
    automation.stock_increased(db, items)
    fulfillment.finish_task(db, row.order, "inspect_return", me, subject_id=row.id)
    audit.record(db, me, "return.inspected", row, dispositions=list(dispositions.values()))
    jobs.alert(db, "return_inspected", f"Decide the outcome of {row.ref}", row, owner_role="admin")


def resolve(db: Session, me: Principal, row: ReturnRequest, resolution: str, note: str) -> None:
    _expect(row, "inspected")
    check_customer_text(db, note)
    row.status, row.resolution, row.customer_note = "resolved", resolution, note
    audit.record(db, me, "return.resolved", row, resolution=resolution)
    if resolution in ("refund", "credit"):
        jobs.alert(db, "refund_due", f"{resolution.capitalize()} due for {row.ref}", row, owner_role="admin", severity="high")
    elif resolution == "replacement":
        jobs.alert(db, "replacement_due", f"Send a replacement for {row.ref}", row, owner_role="admin", severity="high")
    _tell(db, row, "return_resolved")
    automation.queue(db, "close_order", row.order_id)
