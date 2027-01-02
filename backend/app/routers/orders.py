import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Form
from pydantic import AwareDatetime, Field, model_validator
from sqlalchemy import or_, select

from app import audit, projections
from app.clock import now
from app.config import get_settings
from app.context import Principal, customer, get_or_404, owned, staff
from app.db import Db
from app.errors import Conflict, Forbidden, Invalid
from app.models.fulfillment import (
    ExceptionCase,
    InventoryItem,
    Order,
    Package,
    PurchaseOrder,
    Shipment,
    StockMovement,
    Task,
)
from app.models.quoting import Supplier
from app.models.support import Invoice, ReturnRequest, Ticket
from app.routers.rfqs import Files
from app.schemas import Currency, Input, NameStr, OptText, Phone, Text
from app.services import documents, drivers, fulfillment, returns
from app.services.assignment import is_staff_user
from app.services.privacy import check_customer_text
from app.services.quotes import Amount
from app.services.rfqs import Quantity

router = APIRouter(tags=["orders and fulfillment"])
RequestKey = Annotated[str, Field(min_length=16, max_length=60)]
Count = Annotated[Decimal, Field(ge=0, le=Decimal("99999999"), decimal_places=3)]
Size = Annotated[Decimal, Field(gt=0, le=Decimal("10000"), decimal_places=1)]


# Customer portal

def my_order_detail(db, order: Order) -> dict:
    rows = db.scalars(select(ReturnRequest).where(ReturnRequest.order_id == order.id).order_by(ReturnRequest.created_at.desc()))
    return projections.order_detail(db, order, list(rows), returns.returnable(db, order))


@router.get("/portal/orders")
def my_orders(db: Db, me: Principal = customer("portal.view")):
    rows = db.scalars(select(Order).where(Order.org_id == me.org.id).order_by(Order.created_at.desc()))
    return [projections.order_row(o) for o in rows]


@router.get("/portal/orders/{order_id}")
def my_order(order_id: uuid.UUID, db: Db, me: Principal = customer("portal.view")):
    return my_order_detail(db, owned(db, Order, order_id, me, "Order"))


class ReturnLineIn(Input):
    order_line_id: uuid.UUID
    quantity: Quantity


class ReturnIn(Input):
    reason: Text
    lines: list[ReturnLineIn] = Field(min_length=1, max_length=100)


@router.post("/portal/orders/{order_id}/returns", status_code=201)
def request_return(order_id: uuid.UUID, data: ReturnIn, db: Db, me: Principal = customer("portal.return")):
    order = owned(db, Order, order_id, me, "Order", lock=True)
    returns.request(db, me, order, data.reason, [(li.order_line_id, li.quantity) for li in data.lines])
    db.flush()
    return my_order_detail(db, order)


# Staff views

def user_out(user) -> str | None:
    return user.name if user else None


def task_out(t: Task) -> dict:
    return {
        "id": t.id, "kind": t.kind, "status": t.status, "owner_role": t.owner_role, "assignee": user_out(t.assignee),
        "assignee_id": t.assignee_id, "due_at": t.due_at, "overdue": t.status in fulfillment.ACTIVE and t.due_at < now(),
        "next_action": t.note or fulfillment.TASKS[t.kind][2], "subject_id": t.subject_id,
        "order": {"id": t.order.id, "ref": t.order.ref, "customer": t.order.org.name, "priority": t.order.priority,
                  "promised_date": t.order.promised_date},
    }


def staff_order_row(o: Order) -> dict:
    return {
        "id": o.id, "ref": o.ref, "customer": o.org.name, "status": o.status, "customer_status": fulfillment.customer_status(o),
        "fulfillment_mode": o.fulfillment_mode, "priority": o.priority, "promised_date": o.promised_date,
        "owner": user_out(o.owner), "created_at": o.created_at, "summary": o.lines[0].description,
    }


def po_out(po: PurchaseOrder, me: Principal) -> dict:
    """Warehouse staff receive goods without seeing who supplied them or for how much."""
    see_supplier, see_cost = me.can("supplier.view"), me.can("cost.view")
    return {
        "id": po.id, "ref": po.ref, "status": po.status, "expected_date": po.expected_date,
        "supplier": po.supplier.name if see_supplier else None, "currency": po.currency if see_cost else None,
        "lines": [
            {"id": li.id, "order_line_id": li.order_line_id, "description": li.order_line.description,
             "unit": li.order_line.unit, "quantity": li.quantity, "received": li.received,
             "unit_cost": li.unit_cost if see_cost else None}
            for li in po.lines
        ],
    }


