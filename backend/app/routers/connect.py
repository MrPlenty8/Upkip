"""Messages from other systems, each with its own signature: the public website and Meta's WhatsApp."""

import hashlib
import hmac
import json
from typing import Annotated

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from starlette.concurrency import run_in_threadpool

from app.config import get_settings
from app.db import SessionLocal
from app.errors import Forbidden, Invalid, NotFound, Unauthenticated
from app.services import inbound, website

router = APIRouter(prefix="/webhooks", tags=["connections"])
MAX_BYTES = 256 * 1024
MAX_WHATSAPP_BYTES = 3 * 1024 * 1024  # Meta's own limit


async def _body(request: Request, limit: int) -> bytes:
    raw = b""
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > limit:
            raise Invalid("Payload too large.")
    return raw


@router.post("/website", status_code=201)
async def website_request(
    request: Request, x_upkip_timestamp: Annotated[str, Header()] = "", x_upkip_signature: Annotated[str, Header()] = "",
):
    """The website calls this as /intake/requests. It keeps trying until it gets `accepted` with its own id and ref."""
    if len(get_settings().intake_secret) < 32:
        return JSONResponse({"error": "Not connected yet."}, 503)
    raw = await _body(request, MAX_BYTES)
    if not website.signed(raw, x_upkip_timestamp, x_upkip_signature):
        raise Unauthenticated("Invalid signature.")

    def save() -> tuple[dict, bool]:
        with SessionLocal.begin() as db:
            rfq, new = website.receive(db, raw)
            return {"accepted": True, "id": rfq.idempotency_key.removeprefix("website:"), "ref": rfq.ref,
                    "url": f"{get_settings().public_base_url.rstrip('/')}/ops/rfqs/{rfq.id}"}, new

    answer, new = await run_in_threadpool(save)
    return JSONResponse(answer, 201 if new else 200)


@router.get("/whatsapp")
def whatsapp_check(
    mode: Annotated[str, Query(alias="hub.mode")] = "", token: Annotated[str, Query(alias="hub.verify_token")] = "",
    challenge: Annotated[str, Query(alias="hub.challenge", max_length=200)] = "",
):
    """Meta calls this once, when the webhook address is saved."""
    expected = get_settings().whatsapp_verify_token
    if not expected:
        raise NotFound("Page")
    if mode != "subscribe" or not hmac.compare_digest(token.encode(), expected.encode()):
        raise Forbidden
    return PlainTextResponse(challenge)


@router.post("/whatsapp")
async def whatsapp(request: Request, x_hub_signature_256: Annotated[str, Header()] = ""):
    secret = get_settings().whatsapp_app_secret
    if not secret:
        raise NotFound("Page")
    raw = await _body(request, MAX_WHATSAPP_BYTES)
    expected = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected.encode(), x_hub_signature_256.encode()):
        raise Unauthenticated("Invalid signature.")

    def save() -> int:
        with SessionLocal.begin() as db:
            return inbound.ingest_whatsapp(db, json.loads(raw))

    try:
        return {"new": await run_in_threadpool(save)}
    except (ValueError, KeyError, TypeError, AttributeError):
        raise Invalid("Unexpected WhatsApp message.") from None
