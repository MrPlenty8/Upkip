"""Orders from acceptance to delivery.

Every change locks the order row first, then stock rows in id order, so work on one
order is serialized and two orders cannot deadlock over the same stock.
"""

from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit, jobs
from app.clock import add_business_minutes, now
from app.context import Principal
from app.errors import Conflict, Invalid, NotFound
from app.models.core import User
from app.models.fulfillment import (
    ExceptionCase,
    InventoryItem,
    Order,
    OrderEvent,
    OrderLine,
    Package,
    PackageLine,
    PurchaseOrder,
    PurchaseOrderLine,
    Shipment,
    StockMovement,
    Task,
    TrackingEvent,
)
from app.models.quoting import Quote, QuoteVersion, Supplier
from app.refs import next_ref
from app.services import automation, business, exceptions
from app.services.customers import has_login
from app.services.notify import Contact, notify
from app.services.templates import variables

ACTIVE = ("open", "blocked")
# kind: (role, business minutes allowed, what to do)
TASKS = {
    "procure": ("admin", 480, "Place supplier purchase orders"),
    "receive": ("admin", 2700, "Receive goods from the supplier"),
    "pick": ("admin", 240, "Pick the items"),
    "pack": ("admin", 240, "Pack into packages"),
    "quality": ("admin", 120, "Check each package"),
    "dispatch": ("admin", 240, "Dispatch the packages"),
    "inspect_return": ("admin", 480, "Inspect the returned goods"),
}


def name_of(actor: Principal | str) -> str:
    return actor if isinstance(actor, str) else actor.user.name


def lock_order(db: Session, order_id: UUID) -> Order:
    order = db.get(Order, order_id, with_for_update=True, populate_existing=True)
    if order is None:
        raise NotFound("Order")
    db.expire(order, ["lines", "packages", "shipments"])
    return order


def _must_be_open(order: Order) -> None:
    if order.status != "open":
        raise Conflict(f"This order is {order.status}.")


def contact_for(db: Session, order: Order) -> Contact:
    from app.models.rfq import Rfq
    from app.services.rfqs import contact

    rfq = db.get(Rfq, order.rfq_id)
    # Prefer the person's current details when they have an account.
    user = db.scalar(select(User).where(User.email == rfq.contact_email))
    return Contact.of(user) if user else contact(rfq)


def customer_path(db: Session, order: Order) -> str:
    """Where this customer follows the order: the portal, or the public tracking page without a login."""
    if has_login(db, order.org_id, contact_for(db, order).email):
        return f"/portal/orders/{order.id}"
    return f"/t/{order.tracking_code}"


def tell_customer(db: Session, order: Order, event: str, dedupe: str = "", **values) -> None:
    if "link" in variables(event):
        values["path"] = customer_path(db, order)
    notify(db, event, contact_for(db, order), order, org_id=order.org_id, dedupe=dedupe, ref=order.ref, **values)


def add_event(db: Session, order: Order, text: str, actor: Principal | str, customer_text: str | None = None) -> None:
    db.add(OrderEvent(order_id=order.id, text=text, customer_text=customer_text, actor=name_of(actor)))


# Tasks

def ensure_task(db: Session, order: Order, kind: str, *, due_at: datetime | None = None, subject_id=None) -> Task:
    task = active_task(db, order, kind, subject_id)
    if task:
        if task.status == "blocked":
            task.status, task.note = "open", ""
        return task
    role, minutes, _ = TASKS[kind]
    task = Task(order_id=order.id, kind=kind, owner_role=role, subject_id=subject_id,
                due_at=due_at or add_business_minutes(now(), minutes))
    db.add(task)
    db.flush()
    return task


def active_task(db: Session, order: Order, kind: str, subject_id=None) -> Task | None:
    return db.scalar(
        select(Task).where(Task.order_id == order.id, Task.kind == kind, Task.status.in_(ACTIVE),
                           Task.subject_id.is_(None) if subject_id is None else Task.subject_id == subject_id)
    )


