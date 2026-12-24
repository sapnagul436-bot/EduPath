"""/api/v1/recommendations - personalised discovery for the signed-in student.

Ownership is implicit (always ``current_user``); there is no student id in any URL, so there is nothing to tamper with.
"""
from flask import Blueprint, current_app, request
from flask_login import current_user

from ..extensions import db, limiter
from ..models import Opportunity, RecommendationFeedback
from ..schemas.recommendations import FeedbackIn, RecommendationQuery
from ..services import opportunities as opp_svc
from ..services import recommendations as svc
from ..utils.api import audit, fail, ok, parse, roles_required

bp = Blueprint("recommendations_api", __name__, url_prefix="/api/v1/recommendations")


def _limit():
    return limiter.limit(lambda: current_app.config["RATELIMIT_RECOMMEND"])


@bp.before_request
def _students_only():
    """Recommendations and feedback are per-student data. Unlike most endpoints, super administrators are *not*
    waved through: they have no profile, and their feedback would pollute the student analytics."""
    if current_user.is_authenticated and current_user.role_name != "student":
        return fail("You do not have permission to perform this action.", 403, "forbidden")


@bp.errorhandler(svc.RecommendationError)
def _handle(e):
    return fail(e.message, e.status, e.code)


def _visible_or_404(oid):
    opp = db.session.get(Opportunity, oid)
    if opp is None or not opp_svc.is_public(opp):
        return None
    return opp


@bp.get("")
@roles_required("student")
@_limit()
def list_recommendations():
    q, err = parse(RecommendationQuery, request.args.to_dict())
    if err:
        return err
    items, meta = svc.generate(current_user, **q.model_dump())
    return ok(items, **meta)


@bp.get("/feedback")
@roles_required("student")
def my_feedback():
    rows = (RecommendationFeedback.query.filter_by(user_id=current_user.id)
            .order_by(RecommendationFeedback.created_at.desc()).limit(200).all())
    return ok([{"opportunity_id": r.opportunity_id, "useful": r.useful, "comment": r.comment,
                "created_at": r.created_at.isoformat()} for r in rows])


@bp.get("/<int:oid>")
@roles_required("student")
@_limit()
def explain_one(oid):
    opp = _visible_or_404(oid)
    if opp is None:
        return fail("Opportunity not found.", 404, "not_found")
    return ok(svc.explain(current_user, opp))


@bp.post("/<int:oid>/feedback")
@roles_required("student")
@_limit()
def give_feedback(oid):
    body, err = parse(FeedbackIn)
    if err:
        return err
    opp = _visible_or_404(oid)
    if opp is None:
        return fail("Opportunity not found.", 404, "not_found")
    fb = svc.save_feedback(current_user, opp, body.useful, body.comment)
    audit("recommendation.feedback", "opportunity", opp.id, {"useful": fb.useful})
    db.session.commit()
    return ok({"opportunity_id": opp.id, "useful": fb.useful, "comment": fb.comment}, 200)
