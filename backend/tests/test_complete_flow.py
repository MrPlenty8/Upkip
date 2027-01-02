"""From enquiry to a signed-for delivery, for a customer who never makes an account."""

import json
import re

import pytest
from conftest import anonymous, ok
from flow import COST, SECRETS, Flow, day, key
from sqlalchemy import select
from test_website import SECRET, message, send

from app import jobs
from app.config import get_settings
from app.models.core import OutboundMessage
from app.services.notify import text_of

BANK = "Example Bank, account 123456, branch 000000"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


@pytest.fixture(autouse=True)
def connected(monkeypatch):
    monkeypatch.setattr(get_settings(), "intake_secret", SECRET)


def profile(admin, **changes) -> dict:
    return ok(admin.put("/ops/business", json={"company_name": "Upkip (Pty) Ltd", "bank_details": BANK,
                                               "quote_terms": "Pay before delivery.", "markup_pct": "25.00"} | changes))


def latest(db, event: str) -> tuple[OutboundMessage, str]:
    db.expire_all()
    m = db.scalar(select(OutboundMessage).where(OutboundMessage.event == event).order_by(OutboundMessage.created_at.desc()))
    return m, text_of(db, m)[1]


def link(db, event: str) -> str:
    """The last part of the address in the newest message of this kind."""
    return re.search(r"http\S+", latest(db, event)[1]).group(0).split("/", 3)[3]


def quote_body(draft: dict, **line) -> dict:
    keep = ("fulfillment_mode", "currency", "valid_until", "expected_delivery", "assumptions", "internal_notes",
            "freight_cost", "freight_price")
    lines = [{k: v for k, v in li.items() if k != "source"} | line for li in draft["lines"]]
    return {k: draft[k] for k in keep} | {"lines": lines}


def website_order(world, db) -> dict:
    """An enquiry, quoted in one step and accepted from the link."""
    admin = world.staff("admin")
    profile(admin)
    ok(send(message()), 201)
    [row] = ok(admin.get("/ops/rfqs"))
    draft = ok(admin.get(f"/ops/rfqs/{row['id']}/quote-draft"))
    sent = ok(admin.post(f"/ops/rfqs/{row['id']}/quote-versions?send=true",
                         json=quote_body(draft, unit_cost=COST, unit_price="120")), 201)
    assert sent["status"] == "sent"
    token = link(db, "quote_ready").removeprefix("q/")
    anon = anonymous()
    page = ok(anon.get(f"/public/quotes/{token}"))
    assert page["seller"]["company_name"] == "Upkip (Pty) Ltd"
    assert "bank" not in json.dumps(page).lower()
    accepted = ok(anon.post(f"/public/quotes/{token}/decision", data={"payload": json.dumps(
        {"decision": "accepted", "name": "Ann Buyer", "email": "ann@mine.example"})}))
    jobs.drain()
    return ok(admin.get(f"/ops/orders/{accepted['order']['id']}"))


def everything(admin, order, **body):
    return admin.post(f"/ops/orders/{order['id']}/send-everything", json=body)


def driver_token(order) -> str:
    return order["shipments"][-1]["driver"]["url"].rsplit("/", 1)[1]


def drive(token, status, files=None, request_key=None, **body):
    return anonymous().post(f"/public/driver/{token}/updates", files=files, data={"payload": json.dumps(
        {"status": status, "request_key": request_key or key()} | body)})


