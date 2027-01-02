"""WhatsApp by hand (ready messages) and through Meta's Cloud API. Nothing here leaves the machine."""

import hashlib
import hmac
import io
import json
import urllib.error
from urllib.parse import parse_qs, urlsplit

import pytest
from conftest import anonymous, ok
from flow import Flow
from sqlalchemy import select
from test_complete_flow import profile, website_order
from test_website import SECRET

from app import jobs
from app.config import Settings, get_settings
from app.models.core import OutboundMessage
from app.providers import PermanentError, TransientError
from app.providers import messages as providers
from app.providers.messages import CloudWhatsApp, Outgoing

APP_SECRET = "meta-app-secret"


@pytest.fixture
def use(monkeypatch):
    def change(**values):
        for k, v in values.items():
            monkeypatch.setattr(get_settings(), k, v)
    change(intake_secret=SECRET)
    return change


def cloud(use):
    use(email_provider="disabled", whatsapp_provider="cloud", whatsapp_phone_id="111", whatsapp_token="t0ken",
        whatsapp_app_secret=APP_SECRET, whatsapp_verify_token="check-me")


def test_by_hand_staff_get_a_link_with_the_text_filled_in(world, db, use):
    use(email_provider="disabled", whatsapp_provider="manual")
    admin = world.staff("admin")
    profile(admin)
    order = website_order(world, db)
    waiting = ok(admin.get("/ops/outbox"))
    assert {m["channel"] for m in waiting} == {"whatsapp"}
    accepted = next(m for m in waiting if "accepted" in m["subject"])
    url = urlsplit(accepted["url"])
    assert (url.netloc, url.path) == ("wa.me", "/27821234567")
    assert parse_qs(url.query)["text"] == [accepted["body"]]
    assert f"/t/{order['tracking_code']}" in accepted["body"]
    assert "Send the ready messages" in [i["action"] for i in ok(admin.get("/ops/queue"))]

    ok(admin.post(f"/ops/outbox/{accepted['id']}/sent"), 204)
    assert admin.post(f"/ops/outbox/{accepted['id']}/sent").status_code == 409
    for m in ok(admin.get("/ops/outbox")):
        ok(admin.post(f"/ops/outbox/{m['id']}/skip"), 204)
    assert ok(admin.get("/ops/outbox")) == []
    assert ok(admin.get("/ops/reconciliation"))["messages_without_receipt"] == []


def test_email_by_hand_never_lists_password_links(world, use):
    use(email_provider="manual", whatsapp_provider="manual")
    f = Flow(world)
    f.stock(50)
    f.rfq()
    jobs.drain()
    [mail] = ok(f.admin.get("/ops/outbox"))
    assert mail["url"].startswith(f"mailto:{f.customer.email}?subject=")
    anonymous().post("/auth/password/request", json={"email": f.customer.email})
    jobs.drain()
    assert len(ok(f.admin.get("/ops/outbox"))) == 1
    assert len(ok(f.admin.get("/ops/failures"))) == 1


def test_an_automatic_channel_goes_before_one_done_by_hand(world, db, use):
    use(email_provider="fake", whatsapp_provider="manual")
    website_order(world, db)
    assert ok(world.staff("admin").get("/ops/outbox")) == []


class Answer(io.BytesIO):
    status = 200


def test_the_cloud_message_follows_metas_format(use, monkeypatch):
    cloud(use)
    seen = []
    monkeypatch.setattr(providers._opener, "open",
                        lambda request, timeout: seen.append(request) or Answer(b'{"messages":[{"id":"wamid.1"}]}'))
    body = "Hello Ann,\n\nOrder ORD-1 is on its way.\nFollow it here: https://x.example/t/1\n\nReply STOP to stop WhatsApp updates."
    assert CloudWhatsApp().send(Outgoing("1", "whatsapp", "+27821234567", "s", body, "Ann")) == "wamid.1"
    [request] = seen
    assert request.full_url == "https://graph.facebook.com/v27.0/111/messages"
    assert request.get_header("Authorization") == "Bearer t0ken"
    sent = json.loads(request.data)
    assert (sent["to"], sent["type"], sent["template"]["name"]) == ("+27821234567", "template", "upkip_update")
    assert [p["text"] for p in sent["template"]["components"][0]["parameters"]] == [
        "Ann", "Order ORD-1 is on its way. Follow it here: https://x.example/t/1"]


@pytest.mark.parametrize(("status", "answer", "error"), [
    (400, {"error": {"code": 131026}}, PermanentError), (400, {"error": {"code": 130429}}, TransientError),
    (401, {"error": {"code": 190}}, PermanentError), (500, "oops", TransientError)])
