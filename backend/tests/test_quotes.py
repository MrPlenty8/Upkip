import json
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import ok
from flow import COST, SUPPLIER, Flow, day
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from app import jobs
from app.models.core import OutboundMessage
from app.models.fulfillment import Order
from app.models.quoting import QuoteVersion


@pytest.fixture
def f(world):
    flow = Flow(world)
    flow.stock(100)
    flow.rfq()
    return flow


def test_totals_and_margin_are_computed_on_the_server(f):
    v = f.draft()
    # price 10*120+100=1300; cost 10*73.19+50=781.90; margin 39.85%
    assert (v["total"], v["total_cost"], v["margin_pct"]) == ("1300.00", "781.90", "39.85")


def test_foreign_cost_needs_an_exchange_rate(f):
    line = {"cost_currency": "USD", "unit_cost": "5"}
    r = f.sales.post(f"/ops/rfqs/{f.rfq_id}/quote-versions", json=f.version_data(line=line))
    assert r.status_code == 422 and "lines.0.fx_rate" in r.json()["error"]["fields"]
    assert f.draft(line=line | {"fx_rate": "18.5"})["total_cost"] == "975.00"


def test_preparer_cannot_approve_and_sales_never_can(f, world):
    v = ok(f.ops_manager.post(f"/ops/rfqs/{f.rfq_id}/quote-versions", json=f.version_data()), 201)["id"]
    ok(f.ops_manager.post(f"/ops/quotes/{v}/submit"))
    assert f.ops_manager.post(f"/ops/quotes/{v}/approve", json={}).status_code == 403
    assert f.sales.post(f"/ops/quotes/{v}/approve", json={}).status_code == 403
    ok(f.finance.post(f"/ops/quotes/{v}/approve", json={}))


@pytest.mark.parametrize("changes", [{"line": {"unit_price": "80"}}, {"line": {"unit_price": "90000"}}])
def test_low_margin_and_high_value_need_finance(f, changes):
    v = f.draft(**changes)["id"]
    assert ok(f.sales.post(f"/ops/quotes/{v}/submit"))["approval_reasons"]
    assert f.ops_manager.post(f"/ops/quotes/{v}/approve", json={}).status_code == 403
    ok(f.finance.post(f"/ops/quotes/{v}/approve", json={}))


def test_customer_sees_nothing_before_approval(f):
    v = f.draft()["id"]
    ok(f.sales.post(f"/ops/quotes/{v}/submit"))
    assert f.customer.get("/portal/quotes").json() == []
    assert f.customer.get(f"/portal/quotes/{v}").status_code == 404
    assert f.decide(v).status_code == 404


def test_rejection_returns_a_draft_with_the_reason(f):
    v = f.draft()["id"]
    ok(f.sales.post(f"/ops/quotes/{v}/submit"))
    assert f.sales.put(f"/ops/quotes/{v}", json=f.version_data()).status_code == 409
    r = ok(f.ops_manager.post(f"/ops/quotes/{v}/reject", json={"note": "Raise freight"}))
    assert (r["status"], r["review_note"]) == ("draft", "Raise freight")
    ok(f.sales.put(f"/ops/quotes/{v}", json=f.version_data(freight_price="200")))


def test_supplier_name_is_blocked_from_customer_text(f):
    f.offer()
    v = f.draft(assumptions=f"Ships from {SUPPLIER.upper()}.")["id"]
    r = f.sales.post(f"/ops/quotes/{v}/submit")
    assert r.status_code == 422 and r.json()["error"]["code"] == "private_text"


def test_supplier_request_message_does_not_name_the_customer(f, db):
    f.offer()
    m = db.scalar(select(OutboundMessage).where(OutboundMessage.event == "supplier_request"))
    assert "Customer A" not in json.dumps(m.vars) and "Water pump" in m.vars["items"]


def test_accepting_twice_or_at_once_creates_one_order(f, db):
    v = f.sent()
    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(lambda _: f.decide(v), range(6)))
    assert {r.status_code for r in results} == {200}
    assert len({r.json()["order"]["id"] for r in results}) == 1
    assert db.scalar(select(func.count(Order.id))) == 1