def test_the_whole_journey_without_an_account(world, db):
    admin = world.staff("admin")
    profile(admin)
    order = website_order(world, db)
    code = order["tracking_code"]
    assert link(db, "quote_accepted") == f"t/{code}"

    # The invoice went out by itself, with the details to pay into.
    invoice = ok(anonymous().get(f"/public/invoices/{link(db, 'invoice_issued').removeprefix('i/')}"))
    assert (invoice["seller"]["bank_details"], invoice["total"]) == (BANK, order["total"])

    # One step sends it with our own driver, and the customer hears once.
    order = ok(everything(admin, order, driver_name="Sipho", driver_phone="+27831112222"), 201)
    shipment = order["shipments"][0]
    assert (shipment["tracking_number"], shipment["driver"]["name"], order["status"]) == (code, "Sipho", "open")
    assert not [t for t in order["tasks"] if t["status"] in ("open", "blocked")]
    jobs.drain()
    assert link(db, "order_dispatched") == f"t/{code}"
    assert db.scalar(select(OutboundMessage).where(OutboundMessage.event == "order_packed")) is None

    token = driver_token(order)
    view = anonymous().get(f"/public/driver/{token}")
    assert ok(view)["contact_phone"] == "+27821234567"
    assert not any(s in view.text for s in (*SECRETS, "120", "total", "price"))
    ok(drive(token, "out_for_delivery", location="Kitwe"), 201)
    jobs.drain()
    assert latest(db, "out_for_delivery")
    assert drive(token, "delivered").status_code == 422
    ok(drive(token, "delivered", received_by="Mr Banda", files=[("files", ("door.png", PNG, "image/png"))]), 201)
    jobs.drain()

    order = ok(admin.get(f"/ops/orders/{order['id']}"))
    shipment = order["shipments"][0]
    assert (order["status"], shipment["received_by"], len(shipment["documents"])) == ("delivered", "Mr Banda", 1)
    assert [e["source"] for e in shipment["tracking"]] == ["staff", "driver", "driver"]
    done = ok(anonymous().get(f"/public/driver/{token}"))
    assert (done["delivered"], done["address"], done["contact_phone"]) == (True, "", None)
    assert drive(token, "exception", note="late").status_code == 409

    # Paid and delivered: the order closes although its quiet ticket was never answered.
    ok(admin.post(f"/ops/invoices/{invoice['id']}/payments", json={"amount": invoice["total"], "reference": "EFT 1"}), 201)
    jobs.drain()
    order = ok(admin.get(f"/ops/orders/{order['id']}"))
    assert (order["status"], order["tickets"][0]["status"]) == ("closed", "resolved")


def test_tracking_shows_progress_and_nothing_private(world, db):
    admin = world.staff("admin")
    profile(admin)
    order = website_order(world, db)
    code = order["tracking_code"]
    ok(everything(admin, order, carrier="RoadFreight", tracking_number="RF-9"), 201)
    anon = anonymous()
    for typed in (code, code.lower(), code.replace("-", " "), code[4:], f"{code}-2"):
        assert ok(anon.get(f"/public/track/{typed}"))["ref"] == order["ref"]
    body = anon.get(f"/public/track/{code}").text
    assert "RF-9" in body
    for secret in (*SECRETS, "Ann", "120", "total", "address", BANK):
        assert secret not in body, secret
    for wrong in ("TRK-22222-22222", "UPK-2027-AB12", order["ref"], "x"):
        assert anon.get(f"/public/track/{wrong}").status_code == 404
    assert [anon.get("/public/track/TRK-22222-22222").status_code for _ in range(60)][-1] == 429


def test_every_order_has_a_quiet_ticket_that_opens_when_the_customer_writes(world, db):
    admin = world.staff("admin")
    order = website_order(world, db)
    [ticket] = order["tickets"]
    assert ticket["status"] == "following"
    assert ok(admin.get("/ops/tickets")) == []
    assert [t["ref"] for t in ok(admin.get("/ops/tickets?status=following"))] == [ticket["ref"]]
    assert not [i for i in ok(admin.get("/ops/queue")) if i["area"] == "Support"]

    anon = anonymous()
    sent = ok(anon.post(f"/public/track/{order['tracking_code']}/messages", json={"name": "Ann", "body": "Where is it?"}), 201)
    assert sent == {"ref": ticket["ref"]}
    assert "Where is it?" not in anon.get(f"/public/track/{order['tracking_code']}").text
    [row] = ok(admin.get("/ops/tickets"))
    assert (row["status"], row["sla"]["next_action"]) == ("open", "Send a first reply")

    # The answer comes with a link that opens this conversation only.
    ok(admin.post(f"/ops/tickets/{ticket['id']}/messages", json={"body": "On its way today."}), 201)
    ok(admin.post(f"/ops/tickets/{ticket['id']}/messages", json={"body": "SENTINEL note", "internal": True}), 201)
    token = link(db, "ticket_reply").removeprefix("m/")
    talk = ok(anon.get(f"/public/conversations/{token}"))
    assert [m["body"] for m in talk["messages"]] == ["Where is it?", "On its way today."]
    ok(anon.post(f"/public/conversations/{token}/messages", json={"body": "Thank you"}), 201)
    assert ok(admin.get(f"/ops/tickets/{ticket['id']}"))["messages"][-1]["body"] == "Thank you"
    assert anon.get(f"/public/invoices/{token}").status_code == 410
    assert anon.get(f"/public/driver/{token}").status_code == 410