def finish_task(db: Session, order: Order, kind: str, actor: Principal | str, subject_id=None) -> None:
    task = active_task(db, order, kind, subject_id)
    if task:
        task.status, task.note = "done", ""
        audit.record(db, actor, "task.done", task, org_id=order.org_id, kind=kind, order=order.ref)


def block_task(db: Session, order: Order, kind: str, note: str) -> None:
    task = ensure_task(db, order, kind)
    task.status, task.note = "blocked", note


# Order creation

def create_order(db: Session, quote: Quote, version: QuoteVersion, po_number: str, actor: Principal | str) -> Order:
    from app.services import tickets  # tickets depend on orders
    from app.services.rfqs import place

    rfq = quote.rfq
    order = Order(
        ref=next_ref(db, "ORD"), org_id=quote.org_id, rfq_id=rfq.id, quote_version_id=version.id,
        fulfillment_mode=version.fulfillment_mode, currency=version.currency, freight_price=version.freight_price,
        total=version.total, po_number=po_number, promised_date=version.expected_delivery, priority=rfq.priority,
        delivery_address=rfq.delivery_address or place(rfq.destination_city, rfq.destination_country),
        owner_id=rfq.owner_id,
        lines=[
            OrderLine(line_no=li.line_no, description=li.description, quantity=li.quantity, unit=li.unit,
                      unit_price=li.unit_price, line_total=li.line_total, supplier_request_id=li.supplier_request_id,
                      inventory_item_id=li.inventory_item_id)
            for li in version.lines
        ],
    )
    db.add(order)
    db.flush()
    add_event(db, order, f"Created from {quote.ref} v{version.version}", actor, "Quote approved and order created")
    audit.record(db, actor, "order.created", order, ref=order.ref, quote=quote.ref, version=version.version)
    tickets.order_ticket(db, order)
    if business.profile(db).invoice_when == "accepted":
        automation.queue(db, "draft_invoice", order.id, once=True)
    if order.fulfillment_mode == "owned":
        reserve(db, order, actor)
    else:
        ensure_task(db, order, "procure")
        automation.queue(db, "draft_purchase_orders", order.id, once=True)
    return order


# Stock

def lock_items(db: Session, ids) -> dict[UUID, InventoryItem]:
    rows = db.scalars(
        select(InventoryItem).where(InventoryItem.id.in_(set(ids))).order_by(InventoryItem.id)
        .with_for_update().execution_options(populate_existing=True)
    )
    return {i.id: i for i in rows}


def move(db: Session, item: InventoryItem, kind: str, quantity: Decimal, actor, *, line=None, reason="", key=None) -> None:
    db.add(StockMovement(item_id=item.id, kind=kind, quantity=quantity, order_line_id=line.id if line else None,
                         reason=reason, actor=name_of(actor), request_key=key))


def reserve(db: Session, order: Order, actor: Principal | str) -> bool:
    """Reserve whatever is missing. A line is reserved in full or not at all."""
    _must_be_open(order)
    waiting = [li for li in order.lines if li.reserved + li.shipped < li.quantity]
    items = lock_items(db, [li.inventory_item_id for li in waiting if li.inventory_item_id])
    short = []
    for line in waiting:
        need = line.quantity - line.shipped - line.reserved
        item = items.get(line.inventory_item_id)
        if item is None or item.on_hand - item.reserved < need:
            short.append(line)
            continue
        item.reserved += need
        line.reserved += need
        move(db, item, "reserve", need, actor, line=line)
    db.flush()
    if short and order.fulfillment_mode == "owned":
        names = ", ".join(f"line {li.line_no} ({li.description[:60]})" for li in short)
        block_task(db, order, "pick", "Waiting for stock")
        exceptions.open_exception(db, "stockout", f"Not enough stock for {names}.", order=order, actor=actor,
                                  dedupe=f"stockout:{order.id}")
    if not short:
        ensure_task(db, order, "pick")
        add_event(db, order, "All items reserved", actor)
        shortage = db.scalar(select(ExceptionCase).where(
            ExceptionCase.dedupe_key == f"stockout:{order.id}", ExceptionCase.status == "open"))
        if shortage:
            exceptions.resolve(db, actor, shortage, "Stock is now reserved.")
    return not short


