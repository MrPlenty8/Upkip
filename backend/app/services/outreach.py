"""Copies each client request to the Outreach dashboard. Contract: docs/connect-email-system.md, section 3.

Runs only in the worker, so a client never waits for it. Off until OUTREACH_INTAKE_URL is set.
"""

import hashlib
import hmac
import http.client
import json
import time
import urllib.error
import urllib.request
import uuid
from datetime import UTC

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import jobs
from app.config import get_settings
from app.models.rfq import Document, Rfq
from app.providers import PermanentError, TransientError
from app.services.contacts import consent_for


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would carry a client's details to another address, so it counts as a failure."""

    def redirect_request(self, *args):
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def signature(secret: str, stamp: str, body: bytes) -> str:
    return hmac.new(secret.encode(), stamp.encode() + b"." + body, hashlib.sha256).hexdigest()


def queue(db: Session, kind: str, rfq: Rfq) -> bool:
    """Queue in the caller's transaction. Does nothing while the connection is off."""
    if not get_settings().outreach_intake_url:
        return False
    return jobs.enqueue(db, "outreach_request", {"type": kind, "rfq_id": str(rfq.id)}, owner_role="admin",
                        dedupe_key=f"outreach:{kind}:{rfq.id}")


def describe(db: Session, rfq: Rfq) -> dict:
    """Only what the client told us. Never suppliers, costs, margins or internal notes."""
    consent = consent_for(db, rfq.contact_email, rfq.contact_phone)
    files = db.scalar(select(func.count(Document.id)).where(
        Document.entity_type == "rfqs", Document.entity_id == rfq.id, Document.kind == "rfq_attachment"))
    return {
        "id": str(rfq.id), "ref": rfq.ref,
        "submitted_at": rfq.created_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "contact": {"name": rfq.contact_name, "company": rfq.company_name, "email": rfq.contact_email,
                    "phone": rfq.contact_phone or "", "preferred_channel": rfq.preferred_channel},
        # Nobody is asked about marketing yet, so it is always refused.
        "consent": {"email": consent.email, "sms": consent.sms, "whatsapp": consent.whatsapp, "marketing": False},
        "destination": {"city": rfq.destination_city, "country": rfq.destination_country, "address": rfq.delivery_address},
        "required_date": rfq.required_date.isoformat() if rfq.required_date else None,
        "currency": rfq.currency, "details": rfq.details,
        "items": [{"description": i.description, "quantity": f"{i.quantity.normalize():f}", "unit": i.unit,
                   "specifications": i.specifications} for i in rfq.items],
        "file_count": files,
        "admin_url": f"{get_settings().public_base_url.rstrip('/')}/ops/rfqs/{rfq.id}",
    }


def deliver(message: dict) -> None:
    settings = get_settings()
    body = json.dumps(message, ensure_ascii=False).encode()
    stamp = str(int(time.time()))
    request = urllib.request.Request(settings.outreach_intake_url, data=body, method="POST", headers={  # noqa: S310
        "Content-Type": "application/json", "User-Agent": "Upkip",
        "X-Upkip-Timestamp": stamp, "X-Upkip-Signature": signature(settings.intake_secret, stamp, body),
    })
    try:
        with _opener.open(request, timeout=10) as reply:
            status = reply.status
    except urllib.error.HTTPError as exc:
        status = exc.code
    except (OSError, http.client.HTTPException) as exc:
        raise TransientError(f"Outreach did not answer ({type(exc).__name__})") from None
    if status in (200, 201):
        return
    if status in (408, 429) or status >= 500:
        raise TransientError(f"Outreach answered {status}")
    raise PermanentError(f"Outreach refused the message ({status})")


@jobs.handler("outreach_request")
def send(db: Session, payload: dict) -> None:
    if not get_settings().outreach_intake_url:
        raise PermanentError("The Outreach connection is switched off")
    if payload["type"] == "request.deleted":
        details = {"id": payload["rfq_id"]}
    else:
        details = describe(db, db.get(Rfq, uuid.UUID(payload["rfq_id"])))
    deliver({"type": payload["type"], "request": details})