def test_failures_are_retried_only_when_that_can_help(use, monkeypatch, status, answer, error):
    cloud(use)

    def refuse(request, timeout):
        raise urllib.error.HTTPError(request.full_url, status, "no", {}, io.BytesIO(json.dumps(answer).encode()))

    monkeypatch.setattr(providers._opener, "open", refuse)
    with pytest.raises(error) as caught:
        CloudWhatsApp().send(Outgoing("1", "whatsapp", "+27821234567", "s", "b", "Ann"))
    assert "t0ken" not in str(caught.value)


def hook(data, secret=APP_SECRET):
    raw = json.dumps(data).encode()
    sign = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return anonymous().post("/webhooks/whatsapp", content=raw, headers={"X-Hub-Signature-256": f"sha256={sign}"})


def event(**value) -> dict:
    return {"object": "whatsapp_business_account", "entry": [{"id": "1", "changes": [{"field": "messages", "value": value}]}]}


def text(body, sender="27821234567", message_id="wamid.in1", **extra) -> dict:
    return event(messages=[{"from": sender, "id": message_id, "type": "text", "text": {"body": body}} | extra])


def test_meta_can_check_the_address(world, use):
    asked = {"hub.mode": "subscribe", "hub.verify_token": "check-me", "hub.challenge": "42"}
    assert anonymous().get("/webhooks/whatsapp", params=asked).status_code == 404  # not switched on
    cloud(use)
    r = anonymous().get("/webhooks/whatsapp", params=asked)
    assert (r.status_code, r.text) == (200, "42")
    assert anonymous().get("/webhooks/whatsapp", params=asked | {"hub.verify_token": "guess"}).status_code == 403


def test_replies_and_receipts_find_their_way(world, db, use, monkeypatch):
    cloud(use)
    ids = iter(f"wamid.out{n}" for n in range(100))
    monkeypatch.setattr(providers._opener, "open", lambda request, timeout: Answer(
        json.dumps({"messages": [{"id": next(ids)}]}).encode()))
    admin = world.staff("admin")
    profile(admin)
    order = website_order(world, db)
    ok(admin.post(f"/ops/orders/{order['id']}/send-everything", json={"carrier": "Road", "tracking_number": "R1"}), 201)
    jobs.drain()
    ours = db.scalar(select(OutboundMessage).where(OutboundMessage.event == "order_dispatched"))
    assert (ours.channel, ours.status) == ("whatsapp", "accepted")

    assert hook(text("hi"), secret="wrong").status_code == 401
    receipt = event(statuses=[{"id": ours.provider_message_id, "status": s} for s in ("sent", "delivered", "read")])
    assert ok(hook(receipt)) == {"new": 2}
    assert ok(hook(receipt)) == {"new": 0}

    # Answering our message reaches the order's ticket. The same words from a stranger do not.
    ok(hook(text("When does it arrive?", context={"id": ours.provider_message_id})))
    ok(hook(text("Me too", sender="27820000000", message_id="wamid.in2", context={"id": ours.provider_message_id})))
    ok(hook(text("Just asking", message_id="wamid.in3")))
    jobs.drain()
    db.expire_all()
    assert ours.status == "read"
    [ticket] = ok(admin.get("/ops/tickets"))
    assert ticket["ref"] == order["tickets"][0]["ref"]
    waiting = {m["body"]: m for m in ok(admin.get("/ops/inbox"))}
    assert set(waiting) == {"Me too", "Just asking"}
    assert waiting["Just asking"]["possible_ticket"]["ref"] == ticket["ref"]
    assert waiting["Me too"]["possible_ticket"] is None


def test_the_same_webhook_twice_leaves_no_failure(world, use):
    cloud(use)
    for _ in range(2):
        ok(hook(text("Hello")))
    jobs.drain()
    admin = world.staff("admin")
    assert len(ok(admin.get("/ops/inbox"))) == 1
    assert ok(admin.get("/ops/failures")) == []


def test_stop_ends_whatsapp_messages(world, db, use):
    cloud(use)
    ok(hook(text("STOP")))
    jobs.drain()
    from app.services.contacts import consent_status, set_consent
    assert consent_status(db, "whatsapp", "+27821234567") == "opted_out"
    for source in ("rfq_form", "staff"):
        assert set_consent(db, "whatsapp", "+27821234567", "opted_in", source) == "opted_out"


def test_cloud_mode_needs_all_its_settings():
    with pytest.raises(ValueError, match="WHATSAPP_TOKEN"):
        Settings(whatsapp_provider="cloud", whatsapp_phone_id="1", whatsapp_app_secret="x", whatsapp_verify_token="y")
