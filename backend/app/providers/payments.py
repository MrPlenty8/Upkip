"""Payment links. No live adapter exists: the provider ("YUCO") is not confirmed."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from app.config import get_settings


@dataclass(frozen=True)
class CreatedLink:
    external_id: str
    url: str


class PaymentProvider(Protocol):
    name: str

    def create_link(self, *, idempotency_key: str, reference: str, amount: Decimal, currency: str) -> CreatedLink:
        """Must return the same link when called again with the same idempotency key."""


class FakePayments:
    name = "fake"

    def create_link(self, *, idempotency_key: str, reference: str, amount: Decimal, currency: str) -> CreatedLink:
        external_id = f"fakelink-{idempotency_key}"
        return CreatedLink(external_id, f"{get_settings().public_base_url}/practice-payment/{external_id}")


def payment_provider() -> PaymentProvider | None:
    return FakePayments() if get_settings().payment_provider == "fake" else None
