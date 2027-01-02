from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import Field
from sqlalchemy import select

from app import audit
from app.clock import now
from app.config import get_settings
from app.context import COOKIE, Me
from app.db import Db
from app.errors import Invalid, Unauthenticated
from app.models.core import Membership, User
from app.ratelimit import hit
from app.schemas import Email, Input, Phone
from app.security import check_password_strength, resolve_link, verify_password
from app.services import accounts
from app.services.contacts import CHANNELS, consent_status, set_consent

router = APIRouter(prefix="/auth", tags=["auth"])


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


class Login(Input):
    email: Email
    password: str = Field(max_length=200)


class ResetRequest(Input):
    email: Email


class NewPassword(Input):
    token: str = Field(max_length=200)
    password: str = Field(max_length=200)


class ConsentChange(Input):
    channel: Literal["email", "sms", "whatsapp"]
    opted_in: bool


class ProfileChange(Input):
    phone: Phone | None = None
    preferred_channel: Literal["email", "sms", "whatsapp"]


def _profile(db, me) -> dict:
    user = me.user
    return {
        "id": user.id, "name": user.name, "email": user.email, "phone": user.phone,
        "preferred_channel": user.preferred_channel, "role": me.role,
        "organization": {"id": me.org.id, "name": me.org.name},
        "is_staff": me.is_staff, "permissions": sorted(me.permissions),
        "outreach_url": get_settings().outreach_url if me.is_staff else "",
        "consents": {
            c: consent_status(db, c, a) == "opted_in" if (a := user.email if c == "email" else user.phone) else False
            for c in CHANNELS
        },
    }


@router.post("/login")
def login(data: Login, request: Request, response: Response, db: Db):
    hit("login-ip", client_ip(request), 30, 900)
    hit("login-email", data.email, 10, 900)
    user = db.scalar(select(User).where(User.email == data.email))
    ok = verify_password(data.password, user.password_hash if user else None)
    member = user and db.scalar(select(Membership).where(Membership.user_id == user.id, Membership.is_active))
    if not ok or not user.is_active or member is None or not member.org.is_active:
        raise Unauthenticated("Email or password is incorrect.")
    token = accounts.start_session(db, member)
    audit.record(db, user.name, "auth.login", user, org_id=member.org_id)
    s = get_settings()
    response.set_cookie(COOKIE, token, max_age=s.session_hours * 3600, httponly=True, samesite="lax",
                        secure=s.cookie_secure, path="/")
    return {"is_staff": member.org.kind == "internal"}


@router.post("/logout", status_code=204)
def logout(me: Me, response: Response):
    me.session.revoked_at = now()
    response.delete_cookie(COOKIE, path="/")


@router.get("/me")
def get_me(me: Me, db: Db):
    return _profile(db, me)


@router.patch("/me")
def update_me(data: ProfileChange, me: Me, db: Db):
    if data.preferred_channel != "email" and not data.phone:
        raise Invalid("Add a phone number first.", fields={"phone": "Required for SMS or WhatsApp."})
    me.user.phone, me.user.preferred_channel = data.phone, data.preferred_channel
    audit.record(db, me, "user.profile_changed", me.user)
    return _profile(db, me)


@router.post("/me/consent")
def change_consent(data: ConsentChange, me: Me, db: Db):
    address = me.user.email if data.channel == "email" else me.user.phone
    if not address:
        raise Invalid("Add a phone number first.", fields={"phone": "Required for SMS or WhatsApp."})
    status = "opted_in" if data.opted_in else "opted_out"
    set_consent(db, data.channel, address, status, "portal")
    audit.record(db, me, "consent.changed", me.user, channel=data.channel, status=status)
    return _profile(db, me)


@router.post("/password/request", status_code=202)
def request_reset(data: ResetRequest, request: Request, db: Db):
    hit("reset-ip", client_ip(request), 10, 3600)
    hit("reset-email", data.email, 5, 3600)
    user = db.scalar(select(User).where(User.email == data.email, User.is_active))
    if user:
        accounts.send_password_link(db, user, "reset", timedelta(hours=1))
    # Same answer either way, so this cannot be used to discover accounts.
    return {"message": "If that address has an account, we sent a link."}


@router.post("/password/set")
def set_password(data: NewPassword, request: Request, db: Db):
    hit("set-password", client_ip(request), 20, 900)
    link = resolve_link(db, data.token, "invite", "reset", lock=True)
    user = db.get(User, link.subject_id)
    check_password_strength(data.password, user.email)
    accounts.set_password(db, user, data.password)
    link.used_at = now()
    audit.record(db, user.name, "auth.password_set", user)
    return {"email": user.email}
