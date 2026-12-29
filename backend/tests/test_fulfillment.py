import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from conftest import ok
from flow import COST, SECRETS, SUPPLIER, Flow, active_tasks, day, key

from app import jobs
from app.clock import now


@pytest.fixture
def f(world):
    return Flow(world)


def stock_row(f):
    return next(i for i in ok(f.warehouse.get("/ops/inventory")) if i["id"] == f.item)


def test_owned_stock_order_from_acceptance_to_delivery(f):
    order = f.order()
    assert active_tasks(order) == {"pick": "open"} and f.mine()["status_label"] == "Preparing"
    assert (stock_row(f)["on_hand"], stock_row(f)["reserved"]) == ("50.000", "10.000")
    order = ok(f.pick())
    assert active_tasks(order) == {"pack": "open"}
    ok(f.pack("6"), 201)
    order = ok(f.pack("4"), 201)
    assert active_tasks(order) == {"quality": "open"}
    a, b = (p["id"] for p in order["packages"])
    ok(f.check(a))
    order = ok(f.check(b))
    assert active_tasks(order) == {"dispatch": "open"} and f.mine()["status_label"] == "Packed"
    order = ok(f.dispatch([a, b]), 201)
    assert active_tasks(order) == {} and f.mine()["status_label"] == "Dispatched"
    assert (stock_row(f)["on_hand"], stock_row(f)["reserved"]) == ("40.000", "0.000")
    shipment = order["shipments"][0]["id"]
    for status, label in (("in_transit", "In transit"), ("out_for_delivery", "Out for delivery"), ("delivered", "Delivered")):
        ok(f.track(shipment, status), 201)
        assert f.mine()["status_label"] == label
    ok(f.sales.post(f"/ops/orders/{f.order_id}/close"))
    assert f.mine()["status_label"] == "Closed"
    assert all(v == [] for v in ok(f.ops_manager.get("/ops/reconciliation")).values())


def test_procured_order_buys_receives_and_ships(f):
    order = f.order(mode="procure")
    assert active_tasks(order) == {"procure": "open"} and f.mine()["status_label"] == "Approved"
    line = order["lines"][0]["id"]
    po = {"supplier_id": f.supplier, "currency": "ZAR", "expected_date": day(7),
          "lines": [{"order_line_id": line, "quantity": "10", "unit_cost": COST}]}
    assert f.warehouse.post(f"/ops/orders/{f.order_id}/purchase-orders", json=po).status_code == 403
    order = ok(f.sourcing.post(f"/ops/orders/{f.order_id}/purchase-orders", json=po), 201)
    assert f.sourcing.post(f"/ops/orders/{f.order_id}/purchase-orders", json=po).status_code == 422  # would over-buy
    po_id = order["purchase_orders"][0]["id"]
    assert active_tasks(ok(f.sourcing.post(f"/ops/purchase-orders/{po_id}/send"))) == {"receive": "open"}

    seen = f.get(f.warehouse)
    assert seen["purchase_orders"][0]["supplier"] is None
    assert SUPPLIER not in json.dumps(seen) and COST not in json.dumps(seen)

    po_line = order["purchase_orders"][0]["lines"][0]["id"]

    def receive(quantity, k):
        return f.warehouse.post(f"/ops/purchase-orders/{po_id}/receive",
                                json={"request_key": k, "lines": [{"line_id": po_line, "quantity": quantity}]})

    k = key()
    ok(receive("4", k))
    assert ok(receive("4", k))["purchase_orders"][0]["lines"][0]["received"] == "4.000"  # repeat is ignored
    assert receive("7", key()).status_code == 422
    assert active_tasks(ok(receive("6", key()))) == {"pick": "open"}
    ok(f.track(f.shipped(), "delivered"), 201)
    assert f.mine()["status_label"] == "Delivered"


