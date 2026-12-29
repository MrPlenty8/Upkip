"""The "do this next" list: only work this person can act on, most urgent first."""

from datetime import timedelta

from conftest import ok
from flow import Flow

from app.clock import now
from app.models.rfq import Rfq


def work(client) -> list[tuple[str, str]]:
    return [(i["area"], i["action"]) for i in ok(client.get("/ops/queue"))]


def test_work_moves_to_whoever_must_act_next(world):
    f = Flow(world)
    f.stock(50)
    f.rfq()
    assert ("Sales", "Review and start sourcing") in work(f.sales)
    assert work(f.warehouse) == []

    f.offer()
    version = f.draft()["id"]
    assert ("Sales", "Finish and submit the quote") in work(f.sales)

    ok(f.sales.post(f"/ops/quotes/{version}/submit"))
    assert ("Sales", "Approve the quote") in work(f.ops_manager)
    assert ("Sales", "Approve the quote") not in work(f.sales)

    ok(f.ops_manager.post(f"/ops/quotes/{version}/approve", json={}))
    assert work(f.sales) == []
    ok(f.decide(version, po_number="PO-1"))
    assert ("Fulfilment", "Pick the items") in work(f.warehouse)
    assert not any(area == "Fulfilment" for area, _ in work(f.sales))


def test_delivered_orders_ask_finance_to_invoice(world):
    f = Flow(world)
    f.delivered()
    [item] = [i for i in ok(f.finance.get("/ops/queue")) if i["area"] == "Money"]
    assert (item["action"], item["href"]) == ("Create the invoice", f"/ops/orders/{f.order_id}")


def test_overdue_work_comes_first(world, db):
    f = Flow(world)
    late = f.rfq()
    f.rfq()
    db.get(Rfq, late).due_at = now() - timedelta(days=1)
    db.commit()
    rows = ok(f.sales.get("/ops/queue"))
    assert [r["overdue"] for r in rows] == [True, False]
    assert rows[0]["href"] == f"/ops/rfqs/{late}"


def test_only_staff_and_no_private_values(world):
    f = Flow(world)
    f.order()
    assert f.customer.get("/ops/queue").status_code == 403
    assert world.anon.get("/ops/queue").status_code == 401
    body = f.ops_manager.get("/ops/queue").text
    for secret in ("73.19", "Zanzicorp", "SENTINEL", "cost", "margin"):
        assert secret not in body
