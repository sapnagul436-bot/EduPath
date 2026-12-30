"""/api/v1/analytics (staff dashboards) and /api/v1/me/opportunity-state (a student's own saved/tracked state)."""
from flask import Blueprint
from flask_login import current_user

from ..models import ApplicationTracker, SavedOpportunity
from ..services import analytics as svc
from ..services.opportunities import can_view
from ..utils.api import fail, login_required_api, ok, roles_required, students_only_guard

bp = Blueprint("analytics_api", __name__, url_prefix="/api/v1")


@bp.get("/analytics/overview")
@login_required_api
@roles_required("super_admin", "university_admin", "reviewer", "organization")
def overview():
    return ok(svc.overview(current_user))


@bp.get("/me/opportunity-state/<int:oid>")
@login_required_api
def opportunity_state(oid):
    """Whether *this student* saved / tracks an opportunity (lets the detail page show the right buttons)."""
    guard = students_only_guard()
    if guard is not None:
        return guard
    from ..models import Opportunity
    opp = Opportunity.query.filter_by(id=oid, deleted_at=None).first()
    if opp is None or not can_view(current_user, opp):
        return fail("Opportunity not found.", 404, "not_found")
    saved = SavedOpportunity.query.filter_by(user_id=current_user.id, opportunity_id=oid).first()
    t = ApplicationTracker.query.filter_by(user_id=current_user.id, opportunity_id=oid).first()
    return ok({"saved": saved is not None, "tracker_id": t.id if t else None, "tracker_status": t.status if t else None})
