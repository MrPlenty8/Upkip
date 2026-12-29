"""The whole-process view: one row per request, from received to delivered."""

from datetime import timedelta

from conftest import ok
from flow import Flow

from app.clock import now
from app.models.rfq import Rfq


def rows(client) -> list[dict]:
    return ok(client.get("/ops/pipeline"))["items"]


def only(client) -> dict:
    [row] = rows(client)
    return row


def test_one_request_moves_through_every_stage(world):
    f = Flow(world)
    f.stock(50)
    f.rfq()
    assert (only(f.sales)["stage"], only(f.sales)["customer"]) == ("received", "Customer A")

    f.offer()
    assert only(f.sales)["stage"] == "sourcing"

    draft = f.draft()["id"]
    assert only(f.sales)["step"] == "Quote being prepared"
    ok(f.sales.post(f"/ops/quotes/{draft}/submit"))
    row = only(f.sales)
    assert (row["stage"], row["step"]) == ("sourcing", "Quote waiting for approval")

    ok(f.ops_manager.post(f"/ops/quotes/{draft}/approve", json={}))
    row = only(f.sales)
    assert (row["stage"], row["step"], row["href"]) == ("quoted", "Waiting for the customer to decide", f"/ops/quotes/{draft}")

    order = ok(f.decide(draft, po_number="PO-1"))["order"]
    f.order_id = order["id"]
    row = only(f.sales)
    assert (row["stage"], row["step"], row["ref"]) == ("processing", "Picking", order["ref"])
    assert row["href"] == f"/ops/orders/{order['id']}"

    shipment = f.shipped()
    row = only(f.sales)
    assert (row["stage"], row["step"]) == ("shipped", "On the way")

    ok(f.track(shipment, "delivered"), 201)
    assert only(f.sales)["stage"] == "delivered"


def test_delays_and_waiting_are_shown(world, db):
    f = Flow(world)
    f.rfq()
    assert only(f.sales)["problem"] is None

    db.get(Rfq, f.rfq_id).due_at = now() - timedelta(hours=1)
    db.commit()
    assert only(f.sales)["problem"] == "Overdue"

    ok(f.sales.post(f"/ops/rfqs/{f.rfq_id}/request-info", json={"body": "Which voltage?"}))
    row = only(f.sales)
    assert (row["stage"], row["step"]) == ("received", "Waiting for the customer to answer")


def test_cancelled_requests_leave_the_board_and_are_counted(world):
    f = Flow(world)
    f.rfq()
    ok(f.sales.post(f"/ops/rfqs/{f.rfq_id}/cancel", json={"reason": "No longer needed"}))
    data = ok(f.sales.get("/ops/pipeline"))
    assert data["items"] == []
    assert data["closed_without_order"] == 1


def test_only_staff_who_can_see_requests_may_open_it(world):
    f = Flow(world)
    f.rfq()
    assert f.customer.get("/ops/pipeline").status_code == 403
    assert f.warehouse.get("/ops/pipeline").status_code == 403
    assert world.anon.get("/ops/pipeline").status_code == 401


def test_no_money_or_supplier_data(world):
    f = Flow(world)
    f.order()
    body = f.sales.get("/ops/pipeline").text
    for secret in ("73.19", "Zanzicorp", "SENTINEL", "total", "cost", "margin"):
        assert secret not in body
