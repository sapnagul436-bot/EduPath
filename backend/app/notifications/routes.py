"""/api/v1/notifications - the signed-in user's own notification centre (any role; strictly their own rows)."""
from flask import Blueprint, current_app, request
from flask_login import current_user
from pydantic import ValidationError

from ..extensions import db, limiter
from ..schemas.notifications import NotificationQuery, PreferencesIn, ReadAllIn
from ..services import notifications as svc
from ..utils.api import audit, fail, login_required_api, ok, parse

bp = Blueprint("notifications_api", __name__, url_prefix="/api/v1/notifications")


def _write_limit():
    return limiter.limit(lambda: current_app.config["RATELIMIT_TRACKING"])


@bp.errorhandler(svc.NotificationError)
def _handle(e):
    return fail(e.message, e.status, e.code)


@bp.get("")
@login_required_api
def list_notifications():
    q, err = parse(NotificationQuery, request.args.to_dict())
    if err:
        return err
    items, meta = svc.list_for(current_user, **q.model_dump())
    return ok(items, **meta)


@bp.get("/unread-count")
@login_required_api
def unread_count():
    return ok({"unread": svc.unread_count(current_user)})


@bp.post("/read-all")
@login_required_api
@_write_limit()
def read_all():
    body, err = parse(ReadAllIn, request.get_json(silent=True) or {})
    if err:
        return err
    n = svc.mark_all_read(current_user, body.category)
    return ok({"updated": n, "unread": svc.unread_count(current_user)})


@bp.get("/preferences")
@login_required_api
def get_preferences():
    return ok(svc.get_preferences(current_user))


@bp.patch("/preferences")
@login_required_api
@_write_limit()
def patch_preferences():
    body, err = parse(PreferencesIn)
    if err:
        return err
    try:
        changes = body.changes()
    except ValueError as exc:
        return fail(str(exc), 422, "validation_error")
    prefs = svc.update_preferences(current_user, changes)
    audit("notification.preferences", "user", current_user.id, {"changed": sorted(changes)})
    db.session.commit()
    return ok(prefs)


@bp.post("/<int:nid>/read")
@login_required_api
@_write_limit()
def read_one(nid):
    return ok(svc.mark_read(current_user, nid, request.args.get("lang") if request.args.get("lang") in ("en", "ur") else None))