def test_accepted_version_is_frozen_in_the_database(f, db):
    v = f.sent()
    ok(f.decide(v, po_number="PO-1"))
    row = db.get(QuoteVersion, uuid.UUID(v))
    assert row.snapshot["po_number"] == "PO-1" and row.snapshot_hash
    for sql in ("UPDATE quote_versions SET total = 1", "UPDATE quote_lines SET unit_price = 1", "DELETE FROM quote_lines"):
        with pytest.raises(DBAPIError, match="frozen"):
            db.execute(text(sql))
        db.rollback()


def test_new_version_replaces_the_old_one_and_kills_its_link(f, world):
    first = f.sent()
    old = ok(f.sales.post(f"/ops/quotes/{first}/link"))["url"].rsplit("/", 1)[1]
    ok(f.decide(first, "revision_requested", comment="Cheaper please"))
    second = f.sent(freight_price="0")
    assert world.anon.get(f"/public/quotes/{old}").status_code == 410
    assert f.decide(first).status_code == 409
    assert ok(f.decide(second))["order"]


def test_secure_link_shows_and_accepts_without_an_account(f, world):
    v = f.sent()
    token = ok(f.sales.post(f"/ops/quotes/{v}/link"))["url"].rsplit("/", 1)[1]
    assert COST not in world.anon.get(f"/public/quotes/{token}").text
    data = {"decision": "accepted", "name": "Ann", "email": "ann@example.com", "po_number": "PO-9"}
    r = ok(world.anon.post(f"/public/quotes/{token}/decision", data={"payload": json.dumps(data)},
                           files=[("files", ("po.pdf", b"%PDF-1.4 po"))]))
    assert r["order"]["ref"].startswith("ORD-")
    docs = ok(f.customer.get(f"/portal/orders/{r['order']['id']}"))["documents"]
    assert [d["filename"] for d in docs] == ["po.pdf"]
    assert world.anon.get("/public/quotes/" + "0" * 32 + "." + "0" * 64).status_code == 410


def test_expired_quote_cannot_be_accepted(f, db):
    v = f.sent()
    db.execute(text("UPDATE quote_versions SET valid_until = :d"), {"d": day(-2)})
    db.commit()
    r = f.decide(v)
    assert r.status_code == 409 and r.json()["error"]["code"] == "quote_expired"


def test_customer_user_and_other_tenant_cannot_accept(f, world):
    v = f.sent()
    assert f.decide(v, client=world.login(f.org, "customer_user")).status_code == 403
    other = world.login(world.org("B"), "customer_admin")
    assert f.decide(v, client=other).status_code == 404
    assert other.get(f"/portal/quotes/{v}").status_code == 404


def test_decline_closes_the_request(f):
    ok(f.decide(f.sent(), "declined", comment="Too slow"))
    assert ok(f.sales.get(f"/ops/rfqs/{f.rfq_id}"))["status"] == "lost"


@pytest.mark.parametrize("role", ["warehouse", "support"])
def test_costs_and_suppliers_are_hidden_from_other_staff(f, role):
    f.offer()
    v = f.draft()["id"]
    c = getattr(f, role)
    for path in ("/ops/suppliers", f"/ops/rfqs/{f.rfq_id}/supplier-requests", f"/ops/quotes/{v}", "/ops/quotes"):
        assert c.get(path).status_code == 403


def test_link_tokens_never_reach_the_logs(f, world, caplog):
    import logging

    token = ok(f.sales.post(f"/ops/quotes/{f.sent()}/link"))["url"].rsplit("/", 1)[1]
    caplog.clear()
    with caplog.at_level(logging.DEBUG):
        ok(world.anon.get(f"/public/quotes/{token}"))
    assert token not in " ".join(r.getMessage() for r in caplog.records if r.name.startswith("upkeep"))
    assert logging.getLogger("uvicorn.access").disabled


def test_quote_ready_message_carries_a_working_link(f, world):
    from test_accounts import outbox, token_from
    f.sent()
    jobs.drain()
    message = next(m for m in outbox(f.customer.email) if "is ready" in m["subject"])
    assert world.anon.get(f"/public/quotes/{token_from(message)}").status_code == 200
