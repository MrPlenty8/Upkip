from sqlalchemy import text
from sqlalchemy.orm import Session

from app.clock import now


def next_ref(db: Session, prefix: str) -> str:
    year = now().year
    value = db.scalar(
        text(
            "INSERT INTO ref_counters (prefix, year, value) VALUES (:p, :y, 1) "
            "ON CONFLICT (prefix, year) DO UPDATE SET value = ref_counters.value + 1 RETURNING value"
        ),
        {"p": prefix, "y": year},
    )
    return f"{prefix}-{year}-{value:06d}"
