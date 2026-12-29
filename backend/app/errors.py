import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException

log = logging.getLogger("upkeep")


class DomainError(Exception):
    status = 400
    code = "invalid"

    def __init__(self, message: str, *, code: str | None = None, fields: dict[str, str] | None = None):
        super().__init__(message)
        self.message = message
        self.code = code or self.code
        self.fields = fields or {}


class Invalid(DomainError):
    status = 422


class Conflict(DomainError):
    status = 409
    code = "conflict"


class NotFound(DomainError):
    status = 404
    code = "not_found"

    def __init__(self, what: str = "Record"):
        super().__init__(f"{what} not found.")


class Forbidden(DomainError):
    status = 403
    code = "forbidden"

    def __init__(self, message: str = "You do not have permission to do this."):
        super().__init__(message)


class Unauthenticated(DomainError):
    status = 401
    code = "unauthenticated"

    def __init__(self, message: str = "Sign in to continue."):
        super().__init__(message)


class RateLimited(DomainError):
    status = 429
    code = "rate_limited"

    def __init__(self) -> None:
        super().__init__("Too many attempts. Wait a few minutes and try again.")


def body(code: str, message: str, fields: dict[str, str] | None = None) -> dict:
    return {"error": {"code": code, "message": message, "fields": fields or {}}}


def validation_fields(errors) -> dict[str, str]:
    fields = {}
    for e in errors:
        loc = ".".join(str(p) for p in e["loc"] if p not in ("body", "query", "path"))
        fields[loc or "request"] = e["msg"].removeprefix("Value error, ")
    return fields


def install(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    def domain(_: Request, exc: DomainError):
        return JSONResponse(body(exc.code, exc.message, exc.fields), exc.status)

    @app.exception_handler(RequestValidationError)
    def validation(_: Request, exc: RequestValidationError):
        fields = validation_fields(exc.errors())
        return JSONResponse(body("invalid", "Check the highlighted fields.", fields), 422)

    @app.exception_handler(HTTPException)
    def http(_: Request, exc: HTTPException):
        return JSONResponse(body("http_error", str(exc.detail)), exc.status_code)

    @app.exception_handler(IntegrityError)
    def integrity(_: Request, exc: IntegrityError):
        # Two people raced, or a value must be unique. The transaction rolled back.
        name = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        log.warning("integrity conflict on %s", name)
        return JSONResponse(body("conflict", "This was changed or already exists. Reload and try again."), 409)

    @app.exception_handler(Exception)
    def unexpected(request: Request, exc: Exception):
        rid = getattr(request.state, "request_id", "-")
        log.error("unhandled error request_id=%s", rid, exc_info=exc)
        return JSONResponse(body("server_error", f"Something went wrong. Quote reference {rid}."), 500)
