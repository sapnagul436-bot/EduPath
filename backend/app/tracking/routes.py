"""/api/v1/saved and /api/v1/applications - a student's bookmarks and personal application tracker.

Ownership is implicit (always ``current_user``). "Applications" are the student's own records, not submissions to
organizations; see ``services.tracking`` and the ``tracking`` block on every response.
"""
from flask import Blueprint, current_app, request
from flask_login import current_user

from ..extensions import db, limiter
from ..schemas.tracking import ApplicationCreate, ApplicationQuery, ApplicationUpdate, SavedQuery, SaveIn
from ..services import tracking as svc
from ..utils.api import audit, fail, ok, parse, roles_required, students_only_guard

saved_bp = Blueprint("saved_api", __name__, url_prefix="/api/v1/saved")
applications_bp = Blueprint("applications_api", __name__, url_prefix="/api/v1/applications")


def _write_limit():
    return limiter.limit(lambda: current_app.config["RATELIMIT_TRACKING"])


for _bp in (saved_bp, applications_bp):
    _bp.before_request(students_only_guard)

    @_bp.errorhandler(svc.TrackingError)
    def _handle(e):
        return fail(e.message, e.status, e.code, e.details)


# ------------------------------------------------------------------------------------------------ saved
@saved_bp.get("")
@roles_required("student")
def list_saved():
    q, err = parse(SavedQuery, request.args.to_dict())
    if err:
        return err
    args = q.model_dump()
    args["availability_filter"] = args.pop("availability")
    items, meta = svc.list_saved(current_user, **args)
    return ok(items, **meta)


@saved_bp.post("")
@roles_required("student")
@_write_limit()
def save_opportunity():
    body, err = parse(SaveIn)
    if err:
        return err
    row, created = svc.save(current_user, body.opportunity_id)
    return ok({"opportunity_id": row.opportunity_id, "saved_at": row.created_at.isoformat(),
               "already_saved": not created}, 201 if created else 200)


@saved_bp.delete("/<int:opportunity_id>")
@roles_required("student")
@_write_limit()
def unsave_opportunity(opportunity_id):
    svc.unsave(current_user, opportunity_id)
    return ok({"opportunity_id": opportunity_id, "saved": False})


# ------------------------------------------------------------------------------------------ applications
@applications_bp.get("/statuses")
@roles_required("student")
def statuses():
    return ok(svc.status_catalogue(), tracking=svc.TRACKING_DISCLAIMER)


@applications_bp.get("")
@roles_required("student")
def list_applications():
    q, err = parse(ApplicationQuery, request.args.to_dict())
    if err:
        return err
    items, meta = svc.list_trackers(current_user, **q.model_dump())
    return ok(items, **meta)


@applications_bp.post("")
@roles_required("student")
@_write_limit()
def create_application():
    body, err = parse(ApplicationCreate)
    if err:
        return err
    t = svc.create_tracker(current_user, **body.model_dump())
    audit("application.track", "application_tracker", t.id,
          {"opportunity_id": t.opportunity_id, "status": t.status})
    db.session.commit()
    return ok(svc.get_tracker(current_user, t.id), 201)


@applications_bp.get("/<int:app_id>")
@roles_required("student")
def get_application(app_id):
    return ok(svc.get_tracker(current_user, app_id))


@applications_bp.patch("/<int:app_id>")
@roles_required("student")
@_write_limit()
def update_application(app_id):
    body, err = parse(ApplicationUpdate)
    if err:
        return err
    fields = {k: getattr(body, k) for k in body.model_fields_set}
    t, changed = svc.update_tracker(current_user, app_id, fields)
    if changed:
        audit("application.status", "application_tracker", t.id, {"to": t.status})
        db.session.commit()
    return ok(svc.get_tracker(current_user, t.id))


@applications_bp.delete("/<int:app_id>")
@roles_required("student")
@_write_limit()
def delete_application(app_id):
    t = svc.delete_tracker(current_user, app_id)
    audit("application.delete", "application_tracker", app_id, {"opportunity_id": t.opportunity_id})
    db.session.commit()
    return ok({"id": app_id, "deleted": True})
