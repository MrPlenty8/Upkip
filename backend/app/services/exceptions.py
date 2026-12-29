from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit, jobs
from app.clock import add_business_minutes, now
from app.context import Principal
from app.errors import Conflict
from app.models.fulfillment import ExceptionCase
from app.refs import next_ref

# kind: (severity, owner role, next action, customer communication plan)
PLAYBOOK = {
    "stockout": ("high", "sourcing", "Buy stock or agree a new date", "Tell the customer if the promised date moves"),
    "short_pick": ("high", "warehouse", "Recount the shelf and correct stock", "None unless the date moves"),
    "damaged_item": ("high", "warehouse", "Void the package and repack good stock", "None unless the date moves"),
    "wrong_item": ("high", "warehouse", "Void the package and repack the right item", "None unless the date moves"),
    "address_problem": ("high", "support", "Confirm the address with the customer", "Contact the customer today"),
    "late_dispatch": ("normal", "ops_manager", "Reprioritize the order", "Send a delay notice"),
    "delivery_failure": ("critical", "support", "Call the carrier and rebook delivery", "Contact the customer today"),
    "missing_documentation": ("normal", "ops_manager", "Obtain the missing document", "Tell the customer if delivery is held"),
    "payment_mismatch": ("high", "finance", "Compare the payment with the invoice", "Contact the customer if money is missing"),
    "other": ("normal", "ops_manager", "Review and decide", "Decide whether to tell the customer"),
}
RESPONSE_MINUTES = {"low": 1080, "normal": 540, "high": 240, "critical": 60}


def open_exception(
    db: Session, kind: str, description: str, *, order=None, shipment=None, actor: Principal | str = "system",
    dedupe: str | None = None, severity: str | None = None, owner_id=None, next_action: str = "",
    communication_plan: str = "", due_at: datetime | None = None,
) -> ExceptionCase:
    if dedupe and (existing := db.scalar(select(ExceptionCase).where(ExceptionCase.dedupe_key == dedupe))):
        return existing
    default_severity, role, action, plan = PLAYBOOK[kind]
    severity = severity or default_severity
    case = ExceptionCase(
        ref=next_ref(db, "EXC"), dedupe_key=dedupe, kind=kind, description=description, severity=severity,
        order_id=order.id if order else None, shipment_id=shipment.id if shipment else None, owner_role=role,
        owner_id=owner_id, next_action=next_action or action, communication_plan=communication_plan or plan,
        due_at=due_at or add_business_minutes(now(), RESPONSE_MINUTES[severity]),
    )
    db.add(case)
    audit.record(db, actor, "exception.opened", case, org_id=order.org_id if order else None, kind=kind, ref=case.ref)
    jobs.alert(db, "exception", f"{case.ref}: {kind.replace('_', ' ')}" + (f" on {order.ref}" if order else ""), case,
               owner_role=role, assignee_id=owner_id, severity=severity)
    return case


def resolve(db: Session, me: Principal | str, case: ExceptionCase, resolution: str) -> None:
    if case.status == "resolved":
        raise Conflict("This exception is already resolved.")
    case.status, case.resolution, case.resolved_at = "resolved", resolution, now()
    audit.record(db, me, "exception.resolved", case, resolution=resolution)
