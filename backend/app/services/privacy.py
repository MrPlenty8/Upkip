import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import Invalid
from app.models.quoting import Supplier


def check_customer_text(db: Session, *texts: str) -> None:
    """Refuse free text for customers that names a supplier."""
    joined = " ".join(texts).casefold()
    for name in db.scalars(select(Supplier.name)):
        if re.search(rf"(?<!\w){re.escape(name.casefold())}(?!\w)", joined):
            raise Invalid(f"Customers would see “{name}”, which is private. Remove it.", code="private_text")
