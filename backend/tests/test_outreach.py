"""Client requests are copied to the Outreach dashboard."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from conftest import ok
from sqlalchemy import func, select
from test_rfqs import KEY, PDF, payload, portal_payload, submit

from app import jobs
from app.config import Settings, get_settings
from app.models.core import Job
from app.models.rfq import Rfq
from app.services import outreach

SECRET = "test-only-secret-0123456789abcdef-0123"


@pytest.fixture
def dashboard(monkeypatch):
    """A local stand-in for Outreach. Set `status` to choose its answer."""
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            server.seen.append((dict(self.headers), body))
            self.send_response(server.status)
            self.send_header("Location", "/elsewhere")
            self.end_headers()

        def do_GET(self):  # reached only if a redirect is followed
            server.seen.append(({}, b""))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.seen, server.status = [], 201
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    monkeypatch.setattr(get_settings(), "outreach_intake_url", f"http://127.0.0.1:{server.server_port}/intake/requests")
    monkeypatch.setattr(get_settings(), "intake_secret", SECRET)
    yield server
    server.shutdown()
    server.server_close()


def outreach_job(db) -> Job:
    db.expire_all()
    return db.scalar(select(Job).where(Job.kind == "outreach_request"))


def test_signature_matches_the_example_in_the_contract():
    assert outreach.signature(SECRET, "1798718400", b'{"type":"ping"}') == (
        "f3322c55da44cdc4678305c7a8728675927a056436671ef2d7ca991871d7b73f")


def test_a_request_is_sent_once_signed_and_complete(world, db, dashboard):
    data = payload(contact_name="Zoé", details="Ring first")
    for _ in range(2):
        ref = ok(submit(world.anon, data, files=[("spec.pdf", PDF)], headers=KEY), 201)["ref"]
    assert dashboard.seen == []  # the client never waits for Outreach
    jobs.drain()
    [(headers, body)] = dashboard.seen
    assert headers["X-Upkip-Signature"] == outreach.signature(SECRET, headers["X-Upkip-Timestamp"], body)
    rfq = db.scalar(select(Rfq))
    message = json.loads(body)
    assert message["type"] == "request.created"
    assert message["request"].pop("submitted_at").endswith("Z")
    assert message["request"] == {
        "id": str(rfq.id), "ref": ref,
        "contact": {"name": "Zoé", "company": "Kivu Mining", "email": "ann@kivu.example", "phone": "+27821234567",
                    "preferred_channel": "whatsapp"},
        "consent": {"email": True, "sms": False, "whatsapp": True, "marketing": False},
        "destination": {"city": "Goma", "country": "Congo", "address": ""},
        "required_date": None, "currency": "USD", "details": "Ring first",
        "items": [{"description": "Water pump", "quantity": "2", "unit": "each", "specifications": ""}],
        "file_count": 1, "admin_url": f"http://localhost:3000/ops/rfqs/{rfq.id}",
    }


def test_requests_from_the_portal_are_sent_too(world, dashboard):
    client = world.login(world.org("Demo Mining"), "client")
    ok(submit(client, portal_payload(), path="/portal/rfqs"), 201)
    jobs.drain()
    assert json.loads(dashboard.seen[0][1])["request"]["contact"]["company"] == "Demo Mining"


@pytest.mark.parametrize("status", [429, 500, 503])
def test_a_temporary_problem_is_tried_again(world, db, dashboard, status):
    dashboard.status = status
    ok(submit(world.anon), 201)
    jobs.drain()
    job = outreach_job(db)
    assert (job.status, job.attempts) == ("queued", 1)
    dashboard.status, job.run_at = 201, job.created_at
    db.commit()
    jobs.drain()
    assert outreach_job(db).status == "done" and len(dashboard.seen) == 2


@pytest.mark.parametrize("status", [302, 401, 413, 422])
def test_a_refusal_stops_and_alerts_staff(world, db, dashboard, status):
    dashboard.status = status
    ok(submit(world.anon), 201)
    jobs.drain()
    job = outreach_job(db)
    assert job.status == "dead" and len(dashboard.seen) == 1
    assert "ann@kivu.example" not in job.last_error and SECRET not in job.last_error
    assert any("outreach_request" in a["title"] for a in ok(world.staff("admin").get("/ops/alerts")))


def test_no_answer_is_tried_again(world, db, dashboard, monkeypatch):
    monkeypatch.setattr(get_settings(), "outreach_intake_url", "http://127.0.0.1:1/intake/requests")
    ok(submit(world.anon), 201)
    jobs.drain()
    assert outreach_job(db).status == "queued"


def test_a_copy_can_be_removed(world, db, dashboard):
    ok(submit(world.anon), 201)
    rfq = db.scalar(select(Rfq))
    outreach.queue(db, "request.deleted", rfq)
    db.commit()
    jobs.drain()
    assert json.loads(dashboard.seen[-1][1]) == {"type": "request.deleted", "request": {"id": str(rfq.id)}}


def test_nothing_is_queued_while_the_connection_is_off(world, db):
    ok(submit(world.anon), 201)
    assert db.scalar(select(func.count(Job.id)).where(Job.kind == "outreach_request")) == 0


@pytest.mark.parametrize("change", [
    {"intake_secret": "short"}, {"intake_secret": ""}, {"outreach_intake_url": "http://outreach.example/intake/requests"},
])
def test_unsafe_connection_settings_are_refused(change):
    good = {"outreach_intake_url": "https://outreach.example/intake/requests", "intake_secret": SECRET}
    Settings(_env_file=None, **good)
    with pytest.raises(ValueError, match="OUTREACH_INTAKE_URL|INTAKE_SECRET"):
        Settings(_env_file=None, **good | change)