def release_line(db: Session, me: Principal, order: Order, line: OrderLine, reason: str) -> None:
    """Give back stock that is reserved but not picked."""
    _must_be_open(order)
    free = line.reserved - (line.picked - line.shipped)
    if free <= 0 or line.inventory_item_id is None:
        raise Conflict("There is no unpicked stock reserved for this line.")
    item = lock_items(db, [line.inventory_item_id])[line.inventory_item_id]
    item.reserved -= free
    line.reserved -= free
    move(db, item, "release", free, me, line=line, reason=reason)
    block_task(db, order, "pick", "Waiting for stock")
    audit.record(db, me, "stock.released", item, order=order.ref, quantity=free, reason=reason)
    automation.stock_increased(db, [item.id], exclude=order.id)


def adjust_stock(db: Session, me: Principal, item_id: UUID, delta: Decimal, reason: str, key: str | None) -> InventoryItem:
    item = lock_items(db, [item_id]).get(item_id)
    if item is None:
        raise NotFound("Stock item")
    if key and db.scalar(select(StockMovement.id).where(StockMovement.request_key == key)):
        return item
    if item.on_hand + delta < item.reserved:
        raise Conflict(f"{item.reserved.normalize():f} {item.unit} are reserved for orders. Release them first.")
    item.on_hand += delta
    move(db, item, "adjustment", delta, me, reason=reason, key=key)
    audit.record(db, me, "stock.adjusted", item, sku=item.sku, delta=delta, on_hand=item.on_hand, reason=reason)
    if delta > 0:
        automation.stock_increased(db, [item.id])
    return item


# Procurement

def _order_line(order: Order, line_id: UUID) -> OrderLine:
    line = next((li for li in order.lines if li.id == line_id), None)
    if line is None:
        raise Invalid("A line does not belong to this order.")
    return line


def covered(db: Session, order: Order, statuses: tuple[str, ...]) -> dict[UUID, Decimal]:
    totals: dict[UUID, Decimal] = defaultdict(Decimal)
    rows = db.scalars(
        select(PurchaseOrderLine).join(PurchaseOrder)
        .where(PurchaseOrder.order_id == order.id, PurchaseOrder.status.in_(statuses))
    )
    for row in rows:
        totals[row.order_line_id] += row.quantity
    return totals


def create_purchase_order(
    db: Session, me: Principal, order: Order, supplier: Supplier, currency: str, expected: date,
    lines: list[tuple[UUID, Decimal, Decimal]],
) -> PurchaseOrder:
    _must_be_open(order)
    if order.fulfillment_mode != "procure":
        raise Conflict("This order is filled from our own stock.")
    if not supplier.is_active:
        raise Conflict("This supplier is inactive.")
    bought = covered(db, order, ("draft", "sent", "received"))
    po = PurchaseOrder(ref=next_ref(db, "PO"), order_id=order.id, supplier_id=supplier.id, currency=currency,
                       expected_date=expected)
    for line_id, quantity, unit_cost in lines:
        line = _order_line(order, line_id)
        bought[line.id] += quantity
        if bought[line.id] > line.quantity:
            raise Invalid(f"Line {line.line_no} would be bought in excess of the {line.quantity.normalize():f} ordered.")
        po.lines.append(PurchaseOrderLine(order_line_id=line.id, quantity=quantity, unit_cost=unit_cost))
    db.add(po)
    audit.record(db, me, "purchase_order.created", po, org_id=order.org_id, order=order.ref, supplier=supplier.name)
    return po


