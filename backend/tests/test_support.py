import json
from datetime import UTC, datetime, timedelta

import pytest
from conftest import anonymous, ok
from flow import NOTE, SUPPLIER, Flow, active_tasks, day, key
from sqlalchemy import func, select, text, update

from app import jobs
from app.clock import add_business_minutes, now
from app.models.core import ConsentEvent, Job, OutboundMessage, PortalNotice, StaffAlert
from app.models.support import Payment
from app.security import reply_code, webhook_signature
from app.services import sweeps


@pytest.fixture
def f(world):
    return Flow(world)


def open_ticket(client, **data) -> dict:
    data = {"category": "other", "subject": "Help", "body": "Hello"} | data
    return ok(client.post("/portal/tickets", data={"payload": json.dumps(data)}), 201)


def hook(kind, signature=None, **payload):
    raw = json.dumps({"external_id": key()} | payload).encode()
    r = anonymous().post(f"/webhooks/{kind}", content=raw, headers={"X-Upkeep-Signature": signature or webhook_signature(raw)})
    jobs.drain()
    return r


def text_in(f, body, sender, channel="whatsapp", **kw):
    return hook("message", channel=channel, body=body, **{"from": sender}, **kw)


# Tickets

def test_ticket_conversation_and_resolution(f, db):
    t = open_ticket(f.customer)["id"]
    row = ok(f.support.get("/ops/tickets"))[0]
    assert row["assignee_id"] == f.support.user_id and row["sla"]["next_action"] == "Send a first reply"
    ok(f.support.post(f"/ops/tickets/{t}/messages", json={"body": NOTE, "internal": True}), 201)
    ok(f.support.post(f"/ops/tickets/{t}/messages", json={"body": "Which order?", "wait_for_customer": True}), 201)
    mine = ok(f.customer.get(f"/portal/tickets/{t}"))
    assert mine["status_label"] == "Waiting for you" and [m["body"] for m in mine["messages"]] == ["Hello", "Which order?"]
    assert mine["messages"][1]["author"] == "Upkeep support"
    ok(f.customer.post(f"/portal/tickets/{t}/messages", json={"body": "The last one"}), 201)
    assert f.support.post(f"/ops/tickets/{t}/resolve", json={"code": "answered"}).status_code == 422
    ok(f.support.post(f"/ops/tickets/{t}/resolve", json={"code": "answered", "summary": "Explained"}))
    assert ok(f.customer.get(f"/portal/tickets/{t}"))["resolution_summary"] == "Explained"
    assert ok(f.customer.post(f"/portal/tickets/{t}/messages", json={"body": "Not fixed"}), 201)["status"] == "open"
    replies = db.scalar(select(func.count()).where(OutboundMessage.event == "ticket_reply"))
    assert replies == 1  # the internal note sent nothing


def test_reply_naming_a_supplier_is_refused(f):
    f.rfq()
    f.offer()
    t = open_ticket(f.customer)["id"]
    assert f.support.post(f"/ops/tickets/{t}/messages", json={"body": f"Ask {SUPPLIER}"}).status_code == 422


def test_supplier_names_are_refused_wherever_staff_write_to_customers(f):
    f.order()
    s = f.shipped()
    order = f"/ops/orders/{f.order_id}"
    assert f.track(s, "in_transit", location=f"{SUPPLIER} depot").status_code == 422
    c = ok(f.support.post("/ops/exceptions", json={"kind": "other", "description": "x", "order_id": f.order_id}), 201)["id"]
    assert f.support.post(f"/ops/exceptions/{c}/notify-customer", json={"body": f"{SUPPLIER} is late"}).status_code == 422
    assert ok(f.ops_manager.get(order))["shipments"][0]["status"] == "dispatched"
    f.rfq()
    assert f.sales.post(f"/ops/rfqs/{f.rfq_id}/request-info", json={"body": f"Is {SUPPLIER} fine?"}).status_code == 422


def test_ticket_can_point_at_a_line_shipment_or_package(f):
    f.order()
    f.shipped()
    mine = f.mine()
    shipment = mine["shipments"][0]
    for field, value in (("order_line_id", mine["lines"][0]["id"]), ("shipment_id", shipment["id"]),
                         ("package_id", shipment["packages"][0]["id"])):
        t = open_ticket(f.customer, order_id=f.order_id, **{field: value})
        assert t["about"], field
        assert ok(f.support.get(f"/ops/tickets/{t['id']}"))["about"] == t["about"]


