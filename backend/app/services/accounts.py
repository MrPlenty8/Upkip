from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import audit
from app.clock import now
from app.config import get_settings
from app.context import Principal
from app.errors import Conflict, Invalid
from app.models.core import AccessLink, AuthSession, Membership, Organization, User
from app.permissions import CUSTOMER_ROLES, STAFF_ROLES
from app.security import create_link, hash_password, new_token, sha256
from app.services.contacts import set_consent
from app.services.notify import Contact, notify


def start_session(db: Session, membership: Membership) -> str:
    token = new_token()
    db.add(
        AuthSession(
            token_hash=sha256(token), membership_id=membership.id,
            expires_at=now() + timedelta(hours=get_settings().session_hours),
        )
    )
    return token


def revoke_sessions(db: Session, user: User) -> None:
    ids = select(Membership.id).where(Membership.user_id == user.id)
    db.execute(
        update(AuthSession)
        .where(AuthSession.membership_id.in_(ids), AuthSession.revoked_at.is_(None))
        .values(revoked_at=now())
    )


def send_password_link(db: Session, user: User, kind: str, ttl: timedelta) -> None:
    db.execute(
        update(AccessLink)
        .where(AccessLink.subject_id == user.id, AccessLink.kind.in_(["invite", "reset"]), AccessLink.used_at.is_(None))
        .values(revoked_at=now())
    )
    link = create_link(db, kind, user.id, ttl)
    notify(db, kind, Contact.of(user), user, dedupe=str(link.id), link=link)


def invite(db: Session, actor: Principal, org: Organization, email: str, name: str, role: str, phone: str | None = None) -> Membership:
    allowed = STAFF_ROLES if org.kind == "internal" else CUSTOMER_ROLES
    if role not in allowed:
        raise Invalid("Choose a role that belongs to this organization.", fields={"role": "Not valid here."})
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email, name=name, phone=phone)
        db.add(user)
        db.flush()
    elif db.scalar(select(Membership.id).where(Membership.user_id == user.id)):
        # One person, one organization: mixing staff and customer access on a login is unsafe.
        raise Conflict("That email address already has an account.")
    member = Membership(user=user, org=org, role=role)
    db.add(member)
    set_consent(db, "email", email, "opted_in", "invite")
    audit.record(db, actor, "user.invited", user, org_id=org.id, role=role)
    send_password_link(db, user, "invite", timedelta(days=7))
    return member


def change_member(db: Session, actor: Principal, member: Membership, role: str | None, is_active: bool | None) -> None:
    if member.user_id == actor.user.id:
        raise Conflict("You cannot change your own access.")
    allowed = STAFF_ROLES if member.org.kind == "internal" else CUSTOMER_ROLES
    if role is not None and role not in allowed:
        raise Invalid("Choose a role that belongs to this organization.", fields={"role": "Not valid here."})
    before = {"role": member.role, "is_active": member.is_active}
    if role is not None:
        member.role = role
    if is_active is not None:
        member.is_active = is_active
    revoke_sessions(db, member.user)
    audit.record(db, actor, "user.access_changed", member.user, org_id=member.org_id, before=before,
                 after={"role": member.role, "is_active": member.is_active})


def set_password(db: Session, user: User, password: str) -> None:
    user.password_hash = hash_password(password)
    revoke_sessions(db, user)