def send_purchase_order(db: Session, me: Principal, order: Order, po: PurchaseOrder) -> None:
    _must_be_open(order)
    if po.status != "draft":
        raise Conflict("This purchase order was already sent.")
    po.status = "sent"
    db.flush()
    items = "\n".join(f"- {li.quantity.normalize():f} {li.order_line.unit}: {li.order_line.description}" for li in po.lines)
    notify(db, "supplier_po", Contact(po.supplier.contact_name or po.supplier.name, po.supplier.email), po, ref=po.ref,
           expected=po.expected_date.isoformat(), items=items)
    audit.record(db, me, "purchase_order.sent", po, org_id=order.org_id, order=order.ref)
    bought = covered(db, order, ("sent", "received"))
    ensure_task(db, order, "receive", due_at=datetime.combine(po.expected_date, now().timetz()))
    if all(bought[li.id] >= li.quantity for li in order.lines):
        finish_task(db, order, "procure", me)
        add_event(db, order, "All items ordered from suppliers", me, "Your items are on order")


def cancel_purchase_order(db: Session, me: Principal, order: Order, po: PurchaseOrder, reason: str) -> None:
    if po.status not in ("draft", "sent") or any(li.received for li in po.lines):
        raise Conflict("Goods were already received on this purchase order.")
    po.status = "cancelled"
    audit.record(db, me, "purchase_order.cancelled", po, org_id=order.org_id, reason=reason)
    if order.status == "open":
        ensure_task(db, order, "procure")


def receive(db: Session, me: Principal, order: Order, po: PurchaseOrder, lines: list[tuple[UUID, Decimal]], key: str) -> None:
    _must_be_open(order)
    if db.scalar(select(StockMovement.id).where(StockMovement.request_key.startswith(f"{key}:", autoescape=True))):
        return
    if po.status != "sent":
        raise Conflict("Only a sent purchase order can be received.")
    by_id = {li.id: li for li in po.lines}
    for line_id, quantity in lines:
        po_line = by_id.get(line_id)
        if po_line is None:
            raise Invalid("A line does not belong to this purchase order.")
        if po_line.received + quantity > po_line.quantity:
            raise Invalid(f"Only {(po_line.quantity - po_line.received).normalize():f} are still expected on that line.")
        line = _order_line(order, po_line.order_line_id)
        if line.inventory_item_id is None:
            item = InventoryItem(sku=f"{order.ref}-{line.line_no}", name=line.description, unit=line.unit,
                                 on_hand=Decimal(0), reserved=Decimal(0))
            db.add(item)
            db.flush()
            line.inventory_item_id = item.id
        item = lock_items(db, [line.inventory_item_id])[line.inventory_item_id]
        po_line.received += quantity
        item.on_hand += quantity
        item.reserved += quantity
        line.reserved += quantity
        move(db, item, "receipt", quantity, me, line=line, reason=po.ref, key=f"{key}:{line_id}")
    if all(li.received == li.quantity for li in po.lines):
        po.status = "received"
    audit.record(db, me, "purchase_order.received", po, org_id=order.org_id, lines=[[i, q] for i, q in lines])
    db.flush()
    if all(li.reserved + li.shipped >= li.quantity for li in order.lines):
        finish_task(db, order, "receive", me)
        ensure_task(db, order, "pick")
        add_event(db, order, "All goods received", me, "Your items arrived at our warehouse")


# Pick, pack, check