def test_ticket_cannot_point_at_another_customers_order(f, world):
    f.order()
    other = world.login(world.org("B"), "customer_admin")
    r = other.post("/portal/tickets", data={"payload": json.dumps(
        {"category": "delivery", "subject": "x", "body": "x", "order_id": f.order_id})})
    assert r.status_code == 422
    t = open_ticket(f.customer, order_id=f.order_id)["id"]
    assert other.get(f"/portal/tickets/{t}").status_code == 404
    assert other.post(f"/portal/tickets/{t}/messages", json={"body": "x"}).status_code == 404


def test_business_hours_skip_nights_and_weekends():
    friday_1630 = datetime(2027, 1, 8, 14, 30, tzinfo=UTC)  # 16:30 in Johannesburg
    assert add_business_minutes(friday_1630, 60) == datetime(2027, 1, 11, 6, 30, tzinfo=UTC)
    saturday = datetime(2027, 1, 9, 10, 0, tzinfo=UTC)
    assert add_business_minutes(saturday, 30) == datetime(2027, 1, 11, 6, 30, tzinfo=UTC)


def test_sla_breach_alerts_once(f, db):
    t = open_ticket(f.customer)["id"]
    db.execute(text("UPDATE tickets SET first_response_due = now() - interval '1 minute'"))
    db.commit()
    sweeps.run_all()
    sweeps.run_all()
    assert db.scalar(select(func.count()).where(StaffAlert.kind == "sla_breached", StaffAlert.entity_id == t)) == 1
    assert ok(f.support.get("/ops/tickets"))[0]["sla"]["state"] == "breached"


# Inbound messages

def test_unsigned_or_wrongly_signed_webhooks_are_rejected(db, world):
    assert hook("message", signature="0" * 64, channel="sms", body="x").status_code == 401
    assert hook("payment", signature="bad").status_code == 401
    assert db.scalar(select(func.count(Job.id))) == 0


def test_reply_with_secure_code_joins_the_ticket_once(f):
    t = open_ticket(f.customer)
    k = key()
    for _ in range(2):
        text_in(f, f"Any news? {reply_code(t['ref'])}", "+243810000001", external_id=k)
    messages = ok(f.customer.get(f"/portal/tickets/{t['id']}"))["messages"]
    assert [m["body"].startswith("Any news?") for m in messages] == [False, True]


def test_ticket_number_alone_needs_a_known_sender(f):
    t = open_ticket(f.customer)
    text_in(f, f"Update {t['ref']}", "stranger@example.com", channel="email")
    text_in(f, f"{t['ref']}-{'0' * 16} forged code", "+243810000001")
    assert len(ok(f.customer.get(f"/portal/tickets/{t['id']}"))["messages"]) == 1
    assert len(ok(f.support.get("/ops/inbox"))) == 2
    text_in(f, f"Update {t['ref']}", f.customer.email, channel="email")
    assert len(ok(f.customer.get(f"/portal/tickets/{t['id']}"))["messages"]) == 2


def test_known_sender_without_ticket_goes_to_the_inbox_for_a_person(f):
    text_in(f, "Where is my order?", f.customer.email, channel="email")
    row = ok(f.support.get("/ops/inbox"))[0]
    assert row["possible_customer"]["id"] == f.org
    assert ok(f.customer.get("/portal/tickets")) == []
    ref = ok(f.support.post(f"/ops/inbox/{row['id']}/attach", json={"org_id": f.org}))["ref"]
    assert ok(f.customer.get("/portal/tickets"))[0]["ref"] == ref
    assert f.support.post(f"/ops/inbox/{row['id']}/attach", json={"org_id": f.org}).status_code == 409


def test_stop_and_start_change_consent_with_history(f, db):
    ok(f.customer.patch("/auth/me", json={"phone": "+27821234567", "preferred_channel": "whatsapp"}))
    ok(f.customer.post("/auth/me/consent", json={"channel": "whatsapp", "opted_in": True}))
    for word, expected in ((" Stop. ", False), ("START", True)):
        text_in(f, word, "+27821234567")
        assert ok(f.customer.get("/auth/me"))["consents"]["whatsapp"] is expected
    history = db.scalars(select(ConsentEvent.source).where(ConsentEvent.channel == "whatsapp").order_by(ConsentEvent.created_at))
    assert list(history) == ["portal", "stop_reply", "start_reply"]


# Integration failures

def test_carrier_events_update_the_shipment_once(f):
    f.order()
    f.shipped()
    k = key()
    for _ in range(2):
        hook("tracking", external_id=k, tracking_number="TRACK-1", status="in_transit", occurred_at=now().isoformat(), location="Lusaka")
    assert [e["status"] for e in f.get()["shipments"][0]["tracking"]].count("in_transit") == 1
    assert f.mine()["status_label"] == "In transit"


