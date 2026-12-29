"""Organizations, people, audit trail, staff directory."""

import uuid
from typing import Literal

from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from app import audit
from app.context import Principal, customer, get_or_404, staff
from app.db import Db
from app.errors import NotFound
from app.models.core import AuditLog, Membership, Organization
from app.permissions import STAFF_ROLES
from app.schemas import Currency, Email, Input, NameStr, Phone
from app.services import accounts

router = APIRouter(tags=["admin"])


class OrgIn(Input):
    name: NameStr
    country: str = Field("", max_length=80)
    currency: Currency = "ZAR"


class OrgChange(Input):
    name: NameStr | None = None
    country: str | None = Field(None, max_length=80)
    currency: Currency | None = None
    is_active: bool | None = None


class InviteIn(Input):
    email: Email
    name: NameStr
    phone: Phone | None = None
    role: str


class TeamInvite(InviteIn):
    role: Literal["customer_admin", "customer_user"]


class MemberChange(Input):
    role: str | None = None
    is_active: bool | None = None


def member_out(m: Membership) -> dict:
    return {
        "id": m.id, "user_id": m.user_id, "name": m.user.name, "email": m.user.email, "role": m.role,
        "is_active": m.is_active, "has_password": m.user.password_hash is not None,
    }


def org_out(o: Organization) -> dict:
    return {"id": o.id, "name": o.name, "country": o.country, "currency": o.currency, "is_active": o.is_active}


def members(db, org_id) -> list[dict]:
    rows = db.scalars(
        select(Membership).where(Membership.org_id == org_id).options(joinedload(Membership.user))
        .order_by(Membership.created_at)
    )
    return [member_out(m) for m in rows]


def customer_org(db, org_id: uuid.UUID) -> Organization:
    org = get_or_404(db, Organization, org_id, "Customer")
    if org.kind != "customer":
        raise NotFound("Customer")
    return org


@router.get("/ops/customers")
def list_customers(db: Db, _: Principal = staff("customer.view")):
    rows = db.scalars(select(Organization).where(Organization.kind == "customer").order_by(Organization.name))
    return [org_out(o) for o in rows]


@router.post("/ops/customers", status_code=201)
def create_customer(data: OrgIn, db: Db, me: Principal = staff("customer.manage")):
    org = Organization(kind="customer", **data.model_dump())
    db.add(org)
    audit.record(db, me, "customer.created", org, org_id=org.id, name=org.name)
    return org_out(org)


@router.get("/ops/customers/{org_id}")
def get_customer(org_id: uuid.UUID, db: Db, _: Principal = staff("customer.view")):
    org = customer_org(db, org_id)
    return org_out(org) | {"members": members(db, org.id)}


@router.patch("/ops/customers/{org_id}")
def change_customer(org_id: uuid.UUID, data: OrgChange, db: Db, me: Principal = staff("customer.manage")):
    org = customer_org(db, org_id)
    changes = data.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(org, k, v)
    audit.record(db, me, "customer.changed", org, org_id=org.id, changes=changes)
    return org_out(org)


@router.post("/ops/customers/{org_id}/invite", status_code=201)
def invite_customer(org_id: uuid.UUID, data: InviteIn, db: Db, me: Principal = staff("customer.manage")):
    m = accounts.invite(db, me, customer_org(db, org_id), data.email, data.name, data.role, data.phone)
    return member_out(m)


@router.patch("/ops/customers/{org_id}/members/{member_id}")
def change_customer_member(
    org_id: uuid.UUID, member_id: uuid.UUID, data: MemberChange, db: Db, me: Principal = staff("customer.manage")
):
    m = db.scalar(select(Membership).where(Membership.id == member_id, Membership.org_id == customer_org(db, org_id).id))
    if m is None:
        raise NotFound("Member")
    accounts.change_member(db, me, m, data.role, data.is_active)
    return member_out(m)


@router.get("/ops/staff")
def list_staff(db: Db, me: Principal = staff("staff.view")):
    rows = members(db, me.org.id)
    if not me.can("user.manage"):
        rows = [{k: r[k] for k in ("user_id", "name", "role", "is_active")} for r in rows]
    return {"members": rows, "roles": sorted(STAFF_ROLES)}


@router.post("/ops/staff", status_code=201)
def invite_staff(data: InviteIn, db: Db, me: Principal = staff("user.manage")):
    return member_out(accounts.invite(db, me, me.org, data.email, data.name, data.role, data.phone))


@router.patch("/ops/staff/{member_id}")
def change_staff(member_id: uuid.UUID, data: MemberChange, db: Db, me: Principal = staff("user.manage")):
    m = db.scalar(select(Membership).where(Membership.id == member_id, Membership.org_id == me.org.id))
    if m is None:
        raise NotFound("Member")
    accounts.change_member(db, me, m, data.role, data.is_active)
    return member_out(m)


@router.get("/portal/team")
def list_team(db: Db, me: Principal = customer("portal.team")):
    return members(db, me.org.id)


@router.post("/portal/team", status_code=201)
def invite_team(data: TeamInvite, db: Db, me: Principal = customer("portal.team")):
    return member_out(accounts.invite(db, me, me.org, data.email, data.name, data.role, data.phone))


@router.patch("/portal/team/{member_id}")
def change_team(member_id: uuid.UUID, data: MemberChange, db: Db, me: Principal = customer("portal.team")):
    m = db.scalar(select(Membership).where(Membership.id == member_id, Membership.org_id == me.org.id))
    if m is None:
        raise NotFound("Member")
    accounts.change_member(db, me, m, data.role, data.is_active)
    return member_out(m)


@router.get("/ops/audit")
def audit_trail(
    db: Db, _: Principal = staff("audit.view"), entity_id: str | None = None, action: str | None = None,
    page: int = 1,
):
    query = select(AuditLog)
    if entity_id:
        query = query.where(AuditLog.entity_id == entity_id)
    if action:
        query = query.where(AuditLog.action.startswith(action, autoescape=True))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(query.order_by(AuditLog.id.desc()).limit(50).offset(50 * (max(page, 1) - 1)))
    return {
        "total": total,
        "items": [
            {"id": r.id, "at": r.at, "actor": r.actor, "action": r.action, "entity_type": r.entity_type,
             "entity_id": r.entity_id, "data": r.data}
            for r in rows
        ],
    }