def pick(db: Session, me: Principal, order: Order, counts: list[tuple[UUID, Decimal]], note: str) -> None:
    """Record the total picked so far per line. Sending the same totals again changes nothing."""
    _must_be_open(order)
    for line_id, total in counts:
        line = _order_line(order, line_id)
        if total < line.packed:
            raise Invalid(f"Line {line.line_no}: {line.packed.normalize():f} are already packed.")
        if total > line.reserved + line.shipped:
            raise Invalid(f"Line {line.line_no}: only {(line.reserved + line.shipped).normalize():f} are reserved.")
        line.picked = total
    db.flush()
    short = [li for li in order.lines if li.picked < li.quantity]
    audit.record(db, me, "order.picked", order, counts=[[i, q] for i, q in counts], short=len(short))
    if any(li.picked > li.packed for li in order.lines):
        ensure_task(db, order, "pack")
    if short:
        detail = ", ".join(f"line {li.line_no}: {li.picked.normalize():f} of {li.quantity.normalize():f}" for li in short)
        block_task(db, order, "pick", "Short pick: recount needed")
        exceptions.open_exception(db, "short_pick", f"Short pick, {detail}. {note}".strip(), order=order, actor=me,
                                  dedupe=f"short:{order.id}:{detail}")
        add_event(db, order, f"Short pick: {detail}", me)
    else:
        finish_task(db, order, "pick", me)
        add_event(db, order, "Picking complete", me, "Items picked")


def pack(db: Session, me: Principal, order: Order, dimensions: dict, lines: list[tuple[UUID, Decimal]]) -> Package:
    _must_be_open(order)
    package = Package(ref=next_ref(db, "PKG"), order_id=order.id, packed_by=me.user.name, **dimensions)
    for line_id, quantity in lines:
        line = _order_line(order, line_id)
        if line.packed + quantity > line.picked:
            raise Invalid(f"Line {line.line_no}: only {(line.picked - line.packed).normalize():f} picked and not yet packed.")
        line.packed += quantity
        package.lines.append(PackageLine(order_line_id=line.id, quantity=quantity))
    db.add(package)
    db.flush()
    ensure_task(db, order, "quality")
    if all(li.packed == li.quantity for li in order.lines):
        finish_task(db, order, "pack", me)
    audit.record(db, me, "package.packed", package, org_id=order.org_id, order=order.ref, ref=package.ref)
    add_event(db, order, f"{package.ref} packed", me)
    return package


def check_quality(db: Session, me: Principal, order: Order, package: Package, problem: str | None, note: str) -> None:
    _must_be_open(order)
    if package.status != "packed":
        raise Conflict("This package was already checked.")
    package.checked_by, package.quality_note = me.user.name, note
    package.status = "failed" if problem else "passed"
    audit.record(db, me, "package.checked", package, org_id=order.org_id, passed=not problem, note=note)
    db.flush()
    db.refresh(order, ["packages"])
    if problem:
        block_task(db, order, "quality", f"{package.ref} failed its check")
        exceptions.open_exception(db, problem, f"{package.ref} failed its quality check. {note}".strip(), order=order,
                                  actor=me, dedupe=f"quality:{package.id}")
        add_event(db, order, f"{package.ref} failed its quality check", me)
        return
    ensure_task(db, order, "dispatch")
    live = [p for p in order.packages if p.status != "voided"]
    if all(p.status in ("passed", "shipped") for p in live) and all(li.packed == li.quantity for li in order.lines):
        finish_task(db, order, "quality", me)
        add_event(db, order, "All packages checked", me, "Packed and checked")
        if not order.packed_notified:
            order.packed_notified = True
            tell_customer(db, order, "order_packed")


def void_package(db: Session, me: Principal, order: Order, package: Package, reason: str) -> None:
    """Undo a package that has not shipped. Its items go back to picked."""
    _must_be_open(order)
    if package.status in ("shipped", "voided"):
        raise Conflict(f"This package is already {package.status}.")
    package.status = "voided"
    for pl in package.lines:
        _order_line(order, pl.order_line_id).packed -= pl.quantity
    ensure_task(db, order, "pack")
    db.flush()
    db.refresh(order, ["packages"])
    unchecked = [p for p in order.packages if p.status in ("packed", "failed")]
    task = active_task(db, order, "quality")
    if task and not unchecked:
        task.status, task.note = "blocked", "Waiting for the repacked goods"
    elif task and not any(p.status == "failed" for p in unchecked):
        task.status, task.note = "open", ""
    audit.record(db, me, "package.voided", package, org_id=order.org_id, reason=reason)
    add_event(db, order, f"{package.ref} voided: {reason}", me)