def test_a_question_about_a_request_is_answered_from_the_link(world, db):
    admin = world.staff("admin")
    ok(send(message()), 201)
    [row] = ok(admin.get("/ops/rfqs"))
    ok(admin.post(f"/ops/rfqs/{row['id']}/request-info", json={"body": "Which size?"}))
    token = link(db, "rfq_info_needed").removeprefix("m/")
    assert ok(anonymous().get(f"/public/conversations/{token}"))["messages"][0]["body"] == "Which size?"
    ok(anonymous().post(f"/public/conversations/{token}/messages", json={"body": "M12"}), 201)
    after = ok(admin.get(f"/ops/rfqs/{row['id']}"))
    assert (after["status"], after["messages"][-1]["author"], after["messages"][-1]["from_customer"]) == ("new", "Ann Buyer", True)


def test_a_customer_with_a_login_is_sent_to_the_portal(world, db):
    f = Flow(world)
    f.order()
    assert link(db, "quote_accepted") == f"portal/orders/{f.order_id}"


def test_quotes_fill_themselves_in(world):
    f = Flow(world)
    profile(f.admin, freight_price="80", delivery_days=3)
    f.rfq()
    url = f"/ops/rfqs/{f.rfq_id}/quote-draft"
    new = ok(f.admin.get(url))
    assert (new["lines"][0]["unit_cost"], new["lines"][0]["unit_price"], new["assumptions"]) == (None, None, "Pay before delivery.")
    assert (new["freight_price"], new["valid_until"], new["expected_delivery"]) == ("80.00", day(14), day(3))

    f.offer()
    offered = ok(f.admin.get(url))
    assert (offered["lines"][0]["unit_cost"], offered["lines"][0]["unit_price"]) == ("73.1900", "91.49")
    assert (offered["lines"][0]["supplier_request_id"], offered["expected_delivery"]) == (f.offer_id, day(13))

    version = f.sent(fulfillment_mode="procure")
    ok(f.decide(version, "revision_requested", comment="Cheaper please"))
    again = ok(f.admin.get(url))
    assert (again["lines"][0]["unit_price"], again["lines"][0]["source"]) == ("120.0000", "From version 1")

    f.rfq()  # the same item for a later request
    later = ok(f.admin.get(f"/ops/rfqs/{f.rfq_id}/quote-draft"))
    assert (later["lines"][0]["unit_price"], later["lines"][0]["source"]) == ("120.0000", "Same price as last time")
    assert f.customer.get(url).status_code == 403


def test_a_low_margin_still_waits_for_a_second_look(world, db):
    f = Flow(world)
    f.stock(50)
    f.rfq()
    url = f"/ops/rfqs/{f.rfq_id}/quote-versions?send=true"
    held = ok(f.admin.post(url, json=f.version_data(line={"unit_price": "74"}, freight_price="50")), 201)
    assert (held["status"], held["needs_exception_approval"]) == ("pending_approval", True)
    assert db.scalar(select(OutboundMessage).where(OutboundMessage.event == "quote_ready")) is None
    ok(f.admin.post(f"/ops/quotes/{held['id']}/approve", json={}))


def test_naming_a_supplier_stops_the_send_and_saves_nothing(world):
    f = Flow(world)
    f.stock(50)
    f.rfq()
    f.offer()
    url = f"/ops/rfqs/{f.rfq_id}/quote-versions"
    assert f.admin.post(f"{url}?send=true", json=f.version_data(assumptions="From Zanzicorp Secret Supply")).status_code == 422
    assert ok(f.admin.get(url)) == []


def test_without_bank_details_the_invoice_waits(world):
    f = Flow(world)
    f.order()
    jobs.drain()
    [invoice] = ok(f.admin.get("/ops/invoices"))
    assert invoice["status"] == "draft"
    ok(f.admin.post(f"/ops/orders/{f.order_id}/cancel", json={"reason": "changed their mind"}))
    [invoice] = ok(f.admin.get("/ops/invoices"))
    assert invoice["status"] == "void"
    assert f.get()["tickets"][0]["status"] == "resolved"