def package_out(p: Package) -> dict:
    return {
        "id": p.id, "ref": p.ref, "status": p.status, "weight_kg": p.weight_kg, "length_cm": p.length_cm,
        "width_cm": p.width_cm, "height_cm": p.height_cm, "packed_by": p.packed_by, "checked_by": p.checked_by,
        "quality_note": p.quality_note,
        "lines": [{"order_line_id": li.order_line_id, "description": li.order_line.description, "quantity": li.quantity}
                  for li in p.lines],
    }


def staff_order(db, o: Order, me: Principal) -> dict:
    db.flush()
    db.expire(o)
    money = me.can("quote.view") or me.can("invoice.view")
    tasks = db.scalars(select(Task).where(Task.order_id == o.id).order_by(Task.created_at))
    pos = db.scalars(select(PurchaseOrder).where(PurchaseOrder.order_id == o.id).order_by(PurchaseOrder.created_at))
    cases = db.scalars(select(ExceptionCase).where(ExceptionCase.order_id == o.id).order_by(ExceptionCase.created_at.desc()))
    invoices = db.scalars(select(Invoice).where(Invoice.order_id == o.id)) if me.can("invoice.view") else []
    tickets = db.scalars(select(Ticket).where(Ticket.order_id == o.id).order_by(Ticket.created_at))
    packages = [package_out(p) | {"documents": documents.documents_for(db, p)} for p in o.packages]
    return staff_order_row(o) | {
        "org_id": o.org_id, "rfq_id": o.rfq_id, "tracking_code": o.tracking_code,
        "tracking_url": f"{get_settings().public_base_url}/t/{o.tracking_code}",
        "tickets": [{"id": t.id, "ref": t.ref, "subject": t.subject, "status": t.status, "messages": len(t.messages)}
                    for t in tickets], "delivery_address": o.delivery_address, "po_number": o.po_number,
        "currency": o.currency if money else None, "total": o.total if money else None,
        "lines": [
            {"id": li.id, "line_no": li.line_no, "description": li.description, "quantity": li.quantity, "unit": li.unit,
             "unit_price": li.unit_price if money else None, "reserved": li.reserved, "picked": li.picked,
             "packed": li.packed, "shipped": li.shipped,
             "stock": {"id": li.item.id, "sku": li.item.sku, "location": li.item.location} if li.item else None}
            for li in o.lines
        ],
        "tasks": [task_out(t) for t in tasks],
        "purchase_orders": [po_out(p, me) for p in pos],
        "packages": packages,
        "shipments": [
            {"id": s.id, "ref": s.ref, "carrier": s.carrier, "tracking_number": s.tracking_number, "status": s.status,
             "expected_date": s.expected_date, "delivered_at": s.delivered_at, "received_by": s.received_by,
             "driver": {"name": s.driver_name, "phone": s.driver_phone,
                        "url": drivers.url(db, s) if me.can("shipment.manage") else None} if s.driver_name else None,
             "tracking": [{"status": e.status, "occurred_at": e.occurred_at, "location": e.location,
                           "internal_note": e.internal_note, "source": e.source} for e in s.tracking],
             "documents": documents.documents_for(db, s)}
            for s in o.shipments
        ],
        "exceptions": [{"id": c.id, "ref": c.ref, "kind": c.kind, "status": c.status, "severity": c.severity,
                        "next_action": c.next_action} for c in cases],
        "events": [{"at": e.created_at, "text": e.text, "customer_text": e.customer_text, "actor": e.actor} for e in reversed(o.events)],
        "documents": documents.documents_for(db, o),
        "invoices": [{"id": i.id, "ref": i.ref, "status": i.status} for i in invoices],
    }


@router.get("/ops/orders")
def list_orders(db: Db, _: Principal = staff("order.view"), status: str = "open"):
    query = select(Order).where(Order.status == status).order_by(Order.promised_date.asc().nulls_last(), Order.created_at)
    return [staff_order_row(o) for o in db.scalars(query.limit(200))]


