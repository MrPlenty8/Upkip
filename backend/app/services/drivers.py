"""Our own drivers update a delivery from a private link on their phone. No login, no prices."""

from datetime import timedelta

from sqlalchemy.orm import Session

from app import audit
from app.clock import now
from app.context import Principal
from app.errors import Conflict, Invalid
from app.models.core import AccessLink
from app.models.fulfillment import Order, Shipment
from app.security import create_link, link_url
from app.services import documents, fulfillment
from app.services.privacy import check_customer_text

LINK_LIFE = timedelta(days=60)


def revoke(db: Session, me: Principal, shipment: Shipment) -> None:
    if shipment.driver_link_id:
        db.get(AccessLink, shipment.driver_link_id).revoked_at = now()
        shipment.driver_link_id = None
        audit.record(db, me, "shipment.driver_link_revoked", shipment)


def assign(db: Session, me: Principal, shipment: Shipment, name: str, phone: str | None) -> None:
    """Name the driver and make a new link. The previous driver's link stops working."""
    if shipment.status == "delivered":
        raise Conflict("This shipment was already delivered.")
    revoke(db, me, shipment)
    link = create_link(db, "driver", shipment.id, LINK_LIFE)
    shipment.driver_name, shipment.driver_phone, shipment.driver_link_id = name, phone, link.id
    audit.record(db, me, "shipment.driver_assigned", shipment, driver=name)


def url(db: Session, shipment: Shipment) -> str | None:
    link = db.get(AccessLink, shipment.driver_link_id) if shipment.driver_link_id else None
    return link_url(link) if link and link.expires_at > now() else None


def update(db: Session, order: Order, shipment: Shipment, key: str, status: str, *, location: str, note: str,
           received_by: str, photos: list) -> None:
    if status == "delivered" and not received_by:
        raise Invalid("Who received the goods?", fields={"received_by": "Required."})
    if status == "exception" and not note:
        raise Invalid("Tell us what went wrong.", fields={"note": "Required."})
    external_id = f"driver:{shipment.id}:{key}"
    if shipment.status == "delivered" and not any(e.external_id == external_id for e in shipment.tracking):
        raise Conflict("This delivery is already finished.")
    try:
        check_customer_text(db, location)
    except Invalid:  # customers see the place, so keep a supplier's name out of it without telling the driver why
        note, location = f"{note} (place: {location})".strip(), ""
    who = f"{shipment.driver_name} (driver)"
    if not fulfillment.add_tracking(db, who, order, shipment, status, now(), location, note, external_id, "driver"):
        return  # the same tap again after a lost connection
    if status == "delivered":
        shipment.received_by = received_by
    documents.store(db, photos, shipment, "delivery_proof", org_id=order.org_id, customer_visible=False)
