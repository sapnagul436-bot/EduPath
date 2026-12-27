"""OpenAPI 3.0 description of the ``/api/v1`` API, generated from the application's real URL map.

Paths, methods, path parameters, tags and the *authentication/role/permission* of each operation come from the
registered routes (the auth decorators in ``utils/api.py`` tag the view functions), so the document cannot drift from
the routes: ``tests/test_openapi.py`` fails if a route is missing or the committed ``docs/openapi.json`` is stale.

What it does NOT contain: per-field request/response schemas and query-parameter lists. Those are enforced by the
Pydantic models in ``app/schemas`` and described in ``docs/API.md``. Responses are documented as the shared
``{success, data, meta}`` envelope.
"""
from __future__ import annotations

import json
import re

from flask import current_app, jsonify

from .utils.api import students_only_guard

VERSION = "1.0.0"
_PARAM = re.compile(r"<(?:(?P<conv>[a-z]+):)?(?P<name>[A-Za-z_][A-Za-z0-9_]*)>")
_TYPES = {"int": "integer", "float": "number", "path": "string", "string": "string", None: "string"}
MUTATING = {"POST", "PUT", "PATCH", "DELETE"}

_ENVELOPE = {"type": "object", "properties": {
    "success": {"type": "boolean", "example": True}, "data": {"description": "The resource or list of resources."},
    "meta": {"type": "object", "description": "Pagination and other list metadata (lists only)."}}}
_ERROR = {"type": "object", "properties": {
    "success": {"type": "boolean", "example": False},
    "error": {"type": "object", "properties": {"code": {"type": "string", "example": "forbidden"},
                                                 "message": {"type": "string"},
                                                 "details": {"type": "array", "items": {"type": "object"}}}}}}


def _humanize(endpoint: str) -> str:
    return endpoint.split(".")[-1].replace("_", " ").strip().capitalize()


def _guarded_students_only(app, blueprint: str | None) -> bool:
    return bool(blueprint) and students_only_guard in app.before_request_funcs.get(blueprint, [])


def build_spec(app) -> dict:
    paths: dict[str, dict] = {}
    tags: set[str] = set()
    for rule in sorted(app.url_map.iter_rules(), key=lambda r: (r.rule, sorted(r.methods or []))):
        if not rule.rule.startswith("/api/v1"):
            continue
        view = app.view_functions[rule.endpoint]
        blueprint = rule.endpoint.split(".")[0] if "." in rule.endpoint else None
        tag = (blueprint or "api").replace("_api", "").replace("_bp", "")
        tags.add(tag)
        path = _PARAM.sub(lambda m: "{" + m.group("name") + "}", rule.rule)
        params = [{"name": m.group("name"), "in": "path", "required": True,
                   "schema": {"type": _TYPES.get(m.group("conv"), "string")}} for m in _PARAM.finditer(rule.rule)]
        doc = (view.__doc__ or "").strip().splitlines()
        auth = getattr(view, "edupath_auth", {})
        students_only = _guarded_students_only(app, blueprint)
        workflow = rule.rule == "/api/v1/opportunities/<int:oid>/<action>"
        if workflow:
            from .services.opportunities import TRANSITIONS
            params = [dict(p, schema={"type": "string", "enum": list(TRANSITIONS)}) if p["name"] == "action" else p for p in params]
        for method in sorted((rule.methods or set()) - {"HEAD", "OPTIONS"}):
            op = {"operationId": f"{rule.endpoint.replace('.', '_')}_{method.lower()}",
                  "summary": (doc[0].strip().rstrip(".") if doc else _humanize(rule.endpoint)), "tags": [tag]}
            if len(doc) > 1:
                op["description"] = " ".join(x.strip() for x in doc[1:] if x.strip())
            if params:
                op["parameters"] = params
            needs_login = bool(auth.get("login")) or students_only
            if needs_login:
                sec = [{"cookieAuth": [], "csrfToken": []}] if method in MUTATING else [{"cookieAuth": []}]
            else:
                sec = [{"csrfToken": []}] if method in MUTATING else []
            op["security"] = sec
            if students_only:
                op["x-roles"] = ["student"]
            elif auth.get("roles"):
                op["x-roles"] = sorted(set(auth["roles"]) | {"super_admin"})
            if workflow:
                op["x-action-permissions"] = {a: {"permissions": list(t["perms"]), "from": sorted(str(x) for x in t["frm"]), "to": str(t["to"]),
                                                  "owner_may": bool(t.get("owner_ok"))} for a, t in TRANSITIONS.items()}
                op["description"] = ("Move an opportunity through the review workflow. The caller needs one of the action's permissions "
                                     "(or be the owner where owner_may is true), must be in scope of the opportunity (own organization or "
                                     "university), and the opportunity must be in a 'from' status. Publishing requires verification.")
            if auth.get("permission"):
                op["x-permission"] = auth["permission"]
            responses = {"200": {"description": "Success (201 when a resource is created).",
                                 "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Envelope"}}}}}
            err = {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}}
            if needs_login:
                responses["401"] = {"description": "Not signed in.", **err}
                responses["403"] = {"description": "Signed in but not permitted (role, permission, ownership or university scope).", **err}
            if method in MUTATING:
                responses["400"] = {"description": "Validation failed, or the CSRF token is missing or invalid.", **err}
            responses["404"] = {"description": "Not found, or not visible to the caller.", **err}
            op["responses"] = dict(sorted(responses.items()))
            paths.setdefault(path, {})[method.lower()] = op
    return {
        "openapi": "3.0.3",
        "info": {"title": "EduPath API", "version": VERSION,
                 "description": "Verified university opportunities, recommendations, tracking, notifications and guidance. "
                                "All responses use the {success, data, meta} envelope; errors use {success:false, error}. "
                                "Browser clients authenticate with the session cookie and send X-CSRFToken (GET /api/v1/auth/csrf) "
                                "on every state-changing request. Per-field request and query schemas are enforced server-side "
                                "(see docs/API.md); this document lists every route with its authentication, role and permission. "
                                "Applications tracked in EduPath are self-reported: EduPath never submits an application to an organization."},
        "servers": [{"url": "/"}],
        "tags": [{"name": t} for t in sorted(tags)],
        "paths": dict(sorted(paths.items())),
        "components": {
            "securitySchemes": {"cookieAuth": {"type": "apiKey", "in": "cookie", "name": "session"},
                                "csrfToken": {"type": "apiKey", "in": "header", "name": "X-CSRFToken"}},
            "schemas": {"Envelope": _ENVELOPE, "Error": _ERROR}},
    }


def dumps(app) -> str:
    return json.dumps(build_spec(app), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def register_openapi(app):
    @app.get("/api/v1/openapi.json")
    def openapi_json():
        """The OpenAPI description of this API."""
        return jsonify(build_spec(current_app))
