from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app import jobs
from app.clock import now
from app.models.core import AuditLog, Job, Organization, OutboundMessage, StaffAlert
from app.providers import PermanentError, TransientError, messages
from app.services.contacts import consent_status, set_consent
from app.services.notify import Contact, apply_receipt, notify

CONTACT = Contact("Ann", "ann@example.com", "+27821234567", "whatsapp")


@pytest.fixture
def org(world, db):
    return db.get(Organization, world.internal_id)


def send(db, org, **kw):
    notify(db, "order_packed", CONTACT, org, ref="ORD-1", **kw)
    db.commit()


def opt_in(db, *channels):
    for c in channels:
        set_consent(db, c, CONTACT.email if c == "email" else CONTACT.phone, "opted_in", "portal")


def rows(db, model=OutboundMessage):
    db.expire_all()
    return list(db.scalars(select(model).order_by(model.created_at)))


def retry_now(db):
    db.execute(update(Job).values(run_at=now() - timedelta(seconds=1)))
    db.commit()


def test_repeated_notification_sends_once(db, org):
    opt_in(db, "email")
    send(db, org)
    send(db, org)
    jobs.drain()
    assert [(m.channel, m.status) for m in rows(db)] == [("email", "accepted")]


def test_no_consent_means_no_send(db, org):
    send(db, org)
    jobs.drain()
    assert [m.status for m in rows(db)] == ["suppressed"]


def test_transient_failure_retries_with_growing_delay_then_succeeds(db, org, monkeypatch):
    calls = []

    def flaky(self, m):
        calls.append(m.id)
        if len(calls) < 3:
            raise TransientError("timeout")
        return "p-1"

    monkeypatch.setattr(messages.FakeProvider, "send", flaky)
    opt_in(db, "email")
    send(db, org)
    delays = []
    for _ in range(2):
        jobs.drain()
        job = rows(db, Job)[0]
        delays.append(job.run_at - now())
        retry_now(db)
    jobs.drain()
    assert delays[1] > delays[0] * 2
    assert len(set(calls)) == 1  # same idempotency key each time
    assert rows(db)[0].status == "accepted"


def test_exhausted_message_enters_failure_queue_and_falls_back(db, org, monkeypatch):
    def send_(self, m):
        if m.channel == "whatsapp":
            raise PermanentError("number not on WhatsApp")
        return f"p-{m.id}"

    monkeypatch.setattr(messages.FakeProvider, "send", send_)
    opt_in(db, "whatsapp", "email")
    send(db, org)
    jobs.drain()
    assert [(m.channel, m.status) for m in rows(db)] == [("whatsapp", "failed"), ("email", "accepted")]
    assert rows(db)[0].correlation_id == rows(db)[1].correlation_id
    assert [j.status for j in rows(db, Job)] == ["dead", "done"]
    assert rows(db, StaffAlert)[0].kind == "job_failed"
    assert db.scalar(select(AuditLog).where(AuditLog.action == "job.dead"))


def test_opt_out_after_queueing_is_respected(db, org):
    opt_in(db, "whatsapp")
    send(db, org)
    set_consent(db, "whatsapp", CONTACT.phone, "opted_out", "stop_reply")
    db.commit()
    jobs.drain()
    assert rows(db)[0].status == "opted_out"


def test_public_form_cannot_undo_an_opt_out(db):
    set_consent(db, "sms", "+27 82 123 4567", "opted_out", "stop_reply")
    set_consent(db, "sms", "+27821234567", "opted_in", "rfq_form")
    assert consent_status(db, "sms", "+27821234567") == "opted_out"


def test_receipts_never_move_backwards(db, org):
    opt_in(db, "email")
    send(db, org)
    jobs.drain()
    pid = rows(db)[0].provider_message_id
    for s in ("read", "delivered", "failed"):
        assert apply_receipt(db, pid, s)
    db.commit()
    assert rows(db)[0].status == "read"
    assert not apply_receipt(db, "unknown", "read")


def test_undeclared_template_variable_is_refused(db, org):
    with pytest.raises(ValueError, match="margin"):
        notify(db, "order_packed", CONTACT, org, ref="x", margin="40%")


def test_job_from_a_dead_worker_is_reclaimed(db, org):
    opt_in(db, "email")
    send(db, org)
    db.execute(update(Job).values(status="running", attempts=1, locked_until=now() - timedelta(seconds=1)))
    db.commit()
    jobs.drain()
    assert rows(db)[0].status == "accepted"


@pytest.mark.parametrize(("refusal", "error"), [(None, None), (550, PermanentError), (451, TransientError)])
def test_smtp_adapter_sends_and_classifies_refusals(monkeypatch, refusal, error):
    sent = []

    class Server:
        def __init__(self, *_, **__): ...
        def __enter__(self): return self
        def __exit__(self, *_): ...
        def starttls(self): ...
        def send_message(self, mail):
            if refusal:
                raise messages.smtplib.SMTPRecipientsRefused({mail["To"]: (refusal, b"no")})
            sent.append(mail)

    monkeypatch.setattr(messages.smtplib, "SMTP", Server)
    outgoing = messages.Outgoing("id-1", "email", "a@example.com", "Hi", "Body")
    if error:
        with pytest.raises(error):
            messages.SmtpProvider().send(outgoing)
    else:
        assert messages.SmtpProvider().send(outgoing) == sent[0]["Message-ID"] == "<id-1@upkeep>"