@router.get("/ops/orders/{order_id}")
def get_order(order_id: uuid.UUID, db: Db, me: Principal = staff("order.view")):
    return staff_order(db, get_or_404(db, Order, order_id, "Order"), me)


class OrderChange(Input):
    priority: Literal["low", "normal", "high", "urgent"]


@router.patch("/ops/orders/{order_id}")
def change_order(order_id: uuid.UUID, data: OrderChange, db: Db, me: Principal = staff("order.manage")):
    o = fulfillment.lock_order(db, order_id)
    o.priority = data.priority
    audit.record(db, me, "order.changed", o, priority=data.priority)
    return staff_order(db, o, me)


class ReasonIn(Input):
    reason: Text


@router.post("/ops/orders/{order_id}/cancel")
def cancel_order(order_id: uuid.UUID, data: ReasonIn, db: Db, me: Principal = staff("order.manage")):
    o = fulfillment.lock_order(db, order_id)
    fulfillment.cancel(db, me, o, data.reason)
    return staff_order(db, o, me)


@router.post("/ops/orders/{order_id}/close")
def close_order(order_id: uuid.UUID, db: Db, me: Principal = staff("order.manage")):
    o = fulfillment.lock_order(db, order_id)
    fulfillment.close(db, me, o)
    return staff_order(db, o, me)


@router.post("/ops/orders/{order_id}/documents", status_code=201)
def add_documents(
    order_id: uuid.UUID, files: Files, db: Db, customer_visible: Annotated[bool, Form()] = False,
    me: Principal = staff("order.view"),
):
    if not (me.can("order.manage") or me.can("shipment.manage")):
        raise Forbidden
    o = get_or_404(db, Order, order_id, "Order")
    documents.store(db, documents.read_uploads(files), o, "order_document", org_id=o.org_id,
                    customer_visible=customer_visible, uploaded_by_id=me.user.id)
    audit.record(db, me, "order.documents_added", o, count=len(files), customer_visible=customer_visible)
    return staff_order(db, o, me)


# Stock

class ItemIn(Input):
    sku: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=500)
    unit: str = Field("each", min_length=1, max_length=40)
    location: str = Field("", max_length=80)
    reorder_level: Count = Decimal(0)


class AdjustIn(Input):
    delta: Annotated[Decimal, Field(ge=Decimal("-99999999"), le=Decimal("99999999"), decimal_places=3)]
    reason: Text
    request_key: RequestKey


def item_out(i: InventoryItem) -> dict:
    return {
        "id": i.id, "sku": i.sku, "name": i.name, "unit": i.unit, "location": i.location, "on_hand": i.on_hand,
        "reserved": i.reserved, "available": i.on_hand - i.reserved, "reorder_level": i.reorder_level,
        "low": i.reorder_level > 0 and i.on_hand - i.reserved <= i.reorder_level,
    }


@router.get("/ops/inventory")
def list_stock(db: Db, _: Principal = staff("inventory.view"), search: str = ""):
    query = select(InventoryItem).order_by(InventoryItem.sku).limit(300)
    if search:
        query = query.where(or_(InventoryItem.sku.icontains(search, autoescape=True),
                                InventoryItem.name.icontains(search, autoescape=True)))
    return [item_out(i) for i in db.scalars(query)]


@router.post("/ops/inventory", status_code=201)
def create_item(data: ItemIn, db: Db, me: Principal = staff("inventory.manage")):
    item = InventoryItem(**data.model_dump(), on_hand=Decimal(0), reserved=Decimal(0))
    db.add(item)
    audit.record(db, me, "stock.item_created", item, sku=item.sku)
    return item_out(item)


@router.get("/ops/inventory/{item_id}/movements")
def movements(item_id: uuid.UUID, db: Db, _: Principal = staff("inventory.view")):
    rows = db.scalars(select(StockMovement).where(StockMovement.item_id == item_id).order_by(StockMovement.created_at.desc()).limit(100))
    return [{"at": m.created_at, "kind": m.kind, "quantity": m.quantity, "reason": m.reason, "actor": m.actor} for m in rows]


