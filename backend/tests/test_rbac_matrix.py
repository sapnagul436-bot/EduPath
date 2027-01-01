"""Every API operation against every role, generated from the OpenAPI metadata (which is read from the real decorators).

* Anything that is not on the explicit PUBLIC list must refuse anonymous callers (401, or 404 where enumeration is avoided).
* Any operation restricted to roles / a permission must refuse every other role with 403.
Adding an endpoint without protecting it, or widening a protection, fails here."""
import re

import pytest

from app.openapi import build_spec
from app.services.rbac import ROLE_PERMISSIONS

from .opp_helpers import world  # noqa: F401

PUBLIC = {  # (method, path): why it is public
    ("GET", "/api/v1/auth/csrf"), ("GET", "/api/v1/auth/session"), ("POST", "/api/v1/auth/login"), ("POST", "/api/v1/auth/password-reset/confirm"),
    ("POST", "/api/v1/auth/password-reset/request"), ("POST", "/api/v1/auth/register"), ("POST", "/api/v1/auth/register-organization"),
    ("GET", "/api/v1/campuses"), ("GET", "/api/v1/departments"), ("GET", "/api/v1/faculties"), ("GET", "/api/v1/programmes"),
    ("GET", "/api/v1/universities"), ("GET", "/api/v1/universities/{uid}"), ("GET", "/api/v1/health"), ("GET", "/api/v1/openapi.json"),
    ("GET", "/api/v1/opportunities"), ("GET", "/api/v1/opportunities/{oid}"), ("GET", "/api/v1/opportunities/{oid}/related"),
    ("GET", "/api/v1/opportunity-categories"),
}
ROLES = {"student": "student", "organization": "org", "reviewer": "rev_a", "university_admin": "admin_a", "super_admin": "sa"}


def _ops(app):
    for path, item in build_spec(app)["paths"].items():
        for method, op in item.items():
            yield method.upper(), path, op


def _url(path):
    return re.sub(r"{(\w+)}", lambda m: {"action": "publish", "key": "opportunities", "nid": "1", "uid": "1"}.get(m.group(1), "1"), path)


def _call(client, method, path):
    return client.open(_url(path), method=method, json={} if method in ("POST", "PUT", "PATCH") else None)


def test_public_operations_are_exactly_the_intended_ones(app):
    found = {(m, p) for m, p, op in _ops(app) if not any("cookieAuth" in s for s in op["security"])}
    assert found == PUBLIC, {"newly_public": sorted(found - PUBLIC), "no_longer_public": sorted(PUBLIC - found)}


def test_every_non_public_operation_refuses_anonymous_callers(world):
    bad = []
    for m, p, op in _ops(world.anon.application):
        if (m, p) in PUBLIC or p.endswith("/logout"):
            continue
        code = _call(world.anon, m, p).status_code
        if code not in (401, 404):
            bad.append((m, p, code))
    assert not bad, bad


def test_role_restricted_operations_refuse_every_other_role(world):
    clients = {role: getattr(world, attr) for role, attr in ROLES.items()}
    checked, bad = 0, []
    for m, p, op in _ops(world.anon.application):
        allowed = None
        if op.get("x-roles"):
            allowed = set(op["x-roles"])
        elif op.get("x-permission"):
            allowed = {r for r, perms in ROLE_PERMISSIONS.items() if op["x-permission"] in perms} | {"super_admin"}
        if allowed is None:
            continue
        for role, c in clients.items():
            if role in allowed:
                continue
            checked += 1
            code = _call(c, m, p).status_code
            if code != 403:
                bad.append((role, m, p, code))
    assert checked > 150, checked      # the matrix really ran
    assert not bad, bad


def test_the_matrix_covers_the_sensitive_operations(app):
    sensitive = {("POST", "/api/v1/admin/categories"), ("PATCH", "/api/v1/organizations/{oid}"), ("GET", "/api/v1/analytics/overview"),
                 ("POST", "/api/v1/saved"), ("POST", "/api/v1/assistant/chat"), ("PATCH", "/api/v1/organizations/me"),
                 ("POST", "/api/v1/opportunities")}
    restricted = {(m, p) for m, p, op in _ops(app) if op.get("x-roles") or op.get("x-permission")}
    assert sensitive <= restricted, sorted(sensitive - restricted)


def test_access_policy_matches_the_reviewed_golden_file(app):
    """Who may call what is a product decision. The reviewed policy lives in tests/rbac_policy.json: changing an
    endpoint's roles/permission makes this fail until the file is updated on purpose (and the diff is reviewed)."""
    import json
    import pathlib
    from app.services.rbac import ROLE_PERMISSIONS
    expected = json.loads((pathlib.Path(__file__).parent / "rbac_policy.json").read_text())
    actual = {}
    for m, p, op in _ops(app):
        if not any("cookieAuth" in s for s in op["security"]):
            who = "public"
        elif op.get("x-roles"):
            who = sorted(op["x-roles"])
        elif op.get("x-permission"):
            who = sorted({r for r, ps in ROLE_PERMISSIONS.items() if op["x-permission"] in ps} | {"super_admin"})
        else:
            who = "any_signed_in"
        actual[f"{m} {p}"] = who
    changed = {k: (expected.get(k), actual.get(k)) for k in set(expected) | set(actual) if expected.get(k) != actual.get(k)}
    assert not changed, changed
