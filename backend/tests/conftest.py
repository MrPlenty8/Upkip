import os
import tempfile

from sqlalchemy.engine import make_url

_default = "postgresql+psycopg://fulfillment:change-me-local-only@localhost:5432/fulfillment"
_url = make_url(os.environ.get("DATABASE_URL", _default))
if not _url.database.endswith("_test"):
    _url = _url.set(database=f"{_url.database}_test")
os.environ["DATABASE_URL"] = _url.render_as_string(hide_password=False)
os.environ["APP_ENV"] = "test"
os.environ["STORAGE_DIR"] = tempfile.mkdtemp(prefix="upkip-test-") + "/uploads"
os.environ.setdefault("REDIS_URL", "")
os.environ["OUTREACH_INTAKE_URL"] = ""  # a real .env must never send test requests to the live dashboard

import itertools  # noqa: E402

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app import ratelimit  # noqa: E402
from app.db import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402
from app.models.core import Membership, Organization, User  # noqa: E402
from app.security import hash_password  # noqa: E402

PASSWORD = "correct horse battery"
_HASH = hash_password(PASSWORD)
_n = itertools.count(1)


@pytest.fixture(scope="session", autouse=True)
def schema():
    with engine.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture(autouse=True)
def clean(schema):
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with engine.begin() as c:
        c.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    ratelimit.reset()


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


def anonymous() -> TestClient:
    return TestClient(app, headers={"X-Upkip-Client": "test"})


class World:
    """Creates organizations and signed-in clients."""

    def __init__(self):
        self._staff: dict[str, TestClient] = {}
        self.anon = anonymous()
        with SessionLocal.begin() as s:
            org = Organization(kind="internal", name="Operator")
            s.add(org)
            s.flush()
            self.internal_id = org.id

    def org(self, name: str) -> str:
        with SessionLocal.begin() as s:
            org = Organization(kind="customer", name=name, currency="ZAR")
            s.add(org)
            s.flush()
            return str(org.id)

    def login(self, org_id, role: str, email: str | None = None, phone: str | None = None) -> TestClient:
        email = email or f"{role}{next(_n)}@example.com"
        with SessionLocal.begin() as s:
            user = User(email=email, name=f"{role} person", password_hash=_HASH, phone=phone)
            s.add(user)
            s.flush()
            s.add(Membership(user_id=user.id, org_id=org_id, role=role))
        client = anonymous()
        r = client.post("/auth/login", json={"email": email, "password": PASSWORD})
        assert r.status_code == 200, r.text
        client.email = email
        client.user_id = client.get("/auth/me").json()["id"]
        return client

    def staff(self, role: str) -> TestClient:
        if role not in self._staff:
            self._staff[role] = self.login(self.internal_id, role)
        return self._staff[role]


@pytest.fixture
def world(clean):
    return World()


def ok(response, status: int | None = None):
    assert response.status_code == status if status else response.status_code < 300, (
        response.status_code, response.text)
    return response.json() if response.content else None