def test_malformed_event_is_kept_in_the_failure_queue_and_can_be_replayed(f, db):
    f.order()
    f.shipped()
    hook("tracking", tracking_number="TRACK-1", status="teleported", occurred_at=now().isoformat())
    failure = ok(f.ops_manager.get("/ops/failures"))[0]
    assert failure["about"]["payload"]["status"] == "teleported" and failure["owner_role"] == "warehouse"
    assert ok(f.ops_manager.get("/ops/reconciliation"))["integration_events"]
    assert f.support.post(f"/ops/failures/{failure['id']}/retry").status_code == 403
    db.execute(text("""UPDATE integration_events SET payload = jsonb_set(payload, '{status}', '"in_transit"')"""))
    db.commit()
    ok(f.ops_manager.post(f"/ops/failures/{failure['id']}/retry"), 202)
    jobs.drain()
    assert f.mine()["status_label"] == "In transit" and ok(f.ops_manager.get("/ops/failures")) == []


def test_event_for_unknown_tracking_number_is_retried_before_failing(f, db):
    hook("tracking", tracking_number="NOPE", status="in_transit", occurred_at=now().isoformat())
    job = db.scalar(select(Job).where(Job.kind == "process_event"))
    assert (job.status, job.attempts) == ("queued", 1)
    for _ in range(4):
        db.execute(update(Job).values(run_at=now()))
        db.commit()
        jobs.drain()
    db.expire_all()
    assert db.get(Job, job.id).status == "dead"
    ok(f.ops_manager.post(f"/ops/failures/{job.id}/dismiss", json={"note": "not ours"}), 204)


def test_delivery_receipt_updates_message(f, db):
    open_ticket(f.customer)
    jobs.drain()
    m = db.scalar(select(OutboundMessage).where(OutboundMessage.event == "ticket_opened"))
    hook("receipt", message_id=m.provider_message_id, status="delivered")
    db.expire_all()
    assert db.get(OutboundMessage, m.id).status == "delivered"


# Returns

def test_return_from_request_to_refund(f):
    f.delivered()
    line = f.mine()["lines"][0]["id"]

    def ask(quantity):
        return f.customer.post(f"/portal/orders/{f.order_id}/returns", json={"reason": "Broken", "lines": [{"order_line_id": line, "quantity": quantity}]})

    assert ask("11").status_code == 422
    ok(ask("4"), 201)
    assert ask("7").status_code == 422  # only 6 left
    r = ok(f.support.get("/ops/returns"))[0]
    rid = r["id"]
    assert f.warehouse.post(f"/ops/returns/{rid}/receive").status_code == 409
    assert f.warehouse.post(f"/ops/returns/{rid}/decide", json={"approve": True, "note": "x"}).status_code == 403
    ok(f.support.post(f"/ops/returns/{rid}/decide", json={"approve": True, "note": "Send to our depot"}))
    assert active_tasks(f.get()) == {"inspect_return": "open"}
    ok(f.warehouse.post(f"/ops/returns/{rid}/receive"))
    ok(f.warehouse.post(f"/ops/returns/{rid}/inspect", json={"note": NOTE, "lines": [{"line_id": r["lines"][0]["id"], "disposition": "restock"}]}))
    assert active_tasks(f.get()) == {}
    stock = next(i for i in ok(f.warehouse.get("/ops/inventory")) if i["id"] == f.item)
    assert stock["on_hand"] == "44.000"
    ok(f.support.post(f"/ops/returns/{rid}/resolve", json={"resolution": "refund", "note": "Refund approved"}))
    mine = f.mine()["returns"][0]
    assert (mine["resolution"], mine["note"]) == ("refund", "Refund approved") and "SENTINEL" not in json.dumps(mine)
    assert "refund_due" in [a["kind"] for a in ok(f.finance.get("/ops/alerts"))]


def test_return_before_delivery_is_refused(f):
    f.order()
    line = f.mine()["lines"][0]["id"]
    r = f.customer.post(f"/portal/orders/{f.order_id}/returns", json={"reason": "x", "lines": [{"order_line_id": line, "quantity": "1"}]})
    assert r.status_code == 409


# Exceptions