# Dispatch and tracking

def dispatch(
    db: Session, me: Principal, order: Order, package_ids: list[UUID], carrier: str, tracking_number: str | None,
    expected: date | None, driver: tuple[str, str | None] | None = None,
) -> Shipment:
    """`driver` is our own driver's name and phone. Their shipment needs no courier number, so it gets one from us."""
    from app.services import drivers

    _must_be_open(order)
    packages = [p for p in order.packages if p.id in set(package_ids)]
    if len(packages) != len(set(package_ids)) or any(p.status != "passed" for p in packages):
        raise Conflict("Only packages of this order that passed the quality check can be dispatched.")
    t = now()
    if driver and not tracking_number:
        earlier = len(order.shipments)
        tracking_number = order.tracking_code + (f"-{earlier + 1}" if earlier else "")
    shipment = Shipment(ref=next_ref(db, "SHP"), order_id=order.id, org_id=order.org_id, carrier=carrier,
                        tracking_number=tracking_number or None, status_at=t, dispatched_at=t, expected_date=expected)
    db.add(shipment)
    db.flush()
    if driver:
        drivers.assign(db, me, shipment, *driver)
    items = lock_items(db, [pl.order_line.inventory_item_id for p in packages for pl in p.lines])
    for package in packages:
        package.status, package.shipment_id = "shipped", shipment.id
        for pl in package.lines:
            line = _order_line(order, pl.order_line_id)
            item = items[line.inventory_item_id]
            line.reserved -= pl.quantity
            line.shipped += pl.quantity
            item.reserved -= pl.quantity
            item.on_hand -= pl.quantity
            move(db, item, "dispatch", -pl.quantity, me, line=line, reason=shipment.ref)
    db.add(TrackingEvent(shipment_id=shipment.id, status="dispatched", occurred_at=t, location="", internal_note="", source="staff"))
    db.flush()
    if all(li.shipped == li.quantity for li in order.lines):
        finish_task(db, order, "dispatch", me)
    elif not any(p.status == "passed" for p in order.packages):
        task = active_task(db, order, "dispatch")
        if task:
            task.status, task.note = "blocked", "Waiting for more packages"
    audit.record(db, me, "shipment.dispatched", shipment, order=order.ref, ref=shipment.ref, carrier=carrier)
    add_event(db, order, f"{shipment.ref} dispatched with {carrier}", me, f"{shipment.ref} dispatched")
    tell_customer(db, order, "order_dispatched", dedupe=str(shipment.id), shipment=shipment.ref)
    db.expire(order, ["shipments"])
    return shipment


def _receive_direct(db: Session, me: Principal, order: Order, line: OrderLine) -> None:
    """Goods that are here although no purchase order says so. Booked in, then reserved for this order."""
    missing = line.quantity - line.shipped - line.reserved
    if line.inventory_item_id is None:
        item = InventoryItem(sku=f"{order.ref}-{line.line_no}", name=line.description, unit=line.unit,
                             on_hand=Decimal(0), reserved=Decimal(0))
        db.add(item)
        db.flush()
        line.inventory_item_id = item.id
    item = lock_items(db, [line.inventory_item_id])[line.inventory_item_id]
    item.on_hand += missing
    item.reserved += missing
    line.reserved += missing
    move(db, item, "receipt", missing, me, line=line, reason="Received without a purchase order")


