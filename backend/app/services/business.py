"""The company details, terms and habits that fill in every quote and invoice."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.core import BusinessProfile


def profile(db: Session) -> BusinessProfile:
    """The saved profile, or the defaults while nobody has filled it in."""
    row = db.scalar(select(BusinessProfile))
    if row:
        return row
    defaults = {c.name: c.default.arg for c in BusinessProfile.__table__.columns
                if c.default is not None and c.default.is_scalar}
    return BusinessProfile(**defaults | {"invoice_due_days": get_settings().invoice_due_days})


def seller(db: Session, *, bank: bool = False) -> dict:
    """What a customer sees about us. Bank details appear on invoices only."""
    p = profile(db)
    keys = ("company_name", "address", "email", "phone", "registration_number", "vat_number")
    return {k: getattr(p, k) for k in keys} | ({"bank_details": p.bank_details} if bank else {})