def test_invoices_can_wait_for_delivery(world):
    f = Flow(world)
    profile(f.admin, invoice_when="delivered")
    f.order()
    jobs.drain()
    assert ok(f.admin.get("/ops/invoices")) == []
    ok(f.track(f.shipped(), "delivered"), 201)
    jobs.drain()
    assert [i["status"] for i in ok(f.admin.get("/ops/invoices"))] == ["issued"]


def test_sending_everything_uses_stock_and_purchase_orders_properly(world):
    f = Flow(world)
    f.order(stock=4)
    assert everything(f.admin, f.get(), carrier="Road").status_code == 409
    assert f.get()["lines"][0]["picked"] == "0.000"
    ok(f.adjust(f.item, 20))
    jobs.drain()
    ok(f.pick())
    ok(f.pack("6"), 201)
    order = ok(everything(f.admin, f.get(), carrier="Road", tracking_number="R1", weight_kg="3.5"), 201)
    assert order["lines"][0]["shipped"] == "10.000"
    assert sorted(p["weight_kg"] for p in order["packages"]) == ["12.500", "3.500"]
    [stock] = ok(f.admin.get("/ops/inventory"))
    assert (stock["on_hand"], stock["reserved"]) == ("14.000", "0.000")
    assert everything(f.admin, order, carrier="Road").status_code == 409

    bought = Flow(world, "Customer B")
    bought.order(mode="procure")
    jobs.drain()
    po = bought.get()["purchase_orders"][0]["id"]
    ok(bought.admin.post(f"/ops/purchase-orders/{po}/send"))
    order = ok(everything(bought.admin, bought.get(), carrier="Road"), 201)
    assert (order["purchase_orders"][0]["status"], order["lines"][0]["shipped"]) == ("received", "10.000")

    unsent = Flow(world, "Customer C")
    unsent.order(mode="procure")
    jobs.drain()
    order = ok(everything(unsent.admin, unsent.get(), carrier="Road"), 201)
    assert (order["purchase_orders"][0]["status"], order["lines"][0]["shipped"]) == ("cancelled", "10.000")
    recon = ok(unsent.admin.get("/ops/reconciliation"))
    assert recon["stock"] == []


def test_driver_links_can_be_replaced_and_repeat_taps_count_once(world, db):
    f = Flow(world)
    f.order()
    order = ok(everything(f.admin, f.get(), driver_name="Sipho"), 201)
    shipment, first = order["shipments"][0]["id"], driver_token(order)
    order = ok(f.admin.post(f"/ops/shipments/{shipment}/driver", json={"driver_name": "Thabo", "driver_phone": "+27831112222"}))
    second = driver_token(order)
    assert anonymous().get(f"/public/driver/{first}").status_code == 410
    assert drive(first, "delivered", received_by="X").status_code == 410

    tap = key()
    ok(drive(second, "in_transit", request_key=tap), 201)
    assert len(ok(drive(second, "in_transit", request_key=tap), 201)["events"]) == 2

    assert drive(second, "exception").status_code == 422
    f.offer_supplier = ok(f.admin.get("/ops/suppliers"))[0]["name"]
    ok(drive(second, "exception", note="Flat tyre", location=f.offer_supplier), 201)
    order = f.get()
    assert order["shipments"][0]["tracking"][-1]["location"] == ""
    assert f.offer_supplier not in f.customer.get(f"/portal/orders/{f.order_id}").text

    ok(f.admin.post(f"/ops/shipments/{shipment}/driver/stop"))
    assert anonymous().get(f"/public/driver/{second}").status_code == 410


def test_only_staff_see_or_change_company_details(world):
    f = Flow(world)
    assert ok(f.admin.get("/ops/business"))["company_name"] == "Upkip"
    saved = profile(f.admin, quote_valid_days=7)
    assert ok(f.admin.get("/ops/business")) | {"freight_price": "0"} == saved
    assert f.customer.get("/ops/business").status_code == 403
    assert f.customer.put("/ops/business", json=saved).status_code == 403
    assert "business.changed" in f.admin.get("/ops/audit").text
    assert "123456" not in f.admin.get("/ops/audit").text
