from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.core import Membership, Organization, User


def least_loaded(db: Session, role: str, owner_column, open_filter) -> User | None:
    """Active staff member in `role` with the fewest open items; None when nobody holds the role."""
    load = select(func.count()).where(owner_column == User.id, open_filter).correlate(User).scalar_subquery()
    return db.scalar(
        select(User)
        .join(Membership, Membership.user_id == User.id)
        .join(Organization, Organization.id == Membership.org_id)
        .where(Organization.kind == "internal", Membership.role == role, Membership.is_active, User.is_active)
        .order_by(load, User.created_at)
        .limit(1)
    )


def is_staff_user(db: Session, user_id) -> bool:
    return db.scalar(
        select(Membership.id)
        .join(Organization, Organization.id == Membership.org_id)
        .where(Membership.user_id == user_id, Membership.is_active, Organization.kind == "internal")
    ) is not None