def test_exception_needs_owner_action_and_can_tell_the_customer(f):
    f.order()
    c = ok(f.warehouse.post("/ops/exceptions", json={"kind": "late_dispatch", "description": NOTE, "order_id": f.order_id}), 201)
    assert all(c[k] for k in ("owner_role", "next_action", "communication_plan", "due_at", "severity"))
    ok(f.support.post(f"/ops/exceptions/{c['id']}/notify-customer", json={"body": "One more day needed"}))
    timeline = json.dumps(f.mine()["timeline"])
    assert "One more day needed" in timeline and "SENTINEL" not in timeline and c["ref"] not in timeline
    ok(f.support.post(f"/ops/exceptions/{c['id']}/resolve", json={"resolution": "shipped"}))


# Invoices

@pytest.fixture
def invoice(f):
    f.order()
    ok(f.finance.post(f"/ops/orders/{f.order_id}/invoice", json={"due_date": day(30)}), 201)
    assert ok(f.customer.get("/portal/invoices")) == []  # drafts stay private
    i = ok(f.finance.get("/ops/invoices"))[0]["id"]
    ok(f.finance.post(f"/ops/invoices/{i}/issue"))
    jobs.drain()
    return i


def pay_url(f, invoice) -> str:
    return ok(f.customer.get(f"/portal/invoices/{invoice}"))["payment_url"].rsplit("/", 1)[1]


def test_practice_payment_marks_invoice_paid_once(f, invoice, db):
    link = pay_url(f, invoice)
    for _ in range(2):
        ok(anonymous().post(f"/public/practice-payments/{link}"), 202)
        jobs.drain()
    assert ok(f.customer.get(f"/portal/invoices/{invoice}"))["status"] == "paid"
    assert db.scalar(select(func.count(Payment.id))) == 1


@pytest.mark.parametrize("wrong", [{"amount": "1.00"}, {"currency": "USD"}])
def test_wrong_amount_or_currency_never_marks_paid(f, invoice, wrong):
    hook("payment", **({"link_id": pay_url(f, invoice), "amount": "1300.00", "currency": "ZAR"} | wrong))
    assert ok(f.customer.get(f"/portal/invoices/{invoice}"))["status"] == "issued"
    assert ok(f.finance.get("/ops/exceptions"))[0]["kind"] == "payment_mismatch"
    assert ok(f.finance.get("/ops/reconciliation"))["payments"]


def test_manual_part_payments(f, invoice):
    def pay(amount, ref):
        return f.finance.post(f"/ops/invoices/{invoice}/payments", json={"amount": amount, "reference": ref})
    assert ok(pay("300", "EFT-1"), 201)["outstanding"] == "1000.00"
    assert pay("300", "EFT-1").status_code == 409
    assert pay("1000.01", "EFT-2").status_code == 422
    assert ok(pay("1000", "EFT-2"), 201)["status"] == "paid"
    assert f.sales.post(f"/ops/invoices/{invoice}/payments", json={"amount": "1", "reference": "x"}).status_code == 403


def test_invoices_are_private_to_the_tenant_admin(f, invoice, world):
    assert world.login(f.org, "customer_user").get("/portal/invoices").status_code == 403
    assert world.login(world.org("B"), "customer_admin").get(f"/portal/invoices/{invoice}").status_code == 404


# Sweeps

def test_quote_reminder_then_expiry(f, db):
    f.stock(20)
    f.rfq()
    v = f.sent(valid_until=day(2))
    db.execute(text("UPDATE quote_versions SET approved_at = now() - interval '2 days'"))
    db.commit()
    sweeps.run_all()
    sweeps.run_all()
    assert db.scalar(select(func.count()).where(PortalNotice.title.contains("expires soon"))) == 1
    db.execute(text("UPDATE quote_versions SET valid_until = :d"), {"d": day(-2)})
    db.commit()
    sweeps.run_all()
    assert ok(f.customer.get(f"/portal/quotes/{v}"))["status"] == "expired"


def test_overdue_work_is_alerted_and_late_orders_become_exceptions(f, db):
    f.order()
    long_ago = now() - timedelta(days=10)
    db.execute(text("UPDATE tasks SET due_at = :t"), {"t": long_ago})
    db.execute(text("UPDATE orders SET promised_date = :d"), {"d": day(-3)})
    db.commit()
    for _ in range(2):
        sweeps.run_all()
    kinds = [a["kind"] for a in ok(f.ops_manager.get("/ops/alerts"))]
    assert kinds.count("task_overdue") == kinds.count("task_escalated") == 1
    assert [e["kind"] for e in f.get()["exceptions"]] == ["late_dispatch"]


def test_dashboard_shows_only_what_the_role_may_open(f):
    assert "failures" not in ok(f.support.get("/ops/dashboard"))
    assert "requests" not in ok(f.warehouse.get("/ops/dashboard"))
    assert "failures" in ok(f.ops_manager.get("/ops/dashboard"))
