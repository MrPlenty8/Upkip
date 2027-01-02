import hashlib
import hmac
import secrets
import uuid
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy.orm import Session

from app.clock import now
from app.config import get_settings
from app.errors import DomainError, Invalid
from app.models.core import AccessLink

_hasher = PasswordHasher()
_DUMMY = _hasher.hash("timing-equalizer")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, stored: str | None) -> bool:
    try:
        return _hasher.verify(stored or _DUMMY, password) and stored is not None
    except (VerificationError, InvalidHashError):
        return False


def check_password_strength(password: str, email: str) -> None:
    if len(password) < 12:
        raise Invalid("Use at least 12 characters.", fields={"password": "Use at least 12 characters."})
    if password.lower() == email.lower() or len(set(password)) < 5:
        raise Invalid("Choose a less predictable password.", fields={"password": "Choose a less predictable password."})


def new_token() -> str:
    return secrets.token_urlsafe(32)


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _sign(value: str) -> str:
    return hmac.new(get_settings().secret_key.encode(), value.encode(), hashlib.sha256).hexdigest()


def reply_code(ticket_ref: str) -> str:
    """Unguessable code that lets a reply from any address join a ticket."""
    return f"{ticket_ref}-{_sign(f'ticket-reply:{ticket_ref}')[:16]}"


def webhook_signature(body: bytes) -> str:
    return hmac.new(get_settings().webhook_secret.encode(), body, hashlib.sha256).hexdigest()


def create_link(db: Session, kind: str, subject_id: uuid.UUID, ttl: timedelta) -> AccessLink:
    link = AccessLink(kind=kind, subject_id=subject_id, expires_at=now() + ttl)
    db.add(link)
    db.flush()
    return link


def link_token(link: AccessLink) -> str:
    return f"{link.id.hex}.{_sign(f'{link.kind}:{link.id.hex}')}"


LINK_PATHS = {
    "invite": "/set-password", "reset": "/set-password", "quote": "/q", "invoice": "/i", "request": "/m", "ticket": "/m",
    "driver": "/d",
}


def link_url(link: AccessLink) -> str:
    return f"{get_settings().public_base_url}{LINK_PATHS[link.kind]}/{link_token(link)}"


class LinkInvalid(DomainError):
    status = 410
    code = "link_invalid"

    def __init__(self) -> None:
        super().__init__("This link has expired or is no longer valid. Ask for a new one.")


def resolve_link(db: Session, token: str, *kinds: str, lock: bool = False) -> AccessLink:
    raw_id, _, signature = token.partition(".")
    try:
        link_id = uuid.UUID(hex=raw_id)
    except ValueError:
        raise LinkInvalid from None
    link = db.get(AccessLink, link_id, with_for_update=lock)
    if (
        link is None
        or link.kind not in kinds
        or not hmac.compare_digest(signature.encode(), _sign(f"{link.kind}:{link.id.hex}").encode())
        or link.revoked_at
        or link.used_at
        or link.expires_at <= now()
    ):
        raise LinkInvalid
    return link