def send_everything(
    db: Session, me: Principal, order: Order, carrier: str, tracking_number: str | None, expected: date | None,
    driver: tuple[str, str | None] | None, weight_kg: Decimal | None,
) -> Shipment:
    """Receive, pick, pack, check and dispatch what is left of an order in one step.

    For a small team with all the goods in front of them. Every normal record is still written.
    """
    _must_be_open(order)
    if any(p.status == "failed" for p in order.packages):
        raise Conflict("A package failed its check. Void and repack it first.")
    if order.fulfillment_mode == "procure":
        for po in db.scalars(select(PurchaseOrder).where(PurchaseOrder.order_id == order.id).with_for_update()):
            if po.status == "sent":
                left = [(li.id, li.quantity - li.received) for li in po.lines if li.received < li.quantity]
                receive(db, me, order, po, left, f"all:{po.ref}")
            elif po.status == "draft":  # never sent, so the supplier is not waiting for anything
                cancel_purchase_order(db, me, order, po, "Goods were already here when the order was sent")
        for line in order.lines:
            if line.reserved + line.shipped < line.quantity:
                _receive_direct(db, me, order, line)
        db.flush()
        for kind in ("procure", "receive"):
            finish_task(db, order, kind, me)
    elif any(li.reserved + li.shipped < li.quantity for li in order.lines) and not reserve(db, order, me):
        raise Conflict("There is not enough stock for this order yet. Correct the stock count or wait for a delivery.")

    pick(db, me, order, [(li.id, li.quantity) for li in order.lines], "")
    unpacked = [(li.id, li.picked - li.packed) for li in order.lines if li.picked > li.packed]
    if unpacked:
        pack(db, me, order, {"weight_kg": weight_kg}, unpacked)
    db.refresh(order, ["packages"])
    order.packed_notified = True  # the customer hears once, that it is on its way
    for package in list(order.packages):
        if package.status == "packed":
            check_quality(db, me, order, package, None, "")
    db.refresh(order, ["packages"])
    ready = [p.id for p in order.packages if p.status == "passed"]
    if not ready:
        raise Conflict("Everything on this order was already sent.")
    return dispatch(db, me, order, ready, carrier, tracking_number, expected, driver)


STATUS_TEXT = {
    "in_transit": "{ref} is in transit", "out_for_delivery": "{ref} is out for delivery",
    "exception": "{ref} has a delivery problem; we are working on it", "delivered": "{ref} was delivered",
}


def add_tracking(
    db: Session, actor: Principal | str, order: Order, shipment: Shipment, status: str, occurred_at: datetime,
    location: str = "", note: str = "", external_id: str | None = None, source: str | None = None,
) -> bool:
    """Record a tracking event and update the shipment. Late events are stored but never move status back."""
    if external_id and db.scalar(select(TrackingEvent.id).where(TrackingEvent.external_id == external_id)):
        return False
    if occurred_at > now() + timedelta(minutes=10):
        raise Invalid("The event time is in the future.", fields={"occurred_at": "In the future."})
    db.add(TrackingEvent(shipment_id=shipment.id, status=status, occurred_at=occurred_at, location=location,
                         internal_note=note, external_id=external_id,
                         source=source or ("staff" if isinstance(actor, Principal) else "carrier")))
    audit.record(db, actor, "shipment.tracking", shipment, status=status, location=location)
    if shipment.status == "delivered" or (occurred_at < shipment.status_at and status != "delivered"):
        return True
    changed = shipment.status != status
    shipment.status, shipment.status_at = status, occurred_at
    if status == "delivered":
        shipment.delivered_at = occurred_at
    db.flush()
    if not changed:
        return True
    where = f" ({location})" if location else ""
    add_event(db, order, f"{shipment.ref}: {status.replace('_', ' ')}{where}", actor, STATUS_TEXT[status].format(ref=shipment.ref))
    if status == "out_for_delivery":
        tell_customer(db, order, "out_for_delivery", dedupe=str(shipment.id), shipment=shipment.ref)
    elif status == "exception":
        from app.services import tickets  # tickets depend on orders

        key = f"delivery:{shipment.id}:{occurred_at.isoformat()}"
        exceptions.open_exception(db, "delivery_failure", f"{shipment.ref}: {note or 'carrier reported a problem'}",
                                  order=order, shipment=shipment, actor=actor, dedupe=key)
        tickets.open_for_delivery_problem(db, order, shipment, key)
        tell_customer(db, order, "delivery_problem", dedupe=key, shipment=shipment.ref)
    elif status == "delivered":
        db.refresh(order, ["shipments"])
        if all(li.shipped == li.quantity for li in order.lines) and all(s.status == "delivered" for s in order.shipments):
            order.status = "delivered"
            audit.record(db, actor, "order.delivered", order, ref=order.ref)
            tell_customer(db, order, "order_delivered")
            automation.queue(db, "draft_invoice", order.id, once=True)
            automation.queue(db, "close_order", order.id)
    return True