@router.post("/ops/inventory/{item_id}/adjust")
def adjust(item_id: uuid.UUID, data: AdjustIn, db: Db, me: Principal = staff("inventory.manage")):
    return item_out(fulfillment.adjust_stock(db, me, item_id, data.delta, data.reason, data.request_key))


@router.post("/ops/orders/{order_id}/reserve")
def reserve(order_id: uuid.UUID, db: Db, me: Principal = staff("task.work")):
    o = fulfillment.lock_order(db, order_id)
    fulfillment.reserve(db, o, me)
    return staff_order(db, o, me)


@router.post("/ops/orders/{order_id}/lines/{line_id}/release")
def release(order_id: uuid.UUID, line_id: uuid.UUID, data: ReasonIn, db: Db, me: Principal = staff("task.work")):
    o = fulfillment.lock_order(db, order_id)
    fulfillment.release_line(db, me, o, fulfillment._order_line(o, line_id), data.reason)
    return staff_order(db, o, me)


# Purchasing

class PoLineIn(Input):
    order_line_id: uuid.UUID
    quantity: Quantity
    unit_cost: Amount


class PoIn(Input):
    supplier_id: uuid.UUID
    currency: Currency
    expected_date: date
    lines: list[PoLineIn] = Field(min_length=1, max_length=100)


class ReceiptLine(Input):
    line_id: uuid.UUID
    quantity: Quantity


class ReceiptIn(Input):
    request_key: RequestKey
    lines: list[ReceiptLine] = Field(min_length=1, max_length=100)


@router.post("/ops/orders/{order_id}/purchase-orders", status_code=201)
def create_po(order_id: uuid.UUID, data: PoIn, db: Db, me: Principal = staff("procurement.manage")):
    o = fulfillment.lock_order(db, order_id)
    if data.expected_date < now().date():
        raise Invalid("Choose an expected date that is not in the past.", fields={"expected_date": "In the past."})
    fulfillment.create_purchase_order(
        db, me, o, get_or_404(db, Supplier, data.supplier_id, "Supplier"), data.currency, data.expected_date,
        [(li.order_line_id, li.quantity, li.unit_cost) for li in data.lines],
    )
    return staff_order(db, o, me)


def _po(db, po_id) -> tuple[Order, PurchaseOrder]:
    order = fulfillment.lock_order(db, get_or_404(db, PurchaseOrder, po_id, "Purchase order").order_id)
    return order, get_or_404(db, PurchaseOrder, po_id, "Purchase order", lock=True)


@router.post("/ops/purchase-orders/{po_id}/send")
def send_po(po_id: uuid.UUID, db: Db, me: Principal = staff("procurement.manage")):
    o, po = _po(db, po_id)
    fulfillment.send_purchase_order(db, me, o, po)
    return staff_order(db, o, me)


@router.post("/ops/purchase-orders/{po_id}/cancel")
def cancel_po(po_id: uuid.UUID, data: ReasonIn, db: Db, me: Principal = staff("procurement.manage")):
    o, po = _po(db, po_id)
    fulfillment.cancel_purchase_order(db, me, o, po, data.reason)
    return staff_order(db, o, me)


@router.post("/ops/purchase-orders/{po_id}/receive")
def receive_po(po_id: uuid.UUID, data: ReceiptIn, db: Db, me: Principal = staff("task.work")):
    o, po = _po(db, po_id)
    fulfillment.receive(db, me, o, po, [(li.line_id, li.quantity) for li in data.lines], data.request_key)
    return staff_order(db, o, me)


# Warehouse tasks

@router.get("/ops/tasks")
def list_tasks(db: Db, me: Principal = staff("task.view"), mine: bool = False, kind: str | None = None):
    query = select(Task).join(Order).where(Task.status.in_(fulfillment.ACTIVE))
    if mine:
        query = query.where(Task.assignee_id == me.user.id)
    if kind:
        query = query.where(Task.kind == kind)
    rank = {"urgent": 0, "high": 1, "normal": 2, "low": 3}
    rows = [task_out(t) for t in db.scalars(query.limit(500))]
    return sorted(rows, key=lambda t: (t["order"]["promised_date"] or date.max, rank[t["order"]["priority"]], t["due_at"]))


