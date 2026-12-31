"""Operational commands: python -m app.cli <command>"""

import argparse
import getpass
import os
import sys

import psycopg
from sqlalchemy import select
from sqlalchemy.engine import make_url

from app.config import get_settings

DEMO_PASSWORD = "upkip-local-demo"  # noqa: S105 - local demonstration only


def create_databases() -> None:
    """Create the development and test databases when missing."""
    url = make_url(get_settings().database_url)
    port = int(os.environ.get("PGPORT", url.port or 5432))
    with psycopg.connect(host=url.host, port=port, user=url.username, password=url.password,
                         dbname="postgres", autocommit=True) as c:
        existing = {r[0] for r in c.execute("SELECT datname FROM pg_database")}
        for name in (url.database, f"{url.database}_test", f"{url.database}_e2e"):
            if name not in existing:
                c.execute(psycopg.sql.SQL("CREATE DATABASE {}").format(psycopg.sql.Identifier(name)))
                print(f"created database {name}")


def create_admin(email: str, name: str, company: str) -> None:
    from app import audit
    from app.db import SessionLocal
    from app.models.core import Membership, Organization, User
    from app.security import check_password_strength, hash_password

    password = os.environ.get("ADMIN_PASSWORD") or getpass.getpass("Password (12+ characters): ")
    check_password_strength(password, email)
    with SessionLocal.begin() as db:
        org = db.scalar(select(Organization).where(Organization.kind == "internal"))
        if org is None:
            org = Organization(kind="internal", name=company)
        user = User(email=email.lower(), name=name, password_hash=hash_password(password))
        db.add_all([org, user, Membership(user=user, org=org, role="admin")])
        audit.record(db, "cli", "user.admin_created", user, org_id=org.id)
    print(f"created administrator {email}")


def outreach_forget(ref: str) -> None:
    """Remove the copy of one request from the Outreach dashboard. The original here is not touched."""
    from app import audit
    from app.db import SessionLocal
    from app.models.rfq import Rfq
    from app.services import outreach

    if not get_settings().outreach_intake_url:
        raise SystemExit("The Outreach connection is switched off.")
    with SessionLocal.begin() as db:
        rfq = db.scalar(select(Rfq).where(Rfq.ref == ref))
        if rfq is None:
            raise SystemExit(f"No request {ref}.")
        if outreach.queue(db, "request.deleted", rfq):
            audit.record(db, "cli", "rfq.outreach_copy_removed", rfq, ref=ref)
    print(f"The worker will remove the copy of {ref}.")


def seed() -> None:
    """Demonstration accounts, stock and a supplier. Development and test only; safe to repeat."""
    from decimal import Decimal

    from app.db import SessionLocal
    from app.models.core import Membership, Organization, User
    from app.models.fulfillment import InventoryItem, StockMovement
    from app.models.quoting import Supplier
    from app.security import hash_password
    from app.services.contacts import set_consent

    if get_settings().app_env not in ("development", "test"):
        raise SystemExit("Refusing to seed outside development.")
    hashed = hash_password(DEMO_PASSWORD)
    with SessionLocal.begin() as db:
        def org(kind: str, name: str) -> Organization:
            row = db.scalar(select(Organization).where(Organization.kind == kind, *([] if kind == "internal" else [Organization.name == name])))
            if row is None:
                row = Organization(kind=kind, name=name, country="South Africa" if kind == "internal" else "Congo", currency="USD")
                db.add(row)
                db.flush()
            return row

        def person(owner: Organization, email: str, name: str, role: str) -> None:
            if db.scalar(select(User.id).where(User.email == email)):
                return
            user = User(email=email, name=name, password_hash=hashed)
            db.add_all([user, Membership(user=user, org=owner, role=role)])
            set_consent(db, "email", email, "opted_in", "seed")

        internal = org("internal", "Upkip")
        person(internal, "admin@upkip.example", "Demo Admin", "admin")
        customer = org("customer", "Demo Mining")
        person(customer, "client@demo-mining.example", "Demo Client", "client")
        if not db.scalar(select(Supplier.id)):
            db.add(Supplier(name="Example Pump Works", contact_name="Sales desk", email="sales@example-pumps.example",
                            country="South Africa", notes="Demonstration supplier"))
        if not db.scalar(select(InventoryItem.id)):
            item = InventoryItem(sku="GLV-NIT-L", name="Nitrile gloves, large, box of 100", unit="box", location="A-01",
                                 on_hand=Decimal(200), reserved=Decimal(0), reorder_level=Decimal(20))
            db.add(item)
            db.flush()
            db.add(StockMovement(item_id=item.id, kind="adjustment", quantity=Decimal(200), reason="seed", actor="seed"))
    print(f"Seeded. Every demo account uses the password: {DEMO_PASSWORD}")


def main() -> int:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("create-databases")
    sub.add_parser("seed")
    admin = sub.add_parser("create-admin")
    admin.add_argument("--email", required=True)
    admin.add_argument("--name", required=True)
    admin.add_argument("--company", default="Upkip")
    forget = sub.add_parser("outreach-forget")
    forget.add_argument("ref")
    args = parser.parse_args()
    if args.command == "create-databases":
        create_databases()
    elif args.command == "seed":
        seed()
    elif args.command == "create-admin":
        create_admin(args.email, args.name, args.company)
    elif args.command == "outreach-forget":
        outreach_forget(args.ref)
    return 0


if __name__ == "__main__":
    sys.exit(main())
