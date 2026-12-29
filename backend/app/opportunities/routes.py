"""/api/v1/opportunities — discovery (public), management (role-scoped) and the review workflow."""
from flask import Blueprint, request
from flask_login import current_user

from ..extensions import db
from ..models import Opportunity, OpportunityCategory
from ..schemas.opportunity import OpportunityCreateIn, OpportunityPatchIn, SearchParams, TransitionIn
from ..services import opportunities as svc
from ..utils.api import audit, fail, ok, parse, permission_required, roles_required, declares_auth

bp = Blueprint("opportunities_api", __name__, url_prefix="/api/v1")


@bp.errorhandler(svc.WorkflowError)
def _workflow_error(e):
    db.session.rollback()
    return fail(e.message, e.status, e.code, e.details)


def _search(mode):
    params, err = parse(SearchParams, request.args.to_dict())
    if err:
        return err
    items, meta = svc.search(current_user if current_user.is_authenticated else None, params, mode)
    return ok(items, **meta)


def _load(oid, lock=False):
    """Opportunity visible to the caller, else None (404 — existence is not leaked).

    ``lock=True`` takes a row lock (``SELECT ... FOR UPDATE``; a no-op on SQLite) held until the request commits, so two
    simultaneous edits or workflow actions on the same opportunity run one after the other and the second one sees
    the first one's result instead of overwriting it (a double review action, a publish racing a reject).
    """
    opp = db.session.get(Opportunity, oid, with_for_update=True) if lock else db.session.get(Opportunity, oid)
    return opp if opp and svc.can_view(current_user, opp) else None


def _not_found():
    return fail("Opportunity not found.", 404, "not_found")


def _detail(opp):
    data = opp.to_dict(detail=True)
    data["allowed_actions"] = svc.allowed_actions(current_user, opp)
    data["can_edit"] = current_user.is_authenticated and svc.can_edit(current_user, opp)
    if current_user.is_authenticated and (svc.can_manage(current_user, opp) or svc.is_owner(current_user, opp)):
        data["owner_university_id"] = opp.owner_university_id
        data["organization_id"] = opp.organization_id
    elig = svc.my_eligibility(current_user, opp)
    if elig is not None:
        data["my_eligibility"] = elig
    return data


@bp.get("/opportunity-categories")
def categories():
    rows = OpportunityCategory.query.filter_by(is_active=True).order_by(OpportunityCategory.name).all()
    return ok([c.to_dict() for c in rows])


@bp.get("/opportunities")
def list_public():
    return _search("public")


@bp.get("/opportunities/manage")
@roles_required("university_admin", "reviewer", "organization")
def list_managed():
    return _search("manage")


@bp.get("/opportunities/<int:oid>")
def get_one(oid):
    opp = _load(oid)
    return ok(_detail(opp)) if opp else _not_found()


@bp.get("/opportunities/<int:oid>/related")
def get_related(oid):
    opp = _load(oid)
    if not opp:
        return _not_found()
    return ok(svc.related(opp, limit=request.args.get("limit", 5, type=int) or 5))


@bp.get("/opportunities/<int:oid>/history")
@declares_auth(login=True)  # anonymous and out-of-scope callers get 404 (no enumeration)
def get_history(oid):
    opp = _load(oid)
    if not opp or not current_user.is_authenticated or not (svc.can_manage(current_user, opp) or svc.is_owner(current_user, opp)):
        return _not_found()
    return ok([h.to_dict() for h in opp.reviews.all()])


@bp.post("/opportunities")
@permission_required("opportunity.create")
def create():
    data, err = parse(OpportunityCreateIn)
    if err:
        return err
    opp = svc.create(current_user, data)
    audit("opportunity.create", "opportunity", opp.id, {"title": opp.title})
    db.session.commit()
    return ok(_detail(opp), 201)


@bp.patch("/opportunities/<int:oid>")
@permission_required("opportunity.create")
def edit(oid):
    opp = _load(oid, lock=True)
    if not opp:
        return _not_found()
    data, err = parse(OpportunityPatchIn)
    if err:
        return err
    opp, info = svc.update(current_user, opp, data)
    if info["changed"]:
        audit("opportunity.edit", "opportunity", opp.id, info)
    db.session.commit()
    body = _detail(opp)
    body.update(changed_fields=info["changed"], verification_reset=info["reverted"])
    return ok(body)


@bp.delete("/opportunities/<int:oid>")
@permission_required("opportunity.create")
def delete(oid):
    opp = _load(oid, lock=True)
    if not opp:
        return _not_found()
    svc.delete_draft(current_user, opp)
    audit("opportunity.delete", "opportunity", opp.id)
    db.session.commit()
    return ok({"deleted": True})


@bp.post("/opportunities/<int:oid>/<action>")
@declares_auth(login=True)  # permission, scope and status are checked per action in the service
def run_transition(oid, action):
    if action not in svc.TRANSITIONS:
        return fail("Unknown action.", 404, "not_found")
    if not current_user.is_authenticated:
        return fail("Authentication required.", 401, "unauthenticated")
    opp = _load(oid, lock=True)
    if not opp:
        return _not_found()
    body = request.get_json(silent=True) or {}
    data, err = parse(TransitionIn, body)
    if err:
        return err
    row = svc.transition(current_user, opp, action, data.note)
    audit(f"opportunity.{action}", "opportunity", opp.id,
          {"from": row.from_status, "to": row.to_status, "note": data.note})
    db.session.commit()
    return ok(_detail(opp))