class AssignIn(Input):
    assignee_id: uuid.UUID


@router.post("/ops/tasks/{task_id}/assign")
def assign_task(task_id: uuid.UUID, data: AssignIn, db: Db, me: Principal = staff("task.view")):
    # Anyone in the queue can take a task; giving it to someone else needs a manager.
    if data.assignee_id != me.user.id and not me.can("task.manage"):
        raise Forbidden
    if not is_staff_user(db, data.assignee_id):
        raise Invalid("Choose an active staff member.")
    t = get_or_404(db, Task, task_id, "Task", lock=True)
    t.assignee_id = data.assignee_id
    audit.record(db, me, "task.assigned", t, assignee=data.assignee_id)
    db.flush()
    db.refresh(t)
    return task_out(t)


class PickLine(Input):
    order_line_id: uuid.UUID
    picked: Count


class PickIn(Input):
    lines: list[PickLine] = Field(min_length=1, max_length=100)
    note: OptText = ""


@router.post("/ops/orders/{order_id}/pick")
def pick(order_id: uuid.UUID, data: PickIn, db: Db, me: Principal = staff("task.work")):
    o = fulfillment.lock_order(db, order_id)
    fulfillment.pick(db, me, o, [(li.order_line_id, li.picked) for li in data.lines], data.note)
    return staff_order(db, o, me)


class PackLine(Input):
    order_line_id: uuid.UUID
    quantity: Quantity


class PackIn(Input):
    weight_kg: Annotated[Decimal, Field(gt=0, le=Decimal("100000"), decimal_places=3)]
    length_cm: Size
    width_cm: Size
    height_cm: Size
    lines: list[PackLine] = Field(min_length=1, max_length=100)


@router.post("/ops/orders/{order_id}/packages", status_code=201)
def pack(order_id: uuid.UUID, data: PackIn, db: Db, me: Principal = staff("task.work")):
    o = fulfillment.lock_order(db, order_id)
    fulfillment.pack(db, me, o, data.model_dump(exclude={"lines"}), [(li.order_line_id, li.quantity) for li in data.lines])
    return staff_order(db, o, me)


def _package(db, package_id) -> tuple[Order, Package]:
    order = fulfillment.lock_order(db, get_or_404(db, Package, package_id, "Package").order_id)
    return order, get_or_404(db, Package, package_id, "Package", lock=True)


class QualityIn(Input):
    problem: Literal["damaged_item", "wrong_item"] | None = None
    note: OptText = ""


@router.post("/ops/packages/{package_id}/quality")
def quality(package_id: uuid.UUID, data: QualityIn, db: Db, me: Principal = staff("task.work")):
    o, p = _package(db, package_id)
    if data.problem and not data.note:
        raise Invalid("Describe the problem.", fields={"note": "Required."})
    fulfillment.check_quality(db, me, o, p, data.problem, data.note)
    return staff_order(db, o, me)


@router.post("/ops/packages/{package_id}/void")
def void_package(package_id: uuid.UUID, data: ReasonIn, db: Db, me: Principal = staff("task.work")):
    o, p = _package(db, package_id)
    fulfillment.void_package(db, me, o, p, data.reason)
    return staff_order(db, o, me)


@router.post("/ops/packages/{package_id}/photos", status_code=201)
def package_photos(package_id: uuid.UUID, files: Files, db: Db, me: Principal = staff("task.work")):
    p = get_or_404(db, Package, package_id, "Package")
    o = db.get(Order, p.order_id)
    documents.store(db, documents.read_uploads(files), p, "package_photo", org_id=o.org_id, customer_visible=False,
                    uploaded_by_id=me.user.id)
    audit.record(db, me, "package.photos_added", p, org_id=o.org_id, count=len(files))
    return staff_order(db, o, me)


class DriverIn(Input):
    driver_name: NameStr
    driver_phone: Phone | None = None


class CarriedBy(Input):
    """Either a courier with its own number, or our own driver who gets a private link."""

    carrier: str = Field("", max_length=200)
    tracking_number: str | None = Field(None, max_length=100)
    expected_date: date | None = None
    driver_name: str = Field("", max_length=200)
    driver_phone: Phone | None = None

    @model_validator(mode="after")
    def someone(self):
        if not self.carrier and not self.driver_name:
            raise ValueError("Name the courier, or your own driver.")
        return self

    def details(self, db) -> tuple:
        check_customer_text(db, self.carrier)
        return (self.carrier or "Upkip", self.tracking_number, self.expected_date,
                (self.driver_name, self.driver_phone) if self.driver_name else None)