def test_customer_never_sees_private_data_anywhere(f):
    f.delivered()
    order = f.mine()
    ok(f.customer.post(f"/portal/orders/{f.order_id}/returns", json={
        "reason": "Broken", "lines": [{"order_line_id": order["lines"][0]["id"], "quantity": "1"}]}), 201)
    t = ok(f.customer.post("/portal/tickets", data={"payload": json.dumps(
        {"category": "delivery", "subject": "Hi", "body": "Where?", "order_id": f.order_id})}), 201)["id"]
    ok(f.support.post(f"/ops/tickets/{t}/messages", json={"body": f"SENTINEL ask {SUPPLIER}", "internal": True}), 201)
    ok(f.finance.post(f"/ops/orders/{f.order_id}/invoice", json={"due_date": day(30)}), 201)
    invoice = ok(f.finance.get("/ops/invoices"))[0]["id"]
    ok(f.finance.post(f"/ops/invoices/{invoice}/issue"))
    quote = ok(f.customer.get("/portal/quotes"))[0]["id"]
    paths = ["/auth/me", "/portal/rfqs", f"/portal/rfqs/{f.rfq_id}", "/portal/quotes", f"/portal/quotes/{quote}",
             "/portal/orders", f"/portal/orders/{f.order_id}", "/portal/tickets", f"/portal/tickets/{t}",
             "/portal/invoices", f"/portal/invoices/{invoice}", "/portal/notices", "/portal/team"]
    portal_gets = {r.path for r in _routes() if r.path.startswith("/portal/") and "GET" in r.methods}
    assert len(portal_gets) == len(paths)  # /auth/me stands in for the file download; new endpoints must be added here
    for path in paths:
        text = json.dumps(ok(f.customer.get(path))).lower()
        for secret in SECRETS:
            assert secret.lower() not in text, (path, secret)


def _routes():
    from app.routers import admin, finance, orders, quotes, rfqs, support
    return [r for m in (admin, finance, orders, quotes, rfqs, support) for r in m.router.routes]


def test_two_orders_cannot_reserve_the_same_stock(world):
    a, b = Flow(world, "A"), Flow(world, "B")
    item = a.stock(15)
    b.item = item
    versions = []
    for flow in (a, b):
        flow.rfq()
        versions.append((flow, flow.sent()))
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda x: ok(x[0].decide(x[1]))["order"]["id"], versions))
    states = sorted(active_tasks(ok(a.ops_manager.get(f"/ops/orders/{o}")))["pick"] for o in results)
    assert states == ["blocked", "open"]
    assert stock_row(a)["reserved"] == "10.000"


def test_stockout_opens_an_owned_exception_and_recovers(f):
    order = f.order(stock=3)
    case = order["exceptions"][0]
    assert case["kind"] == "stockout" and case["next_action"]
    assert active_tasks(order) == {"pick": "blocked"} and f.pick().status_code == 422
    ok(f.adjust(f.item, 20))
    assert active_tasks(ok(f.warehouse.post(f"/ops/orders/{f.order_id}/reserve"))) == {"pick": "open"}


def test_short_pick_recount_and_recovery(f):
    f.order(stock=10)
    order = ok(f.pick("8"))
    assert active_tasks(order) == {"pick": "blocked", "pack": "open"}
    assert "short_pick" in [e["kind"] for e in order["exceptions"]]
    assert f.adjust(f.item, -2).status_code == 409  # still reserved
    line = order["lines"][0]["id"]
    ok(f.warehouse.post(f"/ops/orders/{f.order_id}/lines/{line}/release", json={"reason": "shelf count"}))
    ok(f.adjust(f.item, -2))
    ok(f.adjust(f.item, 5))
    ok(f.warehouse.post(f"/ops/orders/{f.order_id}/reserve"))
    assert active_tasks(ok(f.pick("10"))) == {"pack": "open"}


def test_failed_quality_check_blocks_dispatch_until_repacked(f):
    f.order()
    ok(f.pick())
    p = ok(f.pack(), 201)["packages"][0]["id"]
    assert f.check(p, problem="damaged_item").status_code == 422  # needs a note
    order = ok(f.check(p, problem="damaged_item", note="crushed"))
    assert active_tasks(order) == {"quality": "blocked"} and f.dispatch([p]).status_code == 409
    ok(f.warehouse.post(f"/ops/packages/{p}/void", json={"reason": "repack"}))
    p2 = ok(f.pack(), 201)["packages"][-1]["id"]
    assert active_tasks(ok(f.check(p2))) == {"dispatch": "open"}
    ok(f.dispatch([p2]), 201)


