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
    assert (only(f.admin)["stage"], only(f.admin)["customer"]) == ("received", "Customer A")

    f.offer()
    assert only(f.admin)["stage"] == "sourcing"

    draft = f.draft()["id"]
    assert only(f.admin)["step"] == "Quote being prepared"
    ok(f.admin.post(f"/ops/quotes/{draft}/submit"))
    row = only(f.admin)
    assert (row["stage"], row["step"]) == ("sourcing", "Quote waiting for approval")

    ok(f.admin.post(f"/ops/quotes/{draft}/approve", json={}))
    row = only(f.admin)
    assert (row["stage"], row["step"], row["href"]) == ("quoted", "Waiting for the customer to decide", f"/ops/quotes/{draft}")

    order = ok(f.decide(draft, po_number="PO-1"))["order"]
    f.order_id = order["id"]
    row = only(f.admin)
    assert (row["stage"], row["step"], row["ref"]) == ("processing", "Picking", order["ref"])
    assert row["href"] == f"/ops/orders/{order['id']}"

    shipment = f.shipped()
    row = only(f.admin)
    assert (row["stage"], row["step"]) == ("shipped", "On the way")

    ok(f.track(shipment, "delivered"), 201)
    assert only(f.admin)["stage"] == "delivered"


def test_delays_and_waiting_are_shown(world, db):
    f = Flow(world)
    f.rfq()
    assert only(f.admin)["problem"] is None

    db.get(Rfq, f.rfq_id).due_at = now() - timedelta(hours=1)
    db.commit()
    assert only(f.admin)["problem"] == "Overdue"

    ok(f.admin.post(f"/ops/rfqs/{f.rfq_id}/request-info", json={"body": "Which voltage?"}))
    row = only(f.admin)
    assert (row["stage"], row["step"]) == ("received", "Waiting for the customer to answer")


def test_cancelled_requests_leave_the_board_and_are_counted(world):
    f = Flow(world)
    f.rfq()
    ok(f.admin.post(f"/ops/rfqs/{f.rfq_id}/cancel", json={"reason": "No longer needed"}))
    data = ok(f.admin.get("/ops/pipeline"))
    assert data["items"] == []
    assert data["closed_without_order"] == 1


def test_only_admins_may_open_it(world):
    f = Flow(world)
    f.rfq()
    assert f.customer.get("/ops/pipeline").status_code == 403
    assert world.anon.get("/ops/pipeline").status_code == 401


def test_no_money_or_supplier_data(world):
    f = Flow(world)
    f.order()
    body = f.admin.get("/ops/pipeline").text
    for secret in ("73.19", "Zanzicorp", "SENTINEL", "total", "cost", "margin"):
        assert secret not in body
