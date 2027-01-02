"""Enquiries from the public website: signed, stored once, and ready to quote."""

import json
import time
from copy import deepcopy

import pytest
from conftest import anonymous, ok
from flow import key
from sqlalchemy import func, select

from app.config import get_settings
from app.models.core import Job, OutboundMessage
from app.models.rfq import Rfq
from app.services.outreach import signature

SECRET = "s" * 40
MESSAGE = {
    "schema_version": 1, "type": "request.created", "event_id": "upkip-1",
    "request": {
        "id": "upkip-0123456789abcdef", "ref": "UPK-2027-AB12", "submitted_at": "2027-01-02T08:00:00Z",
        "contact": {"name": "Ann Buyer", "company": "", "email": "ann@mine.example", "phone": "+27821234567",
                    "preferred_channel": "email"},
        "consent": {"email": True, "sms": False, "whatsapp": True, "marketing": False},
        "destination": {"city": "Lubumbashi", "country": "", "address": ""}, "required_date": "", "currency": "",
        "details": "Urgent please", "items": [{"description": "Steel, bolts", "quantity": "2", "unit": "", "specifications": ""}],
        "file_count": 1, "admin_url": "https://upkip.example/staff/enquiries/1",
    },
}


@pytest.fixture(autouse=True)
def connected(monkeypatch):
    monkeypatch.setattr(get_settings(), "intake_secret", SECRET)


def message(**changes) -> dict:
    data = deepcopy(MESSAGE)
    data["request"] |= {"id": f"upkip-{key()}", "ref": f"UPK-{key()[:8].upper()}"} | changes
    return data


def send(data, *, secret=SECRET, stamp=None, client=None):
    raw = json.dumps(data).encode()
    stamp = stamp or str(int(time.time()))
    # No client header: the website is not our own page.
    return (client or anonymous()).post("/webhooks/website", content=raw, headers={
        "X-Upkip-Timestamp": stamp, "X-Upkip-Signature": signature(secret, stamp, raw)})


def only(admin) -> dict:
    [row] = ok(admin.get("/ops/rfqs"))
    return ok(admin.get(f"/ops/rfqs/{row['id']}"))


def test_an_enquiry_arrives_ready_to_quote(world, db):
    answer = ok(send(MESSAGE), 201)
    r = only(world.staff("admin"))
    assert answer == {"accepted": True, "id": "upkip-0123456789abcdef", "ref": "UPK-2027-AB12",
                      "url": f"{get_settings().public_base_url}/ops/rfqs/{r['id']}"}
    assert (r["ref"], r["source"], r["customer"]) == ("UPK-2027-AB12", "website", "Ann Buyer")
    assert (r["items"][0]["description"], r["items"][0]["quantity"], r["items"][0]["unit"]) == ("Steel, bolts", "2.000", "each")
    assert r["currency"] == "ZAR"
    assert "https://upkip.example/staff/enquiries/1" in r["details"]
    assert db.scalar(select(OutboundMessage.event)) == "rfq_received"


def test_outreach_gets_a_copy_unless_it_passed_the_enquiry_on(world, db, monkeypatch):
    monkeypatch.setattr(get_settings(), "outreach_intake_url", "https://outreach.example/intake/requests")
    copies = select(func.count(Job.id)).where(Job.kind == "outreach_request")
    ok(send(message() | {"via": "outreach"}), 201)
    assert db.scalar(copies) == 0
    ok(send(message()), 201)
    assert db.scalar(copies) == 1


def test_sending_it_again_is_harmless_but_changing_it_is_refused(world, db):
    data = message()
    ok(send(data), 201)
    assert ok(send(data), 200)["ref"] == data["request"]["ref"]
    data["request"]["details"] = "Something else"
    assert send(data).status_code == 409
    assert db.scalar(select(func.count(Rfq.id))) == 1


def test_bad_signatures_and_old_messages_are_refused(world, db, monkeypatch):
    assert send(message(), secret="x" * 40).status_code == 401
    assert send(message(), stamp=str(int(time.time()) - 900)).status_code == 401
    assert send(message(), stamp="soon").status_code == 401
    assert send({"type": "request.created"}).status_code == 422
    monkeypatch.setattr(get_settings(), "intake_secret", "")
    assert send(message()).status_code == 503  # the website keeps the enquiry and tries again
    assert db.scalar(select(func.count(Rfq.id))) == 0


def test_phone_only_and_untidy_answers_are_kept(world):
    contact = {"name": "Ben", "company": "", "email": "", "phone": "082 123 4567"}
    ok(send(message(contact=contact, items=[{"description": "Cable", "quantity": "two rolls"}])), 201)
    r = only(world.staff("admin"))
    assert (r["contact_email"], r["contact_phone"]) == ("", None)
    assert "Phone as typed: 082 123 4567" in r["details"]
    assert "two rolls" in r["items"][0]["specifications"]

    change = f"/ops/rfqs/{r['id']}/contact"
    admin = world.staff("admin")
    assert admin.put(change, json={"contact_name": "Ben"}).status_code == 422
    fixed = ok(admin.put(change, json={"contact_name": "Ben", "contact_phone": "+27 82 123 4567", "whatsapp_ok": True}))
    assert fixed["contact_phone"] == "+27821234567"
    assert admin.post(f"/ops/rfqs/{r['id']}/customer", json={"invite_contact": True}).status_code == 422


def test_a_known_contact_waits_for_staff_to_confirm(world):
    ok(send(message()), 201)
    second = message()
    ok(send(second), 201)
    admin = world.staff("admin")
    rows = {r["ref"]: r for r in ok(admin.get("/ops/rfqs"))}
    row = rows[second["request"]["ref"]]
    assert row["customer"] is None
    assert ok(admin.get(f"/ops/rfqs/{row['id']}"))["suggested_customer"]["name"] == "Ann Buyer"
