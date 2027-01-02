"""How to reach a customer: through the portal when they have a login, otherwise with a private link."""

import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.core import Membership, User
from app.security import create_link

LINK_LIFE = {"invoice": timedelta(days=365), "ticket": timedelta(days=180), "request": timedelta(days=90)}


def has_login(db: Session, org_id: uuid.UUID | None, email: str) -> bool:
    return bool(email) and db.scalar(
        select(User.id).join(Membership).where(
            User.email == email, User.is_active, User.password_hash.is_not(None),
            Membership.org_id == org_id, Membership.is_active)
    ) is not None


def way_in(db: Session, org_id, email: str, portal_path: str, kind: str, subject_id: uuid.UUID) -> dict:
    """Arguments for notify(): a portal path, or a link that opens only this record."""
    if has_login(db, org_id, email):
        return {"path": portal_path}
    return {"link": create_link(db, kind, subject_id, LINK_LIFE[kind])}
