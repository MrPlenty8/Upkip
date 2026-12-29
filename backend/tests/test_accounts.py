import json
from pathlib import Path

import pytest
from conftest import PASSWORD, anonymous, ok
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app import jobs
from app.config import Settings, get_settings
from app.models.core import AuditLog, OutboundMessage
from app.permissions import STAFF_ROLES


def outbox(address: str) -> list[dict]:
    folder = Path(get_settings().storage_dir).parent / "fake-outbox"
    rows = [json.loads(p.read_text()) for p in folder.glob("*.json")] if folder.exists() else []
    return sorted((r for r in rows if r["to"] == address), key=lambda r: r["sent_at"])


def token_from(message: dict) -> str:
    return next(w for w in message["body"].split() if w.startswith("http")).rsplit("/", 1)[1]


def test_login_rejects_bad_password_and_unknown_user_identically(world):
    c = world.staff("sales")
    a = world.anon.post("/auth/login", json={"email": c.email, "password": "wrong"})
    b = world.anon.post("/auth/login", json={"email": "nobody@example.com", "password": "wrong"})
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()


def test_login_is_rate_limited(world):
    codes = [world.anon.post("/auth/login", json={"email": "x@example.com", "password": "no"}).status_code for _ in range(11)]
    assert codes[9] == 401 and codes[10] == 429


def test_logout_revokes_the_session_server_side(world):
    c = world.login(world.org("A"), "customer_user")
    token = c.cookies["upkeep_session"]
    ok(c.post("/auth/logout"), 204)
    replay = anonymous()
    replay.cookies.set("upkeep_session", token)
    assert replay.get("/auth/me").status_code == 401


def test_unsafe_request_without_client_header_is_blocked(world):
    c = world.staff("sales")
    del c.headers["X-Upkeep-Client"]
    assert c.post("/ops/customers", json={"name": "X"}).status_code == 403


def test_customer_invitation_sets_password_once_and_signs_in(world):
    org = world.org("Acme")
    ok(world.staff("sales").post(f"/ops/customers/{org}/invite", json={"email": "New@Acme.example", "name": "New", "role": "customer_admin"}), 201)
    jobs.drain()
    token = token_from(outbox("new@acme.example")[-1])
    weak = world.anon.post("/auth/password/set", json={"token": token, "password": "short"})
    assert weak.status_code == 422 and "password" in weak.json()["error"]["fields"]
    ok(world.anon.post("/auth/password/set", json={"token": token, "password": PASSWORD}))
    assert world.anon.post("/auth/password/set", json={"token": token, "password": PASSWORD}).status_code == 410
    ok(world.anon.post("/auth/login", json={"email": "new@acme.example", "password": PASSWORD}))
    assert world.anon.get("/auth/me").json()["organization"]["id"] == org


def test_tampered_link_is_rejected(world, db):
    world.staff("sales").post(f"/ops/customers/{world.org('A')}/invite", json={"email": "t@a.example", "name": "T", "role": "customer_user"})
    link = db.scalar(select(OutboundMessage)).link_id
    assert world.anon.post("/auth/password/set", json={"token": f"{link.hex}.{'0' * 64}", "password": PASSWORD}).status_code == 410


def test_password_reset_does_not_reveal_accounts_and_revokes_sessions(world):
    c = world.login(world.org("A"), "customer_user")
    known = world.anon.post("/auth/password/request", json={"email": c.email})
    unknown = world.anon.post("/auth/password/request", json={"email": "nobody@example.com"})
    assert (known.status_code, known.json()) == (unknown.status_code, unknown.json())
    jobs.drain()
    token = token_from(outbox(c.email)[-1])
    ok(world.anon.post("/auth/password/set", json={"token": token, "password": "another good passphrase"}))
    assert c.get("/auth/me").status_code == 401


def test_customer_cannot_reach_staff_endpoints_and_staff_cannot_use_portal(world):
    customer = world.login(world.org("A"), "customer_admin")
    for path in ("/ops/customers", "/ops/staff", "/ops/audit"):
        assert customer.get(path).status_code == 403, path
        assert anonymous().get(path).status_code == 401, path
    assert world.staff("sysadmin").get("/portal/team").status_code == 403


@pytest.mark.parametrize("role", sorted(STAFF_ROLES))
def test_only_sysadmin_manages_staff(world, role):
    r = world.staff(role).post("/ops/staff", json={"email": f"n-{role}@example.com", "name": "N", "role": "support"})
    assert r.status_code == (201 if role == "sysadmin" else 403)


def test_team_management_is_limited_to_own_organization(world):
    a, b = world.org("A"), world.org("B")
    admin_a, user_b = world.login(a, "customer_admin"), world.login(b, "customer_user")
    b_member = next(m for m in world.staff("sales").get(f"/ops/customers/{b}").json()["members"])
    assert admin_a.patch(f"/portal/team/{b_member['id']}", json={"is_active": False}).status_code == 404
    assert [m["email"] for m in admin_a.get("/portal/team").json()] == [admin_a.email]
    assert user_b.get("/portal/team").status_code == 403
    assert admin_a.post("/portal/team", json={"email": "x@a.example", "name": "X", "role": "sysadmin"}).status_code == 422


def test_customer_org_cannot_be_given_a_staff_role(world):
    r = world.staff("sales").post(f"/ops/customers/{world.org('A')}/invite", json={"email": "x@a.example", "name": "X", "role": "finance"})
    assert r.status_code == 422


def test_deactivated_member_loses_access_immediately(world):
    org = world.org("A")
    admin, user = world.login(org, "customer_admin"), world.login(org, "customer_user")
    member = next(m for m in admin.get("/portal/team").json() if m["email"] == user.email)
    ok(admin.patch(f"/portal/team/{member['id']}", json={"is_active": False}))
    assert user.get("/auth/me").status_code == 401


def test_changes_are_audited_and_log_is_append_only(world, db):
    ok(world.staff("sales").post("/ops/customers", json={"name": "Audited"}), 201)
    entry = db.scalar(select(AuditLog).where(AuditLog.action == "customer.created"))
    assert entry.data["name"] == "Audited" and entry.actor_user_id and entry.request_id
    for statement in ("UPDATE audit_log SET actor='x'", "DELETE FROM audit_log"):
        with pytest.raises(DBAPIError, match="append only"):
            db.execute(text(statement))
        db.rollback()


def test_production_refuses_unsafe_settings():
    with pytest.raises(ValueError, match="SECRET_KEY.*PAYMENT_PROVIDER=fake"):
        Settings(app_env="production")
    with pytest.raises(ValueError, match="PAYMENT_PROVIDER"):
        Settings(payment_provider="yuco")
