"""Consistent JSON envelope, auth decorators, audit helper and pydantic parsing."""
from functools import wraps

from flask import jsonify, request
from flask_login import current_user
from pydantic import BaseModel, ValidationError

from ..extensions import db
from ..models import AuditLog


def ok(data=None, status=200, **meta):
    body = {"success": True, "data": data}
    if meta:
        body["meta"] = meta
    return jsonify(body), status


def fail(message, status=400, code=None, details=None):
    body = {"success": False, "error": {"code": code or f"http_{status}", "message": message}}
    if details is not None:
        body["error"]["details"] = details
    return jsonify(body), status


def parse(model: type[BaseModel], payload=None):
    """Validate JSON body with pydantic. Returns (obj, error_response)."""
    data = request.get_json(silent=True) if payload is None else payload
    if data is None:
        return None, fail("Request body must be valid JSON.", 400, "invalid_json")
    try:
        return model.model_validate(data), None
    except ValidationError as exc:
        details = [{"field": ".".join(str(p) for p in e["loc"]), "message": e["msg"]} for e in exc.errors()]
        return None, fail("Validation failed.", 422, "validation_error", details)


def login_required_api(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if not current_user.is_authenticated:
            return fail("Authentication required.", 401, "unauthenticated")
        return fn(*a, **kw)
    wrapper.edupath_auth = {**getattr(fn, "edupath_auth", {}), "login": True}  # read by the OpenAPI generator
    return wrapper


def declares_auth(**meta):
    """Documentation-only marker for a view that enforces authentication/authorization *inside* its body
    (e.g. a per-object check). It changes no behaviour; the OpenAPI generator and the RBAC matrix test read it."""
    def deco(fn):
        fn.edupath_auth = {**getattr(fn, "edupath_auth", {}), **meta}
        return fn
    return deco


def roles_required(*roles):
    """Allow only the named roles (super_admin always passes)."""
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            if not current_user.is_authenticated:
                return fail("Authentication required.", 401, "unauthenticated")
            if current_user.role_name != "super_admin" and current_user.role_name not in roles:
                return fail("You do not have permission to perform this action.", 403, "forbidden")
            return fn(*a, **kw)
        wrapper.edupath_auth = {**getattr(fn, "edupath_auth", {}), "login": True, "roles": list(roles)}
        return wrapper
    return deco


def students_only_guard():
    """Use as ``bp.before_request``: per-student data is for students only. Unlike ``roles_required`` this does not
    wave super administrators through (they have no profile, and their rows would pollute student analytics).
    Unauthenticated requests fall through to the route's own 401."""
    if current_user.is_authenticated and current_user.role_name != "student":
        return fail("You do not have permission to perform this action.", 403, "forbidden")


def permission_required(code):
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            if not current_user.is_authenticated:
                return fail("Authentication required.", 401, "unauthenticated")
            if not current_user.has_permission(code):
                return fail("You do not have permission to perform this action.", 403, "forbidden")
            return fn(*a, **kw)
        wrapper.edupath_auth = {**getattr(fn, "edupath_auth", {}), "login": True, "permission": code}
        return wrapper
    return deco


def can_access_university(university_id) -> bool:
    """Super admin: all. Anyone else scoped to a university: only their own."""
    if current_user.role_name == "super_admin":
        return True
    return current_user.university_id is not None and current_user.university_id == university_id


def audit(action, entity_type=None, entity_id=None, detail=None, actor_id=None):
    actor = actor_id if actor_id is not None else (current_user.id if current_user.is_authenticated else None)
    ip = request.remote_addr if request else None
    db.session.add(AuditLog(actor_id=actor, action=action, entity_type=entity_type,
                            entity_id=entity_id, detail=detail, ip_address=ip))
