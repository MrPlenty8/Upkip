import logging
import os
import time
import uuid
from decimal import Decimal

from fastapi import FastAPI, Request
from fastapi.encoders import ENCODERS_BY_TYPE
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app import errors
from app.config import get_settings
from app.context import request_id_var
from app.db import engine
from app.routers import (
    admin,
    auth,
    business,
    connect,
    finance,
    operations,
    orders,
    public,
    quotes,
    rfqs,
    support,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("upkip.http")
# Uvicorn logs raw paths, which can contain link tokens. The middleware below logs safely instead.
logging.getLogger("uvicorn.access").disabled = True

# Money and quantities leave as exact strings, never as floats.
ENCODERS_BY_TYPE[Decimal] = lambda value: format(value, "f")

_docs = not get_settings().is_production
app = FastAPI(
    title="Upkip API", version="0.2.0",
    docs_url="/docs" if _docs else None, redoc_url=None, openapi_url="/openapi.json" if _docs else None,
)
errors.install(app)


@app.middleware("http")
async def request_context(request: Request, call_next):
    rid = uuid.uuid4().hex[:16]
    request.state.request_id = rid
    request_id_var.set(rid)
    started = time.perf_counter()
    response = await call_next(request)
    response.headers.update({
        "X-Request-ID": rid, "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
        "Cache-Control": "no-store", "X-Frame-Options": "DENY",
    })
    # The route template is logged, never the raw path: paths can contain link tokens.
    route = getattr(request.scope.get("route"), "path", "-")
    log.info("%s %s %s %.0fms request_id=%s", request.method, route, response.status_code,
             (time.perf_counter() - started) * 1000, rid)
    return response


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok", "service": "backend"}


@app.get("/version", tags=["system"])
def version() -> dict[str, str]:
    return {"revision": os.getenv("UPKIP_REVISION", "development")}


@app.get("/ready", tags=["system"])
def ready():
    try:
        with engine.connect() as c:
            c.execute(text("SELECT version_num FROM alembic_version"))
    except Exception:
        log.exception("readiness check failed")
        return JSONResponse({"status": "unavailable"}, 503)
    return {"status": "ready"}


# `connect` comes before `operations`, whose /webhooks/{kind} would otherwise catch its paths.
for module in (auth, admin, business, rfqs, quotes, orders, support, finance, public, connect, operations):
    app.include_router(module.router)