def test_limits_on_pick_pack_and_dispatch(f):
    f.order()
    assert f.pick("11").status_code == 422
    assert f.pack().status_code == 422  # nothing picked
    ok(f.pick())
    assert f.pack("11").status_code == 422
    p = ok(f.pack(), 201)["packages"][0]["id"]
    assert f.dispatch([p]).status_code == 409  # not checked
    ok(f.check(p))
    ok(f.dispatch([p]), 201)
    assert f.dispatch([p]).status_code == 409
    assert f.ops_manager.post(f"/ops/orders/{f.order_id}/cancel", json={"reason": "x"}).status_code == 409


def test_partial_shipments_wait_for_the_slowest(f):
    f.order()
    ok(f.pick())
    ok(f.pack("5"), 201)
    a, b = (p["id"] for p in ok(f.pack("5"), 201)["packages"])
    ok(f.check(a))
    ok(f.check(b))
    s1 = ok(f.dispatch([a], "T-1"), 201)["shipments"][0]["id"]
    s2 = ok(f.dispatch([b], "T-2"), 201)["shipments"][1]["id"]
    ok(f.track(s1, "delivered"), 201)
    assert f.mine()["status_label"] == "Dispatched"
    ok(f.track(s2, "delivered"), 201)
    assert f.mine()["status_label"] == "Delivered"


def test_late_tracking_never_moves_status_back(f):
    f.order()
    s = f.shipped()
    ok(f.track(s, "out_for_delivery"), 201)
    ok(f.track(s, "in_transit", occurred_at=(now() - timedelta(hours=5)).isoformat()), 201)
    assert f.mine()["status_label"] == "Out for delivery"
    assert f.track(s, "delivered", occurred_at=(now() + timedelta(days=1)).isoformat()).status_code == 422


def test_delivery_problem_opens_exception_and_ticket(f):
    f.order()
    s = f.shipped()
    ok(f.track(s, "exception", internal_note="SENTINEL driver lost"), 201)
    assert "delivery_failure" in [e["kind"] for e in f.get()["exceptions"]]
    assert ok(f.support.get("/ops/tickets"))[0]["category"] == "delivery"
    mine = f.customer.get(f"/portal/orders/{f.order_id}")
    assert "SENTINEL" not in mine.text and mine.json()["shipments"][0]["status_label"] == "Delivery problem"


def test_cancelling_releases_stock_and_tasks(f):
    f.order()
    ok(f.pick())
    order = ok(f.ops_manager.post(f"/ops/orders/{f.order_id}/cancel", json={"reason": "customer asked"}))
    assert active_tasks(order) == {} and stock_row(f)["reserved"] == "0.000"
    assert f.pick().status_code == 409


def test_roles_and_tenants_are_enforced_on_orders(f, world):
    f.order()
    for role in ("sales", "sourcing", "support", "finance"):
        r = getattr(f, role).post(f"/ops/orders/{f.order_id}/pick", json={"lines": [{"order_line_id": f.item, "picked": "1"}]})
        assert r.status_code == 403, role
    other = world.login(world.org("B"), "customer_admin")
    assert other.get("/portal/orders").json() == []
    assert other.get(f"/portal/orders/{f.order_id}").status_code == 404
    assert f.get(f.warehouse)["total"] is None


def test_stock_adjustment_is_idempotent(f):
    item = f.stock(0)
    body = {"delta": "5", "reason": "found", "request_key": key()}
    for _ in range(2):
        r = ok(f.warehouse.post(f"/ops/inventory/{item}/adjust", json=body))
    assert r["on_hand"] == "5.000"


def test_customer_is_told_each_step_once(f):
    from test_accounts import outbox
    f.delivered()
    subjects = [m["subject"].split(" ", 2)[-1] for m in outbox(f.customer.email)]
    for phrase in ("is packed", "is on its way", "was delivered"):
        assert sum(phrase in s for s in subjects) == 1, subjects
    jobs.drain()