class DispatchIn(CarriedBy):
    package_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)


@router.post("/ops/orders/{order_id}/shipments", status_code=201)
def dispatch(order_id: uuid.UUID, data: DispatchIn, db: Db, me: Principal = staff("shipment.manage")):
    o = fulfillment.lock_order(db, order_id)
    fulfillment.dispatch(db, me, o, data.package_ids, *data.details(db))
    return staff_order(db, o, me)


class SendEverything(CarriedBy):
    weight_kg: Annotated[Decimal, Field(gt=0, le=Decimal("100000"), decimal_places=3)] | None = None


@router.post("/ops/orders/{order_id}/send-everything", status_code=201)
def send_everything(order_id: uuid.UUID, data: SendEverything, db: Db, me: Principal = staff("shipment.manage")):
    o = fulfillment.lock_order(db, order_id)
    fulfillment.send_everything(db, me, o, *data.details(db), data.weight_kg)
    return staff_order(db, o, me)


@router.post("/ops/shipments/{shipment_id}/driver")
def assign_driver(shipment_id: uuid.UUID, data: DriverIn, db: Db, me: Principal = staff("shipment.manage")):
    """Name or change the driver. The old link stops working at once."""
    o, s = _shipment(db, shipment_id)
    drivers.assign(db, me, s, data.driver_name, data.driver_phone)
    return staff_order(db, o, me)


@router.post("/ops/shipments/{shipment_id}/driver/stop")
def stop_driver(shipment_id: uuid.UUID, db: Db, me: Principal = staff("shipment.manage")):
    o, s = _shipment(db, shipment_id)
    drivers.revoke(db, me, s)
    return staff_order(db, o, me)


class TrackingNumberIn(Input):
    tracking_number: str = Field(min_length=1, max_length=100)


def _shipment(db, shipment_id) -> tuple[Order, Shipment]:
    order = fulfillment.lock_order(db, get_or_404(db, Shipment, shipment_id, "Shipment").order_id)
    return order, get_or_404(db, Shipment, shipment_id, "Shipment", lock=True)


@router.patch("/ops/shipments/{shipment_id}")
def set_tracking_number(shipment_id: uuid.UUID, data: TrackingNumberIn, db: Db, me: Principal = staff("shipment.manage")):
    o, s = _shipment(db, shipment_id)
    if db.scalar(select(Shipment.id).where(Shipment.tracking_number == data.tracking_number, Shipment.id != s.id)):
        raise Conflict("Another shipment already uses that tracking number.")
    s.tracking_number = data.tracking_number
    audit.record(db, me, "shipment.tracking_number_set", s, tracking_number=data.tracking_number)
    return staff_order(db, o, me)


class TrackingIn(Input):
    status: Literal["in_transit", "out_for_delivery", "exception", "delivered"]
    occurred_at: AwareDatetime | None = None
    location: str = Field("", max_length=200)
    internal_note: OptText = ""


@router.post("/ops/shipments/{shipment_id}/tracking", status_code=201)
def track(shipment_id: uuid.UUID, data: TrackingIn, db: Db, me: Principal = staff("shipment.manage")):
    o, s = _shipment(db, shipment_id)
    check_customer_text(db, data.location)
    at: datetime = data.occurred_at or now()
    fulfillment.add_tracking(db, me, o, s, data.status, at, data.location, data.internal_note)
    return staff_order(db, o, me)


@router.post("/ops/shipments/{shipment_id}/proof", status_code=201)
def delivery_proof(shipment_id: uuid.UUID, files: Files, db: Db, me: Principal = staff("shipment.manage")):
    o, s = _shipment(db, shipment_id)
    documents.store(db, documents.read_uploads(files), s, "delivery_proof", org_id=o.org_id, customer_visible=False,
                    uploaded_by_id=me.user.id)
    audit.record(db, me, "shipment.proof_added", s, count=len(files))
    return staff_order(db, o, me)
