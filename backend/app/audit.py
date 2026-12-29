from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session

from app.context import Principal, request_id_var
from app.models.core import AuditLog


def _plain(value):
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set):
        return [_plain(v) for v in value]
    if isinstance(value, Decimal | UUID):
        return str(value)
    if isinstance(value, date | datetime):
        return value.isoformat()
    return value


def record(db: Session, actor: Principal | str, action: str, entity, *, org_id=None, **data) -> None:
    """Add an audit row in the caller's transaction."""
    who = actor if isinstance(actor, str) else actor.user.name
    db.flush()
    db.add(
        AuditLog(
            actor_user_id=None if isinstance(actor, str) else actor.user.id,
            actor=who[:200],
            action=action,
            entity_type=entity.__tablename__,
            entity_id=str(entity.id),
            org_id=org_id or getattr(entity, "org_id", None),
            request_id=request_id_var.get(),
            data=_plain(data),
        )
    )
