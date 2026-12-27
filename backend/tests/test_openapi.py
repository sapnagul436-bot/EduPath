"""The OpenAPI document must describe exactly the routes the app serves."""
import json
import pathlib

import pytest

from app.openapi import build_spec, dumps

COMMITTED = pathlib.Path(__file__).resolve().parents[2] / "docs" / "openapi.json"


def _operations(spec):
    return {(m.upper(), p) for p, v in spec["paths"].items() for m in v}


def test_every_api_route_is_documented(app):
    import re
    expected = set()
    for rule in app.url_map.iter_rules():
        if rule.rule.startswith("/api/v1"):
            path = re.sub(r"<(?:[a-z]+:)?([A-Za-z_]\w*)>", r"{\1}", rule.rule)
            expected |= {(m, path) for m in rule.methods - {"HEAD", "OPTIONS"}}
    assert expected and expected == _operations(build_spec(app))


def test_document_is_valid_openapi_shape(app):
    spec = build_spec(app)
    assert spec["openapi"].startswith("3.0") and spec["info"]["title"] == "EduPath API"
    ids = [op["operationId"] for v in spec["paths"].values() for op in v.values()]
    assert len(ids) == len(set(ids)), "operationIds must be unique"
    for path, item in spec["paths"].items():
        for op in item.values():
            declared = {p["name"] for p in op.get("parameters", [])}
            in_path = set(__import__("re").findall(r"{(\w+)}", path))
            assert declared == in_path, path
            assert "200" in op["responses"] and op["summary"]


def test_security_metadata_matches_the_real_decorators(app):
    spec = build_spec(app)
    p = spec["paths"]
    assert p["/api/v1/saved"]["post"]["x-roles"] == ["student"]            # students_only_guard on the blueprint
    assert p["/api/v1/saved"]["post"]["security"] == [{"cookieAuth": [], "csrfToken": []}]
    assert "student" not in p["/api/v1/analytics/overview"]["get"]["x-roles"]
    assert p["/api/v1/opportunities"]["get"]["security"] == []              # public listing
    assert p["/api/v1/auth/login"]["post"]["security"] == [{"csrfToken": []}]
    assert "401" in p["/api/v1/students/me"]["get"]["responses"]
    wf = p["/api/v1/opportunities/{oid}/{action}"]["post"]
    assert set(wf["x-action-permissions"]) >= {"submit", "verify", "approve", "publish", "archive"}
    assert wf["x-action-permissions"]["publish"]["permissions"] == ["opportunity.publish"]


def test_served_document_equals_generated(client, app):
    r = client.get("/api/v1/openapi.json")
    assert r.status_code == 200 and r.get_json() == json.loads(dumps(app))


def test_committed_document_is_current(app):
    assert COMMITTED.exists(), "run: flask --app run export-openapi --out ../docs/openapi.json"
    assert json.loads(COMMITTED.read_text(encoding="utf-8")) == json.loads(dumps(app)), \
        "docs/openapi.json is stale; regenerate it with: cd backend && flask --app run export-openapi --out ../docs/openapi.json"
