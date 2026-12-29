"""Who is acting. Resolved once per request and used for all authorization."""

import uuid
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Annotated

from fastapi import Cookie, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.clock import now
from app.db import Db
from app.errors import Forbidden, NotFound, Unauthenticated
from app.models.core import AuthSession, Membership, Organization, User
from app.permissions import permissions_for
from app.security import sha256

COOKIE = "upkeep_session"
CSRF_HEADER = "x-upkeep-client"
request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)


@dataclass(frozen=True)
class Principal:
    user: User
    org: Organization
    role: str
    permissions: frozenset[str]
    session: AuthSession

    @property
    def is_staff(self) -> bool:
        return self.org.kind == "internal"

    def can(self, permission: str) -> bool:
        return permission in self.permissions


def load_principal(db: Session, token: str | None) -> Principal | None:
    if not token:
        return None
    session = db.scalar(
        select(AuthSession)
        .where(AuthSession.token_hash == sha256(token))
        .options(
            joinedload(AuthSession.membership).joinedload(Membership.user),
            joinedload(AuthSession.membership).joinedload(Membership.org),
        )
    )
    if session is None or session.revoked_at or session.expires_at <= now():
        return None
    m = session.membership
    if not (m.is_active and m.user.is_active and m.org.is_active):
        return None
    return Principal(m.user, m.org, m.role, frozenset(permissions_for(m.role)), session)


def current_principal(
    request: Request, db: Db, upkeep_session: Annotated[str | None, Cookie()] = None
) -> Principal:
    principal = load_principal(db, upkeep_session)
    if principal is None:
        raise Unauthenticated
    # A cross-site form cannot set a custom header, so this blocks CSRF.
    if request.method not in ("GET", "HEAD", "OPTIONS") and CSRF_HEADER not in request.headers:
        raise Forbidden("Request blocked: missing client header.")
    return principal


Me = Annotated[Principal, Depends(current_principal)]


def staff(permission: str):
    def check(me: Me) -> Principal:
        if not me.is_staff or not me.can(permission):
            raise Forbidden
        return me

    return Depends(check)


def customer(permission: str):
    def check(me: Me) -> Principal:
        if me.is_staff or not me.can(permission):
            raise Forbidden
        return me

    return Depends(check)


def owned(db: Session, model, record_id: uuid.UUID, me: Principal, what: str, *, lock: bool = False):
    """Load a customer's own record. Another tenant's record looks nonexistent."""
    query = select(model).where(model.id == record_id, model.org_id == me.org.id)
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise NotFound(what)
    return row


def get_or_404(db: Session, model, record_id: uuid.UUID, what: str, *, lock: bool = False):
    row = db.get(model, record_id, with_for_update=lock, populate_existing=lock)
    if row is None:
        raise NotFound(what)
    return row
