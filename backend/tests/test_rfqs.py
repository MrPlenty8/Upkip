import json

import pytest
from conftest import ok
from sqlalchemy import func, select

from app import jobs
from app.models.core import AuditLog, OutboundMessage
from app.models.rfq import Rfq

PDF = b"%PDF-1.4 test"
KEY = {"Idempotency-Key": "a-unique-submission-key"}


def payload(**changes) -> dict:
    return {
        "company_name": "Kivu Mining", "contact_name": "Ann", "contact_email": "ann@kivu.example",
        "contact_phone": "+27 82 123 4567", "preferred_channel": "whatsapp", "consent_email": True,
        "consent_whatsapp": True, "destination_country": "Congo", "destination_city": "Goma",
        "currency": "USD", "items": [{"description": "Water pump", "quantity": "2", "unit": "each"}],
    } | changes


def submit(client, data=None, files=(), path="/public/rfqs", **kw):
    return client.post(path, data={"payload": json.dumps(data or payload())},
                       files=[("files", f) for f in files] or None, **kw)


def portal_payload():
    keep = ("destination_country", "destination_city", "currency", "items")
    return {k: v for k, v in payload().items() if k in keep}


def test_public_request_is_queued_owned_and_acknowledged(world, db):
    sales = world.staff("sales")
    ref = ok(submit(world.anon, files=[("spec.pdf", PDF)]), 201)["ref"]
    assert ref.startswith("REQ-") and len(ref) == 15
    row = ok(sales.get("/ops/rfqs"))[0]
    assert row["ref"] == ref and row["owner_id"] == sales.user_id and row["next_action"] and row["due_at"]
    detail = ok(sales.get(f"/ops/rfqs/{row['id']}"))
    assert sales.get(f"/ops/documents/{detail['documents'][0]['id']}").content == PDF
    jobs.drain()
    message = db.scalar(select(OutboundMessage))
    assert (message.channel, message.event, message.status) == ("whatsapp", "rfq_received", "accepted")
    assert db.scalar(select(AuditLog).where(AuditLog.action == "rfq.submitted"))


def test_resubmitting_with_the_same_key_creates_one_request(world, db):
    first, second = submit(world.anon, headers=KEY), submit(world.anon, headers=KEY)
    assert first.json() == second.json()
    assert db.scalar(select(func.count(Rfq.id))) == 1
    assert submit(world.anon, payload(contact_email="other@x.example"), headers=KEY).status_code == 409


@pytest.mark.parametrize(("change", "field"), [
    ({"items": []}, "items"),
    ({"items": [{"description": "Pump", "quantity": "0"}]}, "items.0.quantity"),
    ({"contact_email": "nope"}, "contact_email"),
    ({"contact_phone": "082 123 4567"}, "contact_phone"),
    ({"required_date": "2020-01-01"}, "required_date"),
    ({"currency": "EUR"}, "currency"),
    ({"consent_email": False, "consent_whatsapp": False}, "request"),
])
def test_invalid_requests_name_the_field(world, change, field):
    r = submit(world.anon, payload(**change))
    assert r.status_code == 422 and field in r.json()["error"]["fields"], r.text


@pytest.mark.parametrize(("name", "data"), [
    ("run.exe", b"MZ"), ("fake.pdf", b"<html>"), ("page.html", b"<html>"), ("empty.pdf", b""),
    ("big.txt", b"a" * (10 * 1024 * 1024 + 1)), ("bad.docx", b"PK\x03\x04junk"),
])
def test_unsafe_attachments_are_rejected_and_nothing_is_saved(world, db, name, data):
    assert submit(world.anon, files=[(name, data)]).status_code == 422
    assert db.scalar(select(func.count(Rfq.id))) == 0


def test_bot_field_silently_discards(world, db):
    r = world.anon.post("/public/rfqs", data={"payload": json.dumps(payload()), "website": "http://spam"})
    assert r.status_code == 201 and db.scalar(select(func.count(Rfq.id))) == 0


def test_public_request_is_never_auto_attached_to_a_customer(world):
    org = world.org("Kivu Mining")
    member = world.login(org, "customer_admin", email="ann@kivu.example")
    submit(world.anon)
    assert member.get("/portal/rfqs").json() == []
    sales = world.staff("sales")
    rfq = sales.get("/ops/rfqs").json()[0]
    assert ok(sales.get(f"/ops/rfqs/{rfq['id']}"))["suggested_customer"]["id"] == org
    ok(sales.post(f"/ops/rfqs/{rfq['id']}/customer", json={"org_id": org}))
    assert member.get("/portal/rfqs").json()[0]["ref"] == rfq["ref"]


def test_customer_question_and_answer(world, db):
    org = world.org("A")
    c, sales = world.login(org, "customer_user"), world.staff("sales")
    rfq = ok(submit(c, portal_payload(), path="/portal/rfqs"), 201)["id"]
    ok(sales.post(f"/ops/rfqs/{rfq}/notes", json={"body": "SECRET internal note"}), 201)
    ok(sales.post(f"/ops/rfqs/{rfq}/request-info", json={"body": "Which voltage?"}))
    seen = ok(c.get(f"/portal/rfqs/{rfq}"))
    assert seen["status_label"] == "We need more details" and "SECRET" not in json.dumps(seen)
    assert [m["body"] for m in seen["messages"]] == ["Which voltage?"]
    assert ok(c.post(f"/portal/rfqs/{rfq}/messages", json={"body": "380V"}), 201)["status"] == "new"


def test_other_tenants_cannot_see_requests_or_files(world):
    a, b = world.login(world.org("A"), "customer_admin"), world.login(world.org("B"), "customer_admin")
    rfq = submit(a, portal_payload(), path="/portal/rfqs", files=[("spec.pdf", PDF)]).json()["id"]
    doc = a.get(f"/portal/rfqs/{rfq}").json()["documents"][0]["id"]
    r = a.get(f"/portal/documents/{doc}")
    assert r.content == PDF and r.headers["content-disposition"].startswith("attachment")
    assert b.get("/portal/rfqs").json() == []
    for call in (
        b.get(f"/portal/rfqs/{rfq}"), b.get(f"/portal/documents/{doc}"),
        b.post(f"/portal/rfqs/{rfq}/messages", json={"body": "hi"}),
        b.post(f"/portal/rfqs/{rfq}/files", files=[("files", ("x.pdf", PDF))]),
    ):
        assert call.status_code == 404


def test_staff_without_rfq_permission_are_refused(world):
    submit(world.anon, files=[("spec.pdf", PDF)])
    rfq = world.staff("sales").get("/ops/rfqs").json()[0]["id"]
    doc = world.staff("sales").get(f"/ops/rfqs/{rfq}").json()["documents"][0]["id"]
    for role in ("warehouse", "support"):
        assert world.staff(role).get("/ops/rfqs").status_code == 403
        assert world.staff(role).get(f"/ops/documents/{doc}").status_code == 403
    assert world.staff("sourcing").post(f"/ops/rfqs/{rfq}/cancel", json={"reason": "x"}).status_code == 403