# Closing

def close(db: Session, me: Principal, order: Order) -> None:
    if order.status != "delivered":
        raise Conflict("Only a delivered order can be closed.")
    from app.services import tickets

    order.status = "closed"
    tickets.stop_following(db, order)
    add_event(db, order, "Order closed", me, "Order closed")
    audit.record(db, me, "order.closed", order)


def cancel(db: Session, me: Principal, order: Order, reason: str) -> None:
    _must_be_open(order)
    if any(li.shipped for li in order.lines):
        raise Conflict("Part of this order has shipped. Handle the rest as a return or exception.")
    for package in order.packages:
        if package.status != "voided":
            package.status = "voided"
    items = lock_items(db, [li.inventory_item_id for li in order.lines if li.inventory_item_id])
    for line in order.lines:
        if line.reserved:
            item = items[line.inventory_item_id]
            item.reserved -= line.reserved
            move(db, item, "release", line.reserved, me, line=line, reason=reason)
        line.reserved = line.packed = line.picked = Decimal(0)
    for task in db.scalars(select(Task).where(Task.order_id == order.id, Task.status.in_(ACTIVE))):
        task.status = "cancelled"
    for po in db.scalars(select(PurchaseOrder).where(PurchaseOrder.order_id == order.id, PurchaseOrder.status.in_(["draft", "sent"]))):
        jobs.alert(db, "po_cancel_needed", f"{order.ref} was cancelled: cancel {po.ref} with the supplier", po, owner_role="admin")
    order.status = "cancelled"
    add_event(db, order, f"Cancelled: {reason}", me, "Order cancelled")
    automation.stock_increased(db, items, exclude=order.id)
    from app.services import billing, tickets

    tickets.stop_following(db, order)
    billing.order_cancelled(db, me, order)
    audit.record(db, me, "order.cancelled", order, reason=reason)


def customer_status(order: Order) -> str:
    """Derive the milestone a customer sees. Never stored."""
    if order.status in ("cancelled", "closed", "delivered"):
        return order.status.capitalize()
    if order.shipments and all(li.shipped == li.quantity for li in order.lines):
        # The slowest shipment decides.
        rank = {"dispatched": 0, "exception": 1, "in_transit": 1, "out_for_delivery": 2, "delivered": 3}
        slowest = min(order.shipments, key=lambda s: rank[s.status])
        return {"dispatched": "Dispatched", "out_for_delivery": "Out for delivery"}.get(slowest.status, "In transit")
    live = [p for p in order.packages if p.status != "voided"]
    if live and all(p.status in ("passed", "shipped") for p in live) and all(li.packed == li.quantity for li in order.lines):
        return "Packed"
    if any(li.reserved or li.shipped for li in order.lines):
        return "Preparing"
    return "Approved"


MILESTONES = ["Approved", "Preparing", "Packed", "Dispatched", "In transit", "Out for delivery", "Delivered", "Closed"]
