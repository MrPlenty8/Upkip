"""Drives the real API through the business flow. Sentinels mark values customers must never see."""

import json
import uuid
from datetime import timedelta

from conftest import ok

from app import jobs
from app.clock import now

SUPPLIER = "Zanzicorp Secret Supply"
COST = "73.19"
NOTE = "SENTINEL internal note"
SECRETS = (SUPPLIER, "secret-supplier@example.com", COST, "SENTINEL", "margin", "supplier", "unit_cost", "total_cost")


def day(offset: int) -> str:
    return (now() + timedelta(days=offset)).date().isoformat()


def key() -> str:
    return uuid.uuid4().hex


class Flow:
    def __init__(self, world, name="Customer A"):
        self.world = world
        self.org = world.org(name)
        self.customer = world.login(self.org, "customer_admin")
        ok(self.customer.post("/auth/me/consent", json={"channel": "email", "opted_in": True}))
        for role in ("sales", "sourcing", "warehouse", "support", "ops_manager", "finance"):
            setattr(self, role, world.staff(role))
        self.item = None

    def stock(self, quantity, sku=None) -> str:
        item = ok(self.warehouse.post("/ops/inventory", json={"sku": sku or f"SKU-{key()[:8]}", "name": "Pump"}), 201)["id"]
        if quantity:
            self.adjust(item, quantity)
        self.item = item
        return item

    def adjust(self, item, delta, client=None):
        return (client or self.warehouse).post(
            f"/ops/inventory/{item}/adjust", json={"delta": str(delta), "reason": "count", "request_key": key()})

    def rfq(self, quantity="10") -> str:
        data = {"destination_country": "Congo", "destination_city": "Goma", "delivery_address": "Plot 4", "currency": "ZAR",
                "items": [{"description": "Water pump", "quantity": quantity, "unit": "each"}]}
        self.rfq_id = ok(self.customer.post("/portal/rfqs", data={"payload": json.dumps(data)}), 201)["id"]
        ok(self.sales.post(f"/ops/rfqs/{self.rfq_id}/notes", json={"body": NOTE}), 201)
        return self.rfq_id

    def offer(self) -> str:
        supplier = next((s for s in ok(self.sourcing.get("/ops/suppliers")) if s["name"] == SUPPLIER), None)
        supplier = supplier or ok(self.sourcing.post("/ops/suppliers", json={"name": SUPPLIER, "email": "secret-supplier@example.com"}), 201)
        self.supplier = supplier["id"]
        r = ok(self.sourcing.post(f"/ops/rfqs/{self.rfq_id}/supplier-requests", json={"supplier_id": self.supplier, "deadline": day(5)}), 201)
        item = ok(self.sales.get(f"/ops/rfqs/{self.rfq_id}"))["items"][0]["id"]
        ok(self.sourcing.put(f"/ops/supplier-requests/{r['id']}/offer", json={
            "currency": "ZAR", "notes": NOTE, "lines": [{"rfq_item_id": item, "unit_cost": COST, "lead_time_days": 10}]}))
        return r["id"]

    def version_data(self, **changes) -> dict:
        line = {"description": "Water pump", "quantity": "10", "unit": "each", "unit_price": "120", "unit_cost": COST,
                "cost_currency": "ZAR"} | changes.pop("line", {})
        mode = changes.get("fulfillment_mode", "owned")
        if mode == "owned":
            line["inventory_item_id"] = self.item
        return {"fulfillment_mode": mode, "currency": "ZAR", "valid_until": day(14), "expected_delivery": day(20),
                "assumptions": "Delivered to Goma", "internal_notes": NOTE, "freight_cost": "50", "freight_price": "100",
                "lines": [line]} | changes

    def draft(self, **changes) -> dict:
        self.version = ok(self.sales.post(f"/ops/rfqs/{self.rfq_id}/quote-versions", json=self.version_data(**changes)), 201)
        return self.version

    def sent(self, **changes) -> str:
        v = self.draft(**changes)["id"]
        ok(self.sales.post(f"/ops/quotes/{v}/submit"))
        ok(self.ops_manager.post(f"/ops/quotes/{v}/approve", json={}))
        return v

    def decide(self, version, decision="accepted", client=None, **extra):
        return (client or self.customer).post(f"/portal/quotes/{version}/decision",
                                              data={"payload": json.dumps({"decision": decision} | extra)})

    def order(self, *, mode="owned", stock=50) -> dict:
        if mode == "owned" and self.item is None:
            self.stock(stock)
        self.rfq()
        self.offer()
        result = ok(self.decide(self.sent(fulfillment_mode=mode), po_number="PO-77"))
        self.order_id = result["order"]["id"]
        return self.get()

    def get(self, client=None) -> dict:
        return ok((client or self.ops_manager).get(f"/ops/orders/{self.order_id}"))

    def mine(self) -> dict:
        return ok(self.customer.get(f"/portal/orders/{self.order_id}"))

    def pick(self, count="10"):
        line = self.get()["lines"][0]["id"]
        return self.warehouse.post(f"/ops/orders/{self.order_id}/pick", json={"lines": [{"order_line_id": line, "picked": count}]})

    def pack(self, quantity="10"):
        line = self.get()["lines"][0]["id"]
        return self.warehouse.post(f"/ops/orders/{self.order_id}/packages", json={
            "weight_kg": "12.5", "length_cm": "40", "width_cm": "30", "height_cm": "20",
            "lines": [{"order_line_id": line, "quantity": quantity}]})

    def check(self, package, **body):
        return self.warehouse.post(f"/ops/packages/{package}/quality", json=body)

    def dispatch(self, packages, tracking="TRACK-1"):
        return self.warehouse.post(f"/ops/orders/{self.order_id}/shipments", json={
            "package_ids": packages, "carrier": "RoadFreight", "tracking_number": tracking})

    def track(self, shipment, status, **body):
        return self.warehouse.post(f"/ops/shipments/{shipment}/tracking", json={"status": status} | body)

    def shipped(self) -> str:
        ok(self.pick())
        package = ok(self.pack(), 201)["packages"][0]["id"]
        ok(self.check(package))
        return ok(self.dispatch([package]), 201)["shipments"][0]["id"]

    def delivered(self) -> dict:
        self.order()
        ok(self.track(self.shipped(), "delivered"), 201)
        jobs.drain()
        return self.get()


def active_tasks(order: dict) -> dict[str, str]:
    return {t["kind"]: t["status"] for t in order["tasks"] if t["status"] in ("open", "blocked")}
