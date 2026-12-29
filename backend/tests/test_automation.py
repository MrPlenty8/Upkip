"""Work that moves itself on. Anything that leaves the business or involves money stays a draft."""

import json

from conftest import ok
from flow import Flow, key
from sqlalchemy import select

from app import jobs
from app.models.core import Job, OutboundMessage
from app.providers import PermanentError
from app.services import billing, sweeps


def sent_events(db) -> set[str]:
    return set(db.scalars(select(OutboundMessage.event)))


def queue_actions(f) -> list[str]:
    return [i["action"] for i in ok(f.admin.get("/ops/queue"))]


def test_accepting_a_bought_in_quote_drafts_the_purchase_order(world, db):
    f = Flow(world)
    f.order(mode="procure")
    jobs.drain()
    [po] = f.get()["purchase_orders"]
    assert (po["status"], po["supplier"]) == ("draft", "Zanzicorp Secret Supply")
    assert [(li["quantity"], li["unit_cost"]) for li in po["lines"]] == [("10.000", "73.1900")]
    assert "Check and send the purchase order" in queue_actions(f)
    assert "supplier_po" not in sent_events(db)


def test_running_the_purchase_order_job_again_changes_nothing(world, db):
    f = Flow(world)
    f.order(mode="procure")
    jobs.drain()
    job = db.scalar(select(Job).where(Job.kind == "draft_purchase_orders"))
    job.status = "queued"
    db.commit()
    jobs.drain()
    assert len(f.get()["purchase_orders"]) == 1


def test_new_stock_goes_to_the_waiting_order(world):
    f = Flow(world)
    f.order(stock=4)
    assert f.get()["lines"][0]["reserved"] == "0.000"
    assert [e["status"] for e in f.get()["exceptions"]] == ["open"]

    ok(f.adjust(f.item, 20))
    jobs.drain()
    order = f.get()
    assert order["lines"][0]["reserved"] == "10.000"
    assert [t["status"] for t in order["tasks"] if t["kind"] == "pick"] == ["open"]
    assert [e["status"] for e in order["exceptions"]] == ["resolved"]


def test_stock_released_by_hand_is_not_taken_straight_back(world):
    f = Flow(world)
    f.order()
    line = f.get()["lines"][0]["id"]
    ok(f.admin.post(f"/ops/orders/{f.order_id}/lines/{line}/release", json={"reason": "needed elsewhere"}))
    jobs.drain()
    assert f.get()["lines"][0]["reserved"] == "0.000"


def test_delivery_drafts_the_invoice_without_sending_it(world, db):
    f = Flow(world)
    f.delivered()
    [invoice] = ok(f.admin.get("/ops/invoices"))
    assert invoice["status"] == "draft"
    assert ok(f.customer.get("/portal/invoices")) == []
    assert "invoice_issued" not in sent_events(db)
    assert "Check and issue the invoice" in queue_actions(f)


def paid(f) -> str:
    [invoice] = ok(f.admin.get("/ops/invoices"))
    ok(f.admin.post(f"/ops/invoices/{invoice['id']}/issue"))
    ok(f.admin.post(f"/ops/invoices/{invoice['id']}/payments",
                    json={"amount": invoice["total"], "reference": key()}), 201)
    jobs.drain()
    return invoice["id"]


def test_a_paid_delivered_order_closes(world):
    f = Flow(world)
    f.delivered()
    paid(f)
    assert f.get()["status"] == "closed"


def test_an_open_ticket_keeps_the_order_open_until_it_is_resolved(world):
    f = Flow(world)
    f.delivered()
    ticket = ok(f.customer.post("/portal/tickets", data={"payload": json.dumps(
        {"subject": "Torn box", "body": "One box is torn", "category": "other", "order_id": f.order_id})}), 201)["id"]
    paid(f)
    assert f.get()["status"] == "delivered"

    ok(f.admin.post(f"/ops/tickets/{ticket}/resolve", json={"code": "replaced", "summary": "New box sent."}))
    jobs.drain()
    assert f.get()["status"] == "closed"


def test_low_stock_is_flagged_once_a_day(world):
    f = Flow(world)
    item = ok(f.admin.post("/ops/inventory", json={"sku": "LOW-1", "name": "Seal", "reorder_level": "5"}), 201)["id"]
    ok(f.adjust(item, 3))
    sweeps.run_all()
    sweeps.run_all()
    assert [a["kind"] for a in ok(f.admin.get("/ops/alerts"))].count("low_stock") == 1
    assert "Restock this item" in queue_actions(f)


def test_a_failing_automation_lands_under_failures(world, monkeypatch):
    def broken(*args, **kwargs):
        raise PermanentError("boom")

    monkeypatch.setattr(billing, "create", broken)
    f = Flow(world)
    f.delivered()
    assert [x["kind"] for x in ok(f.admin.get("/ops/failures"))] == ["draft_invoice"]
