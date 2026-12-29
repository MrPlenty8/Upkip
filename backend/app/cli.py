"""Operational commands: python -m app.cli <command>"""

import argparse
import getpass
import os
import sys

import psycopg
from sqlalchemy import select
from sqlalchemy.engine import make_url

from app.config import get_settings


def create_databases() -> None:
    """Create the development and test databases when missing."""
    url = make_url(get_settings().database_url)
    port = int(os.environ.get("PGPORT", url.port or 5432))
    with psycopg.connect(host=url.host, port=port, user=url.username, password=url.password,
                         dbname="postgres", autocommit=True) as c:
        existing = {r[0] for r in c.execute("SELECT datname FROM pg_database")}
        for name in (url.database, f"{url.database}_test"):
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
        db.add_all([org, user, Membership(user=user, org=org, role="sysadmin")])
        audit.record(db, "cli", "user.admin_created", user, org_id=org.id)
    print(f"created administrator {email}")


def main() -> int:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("create-databases")
    admin = sub.add_parser("create-admin")
    admin.add_argument("--email", required=True)
    admin.add_argument("--name", required=True)
    admin.add_argument("--company", default="Upkeep")
    args = parser.parse_args()
    if args.command == "create-databases":
        create_databases()
    elif args.command == "create-admin":
        create_admin(args.email, args.name, args.company)
    return 0


if __name__ == "__main__":
    sys.exit(main())
