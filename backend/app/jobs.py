"""Durable background jobs in PostgreSQL: retry with backoff, then a visible failure queue.

Delivery is at least once, so every handler must be safe to run twice.
"""

import logging
import random
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import audit
from app.clock import now
from app.config import get_settings
from app.db import SessionLocal
from app.models.core import Job, StaffAlert
from app.providers import PermanentError

log = logging.getLogger("upkeep.jobs")
LEASE = timedelta(minutes=5)

Handler = Callable[[Session, dict], None]
_handlers: dict[str, Handler] = {}
_on_dead: dict[str, Handler] = {}


def handler(kind: str):
    def register(fn: Handler) -> Handler:
        _handlers[kind] = fn
        return fn

    return register


def on_dead(kind: str):
    def register(fn: Handler) -> Handler:
        _on_dead[kind] = fn
        return fn

    return register


def enqueue(
    db: Session, kind: str, payload: dict, *, owner_role: str, dedupe_key: str | None = None,
    run_at: datetime | None = None,
) -> bool:
    """Queue in the caller's transaction. Returns False when dedupe_key already exists."""
    t = now()
    result = db.execute(
        insert(Job)
        .values(
            id=uuid.uuid4(), kind=kind, payload=payload, status="queued", attempts=0,
            max_attempts=get_settings().job_max_attempts, run_at=run_at or t, dedupe_key=dedupe_key,
            owner_role=owner_role, created_at=t, updated_at=t,
        )
        .on_conflict_do_nothing(index_elements=["dedupe_key"])
    )
    return result.rowcount == 1


def alert(
    db: Session, kind: str, title: str, entity, *, owner_role: str, dedupe: str = "",
    assignee_id=None, severity: str = "normal",
) -> bool:
    """Raise a staff alert once per (kind, entity, dedupe)."""
    t = now()
    result = db.execute(
        insert(StaffAlert)
        .values(
            id=uuid.uuid4(), kind=kind, title=title[:300], entity_type=entity.__tablename__,
            entity_id=str(entity.id), owner_role=owner_role, assignee_id=assignee_id, severity=severity,
            dedupe_key=f"{kind}:{entity.id}:{dedupe}", created_at=t, updated_at=t,
        )
        .on_conflict_do_nothing(index_elements=["dedupe_key"])
    )
    return result.rowcount == 1


def _claim(db: Session) -> Job | None:
    t = now()
    job = db.scalar(
        select(Job)
        .where(
            or_(
                and_(Job.status == "queued", Job.run_at <= t),
                and_(Job.status == "running", Job.locked_until < t),  # worker died mid-job
            )
        )
        .order_by(Job.run_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if job:
        job.status, job.locked_until = "running", t + LEASE
        job.attempts += 1
    db.commit()
    return job


def _fail(db: Session, job_id: uuid.UUID, exc: Exception) -> None:
    job = db.get(Job, job_id, with_for_update=True, populate_existing=True)
    job.last_error = f"{type(exc).__name__}: {exc}"[:2000]
    job.locked_until = None
    if isinstance(exc, PermanentError) or job.attempts >= job.max_attempts:
        job.status = "dead"
        audit.record(db, "system", "job.dead", job, kind=job.kind, error=job.last_error, attempts=job.attempts)
        alert(db, "job_failed", f"Automation failed: {job.kind}", job, owner_role=job.owner_role,
              dedupe=str(job.attempts), severity="high")
        if job.kind in _on_dead:
            _on_dead[job.kind](db, job.payload)
    else:
        delay = get_settings().job_backoff_seconds * 4 ** (job.attempts - 1)
        job.status = "queued"
        job.run_at = now() + timedelta(seconds=delay * random.uniform(1, 1.25))
    db.commit()


def run_one() -> bool:
    """Claim and run one due job. Returns False when nothing is due."""
    with SessionLocal() as db:
        job = _claim(db)
        if job is None:
            return False
        try:
            fn = _handlers.get(job.kind)
            if fn is None:
                raise PermanentError(f"no handler for {job.kind}")
            fn(db, job.payload)
            job.status, job.locked_until, job.last_error = "done", None, None
            db.commit()
        except Exception as exc:
            db.rollback()
            log.warning("job %s (%s) attempt %s failed: %s", job.id, job.kind, job.attempts, type(exc).__name__)
            _fail(db, job.id, exc)
        return True


def drain(limit: int = 1000) -> int:
    count = 0
    while count < limit and run_one():
        count += 1
    return count
