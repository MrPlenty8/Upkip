"""Every route must be reachable only by the audience its prefix promises."""

import re
import uuid

from conftest import anonymous

from app.routers import (
    admin,
    auth,
    business,
    connect,
    finance,
    operations,
    orders,
    public,
    quotes,
    rfqs,
    support,
)

ROUTES = [r for m in (admin, auth, business, connect, finance, operations, orders, public, quotes, rfqs, support) for r in m.router.routes]


def calls(prefix):
    for route in ROUTES:
        if route.path.startswith(prefix):
            path = re.sub(r"\{[^}]+\}", str(uuid.uuid4()), route.path)
            for method in route.methods - {"HEAD"}:
                yield method, path


def test_no_route_escapes_the_known_prefixes():
    assert {r.path.split("/")[1] for r in ROUTES} == {"ops", "portal", "auth", "public", "webhooks"}


def test_private_routes_need_a_session():
    found = [c for p in ("/ops/", "/portal/") for c in calls(p)]
    assert len(found) > 80
    for method, path in found:
        assert anonymous().request(method, path).status_code == 401, (method, path)


def guards(dependant) -> set[str]:
    found = {getattr(d.call, "__qualname__", "") for d in dependant.dependencies}
    for d in dependant.dependencies:
        found |= guards(d)
    return found


def test_every_private_route_declares_the_right_guard():
    """`staff(...)` refuses customers and `customer(...)` refuses staff; both name a permission."""
    for route in ROUTES:
        expected = {"ops": "staff.<locals>.check", "portal": "customer.<locals>.check"}.get(route.path.split("/")[1])
        if expected:
            assert expected in guards(route.dependant), route.path


def test_guards_refuse_the_wrong_audience(world):
    customer, admin_user = world.login(world.org("A"), "client"), world.staff("admin")
    for client, prefix in ((customer, "/ops/"), (admin_user, "/portal/")):
        for method, path in calls(prefix):
            if method == "GET":
                assert client.get(path).status_code == 403, path
