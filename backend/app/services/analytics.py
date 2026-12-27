"""Role-scoped dashboard numbers. Everything is computed from the database on request (no cached or invented figures).

* super_admin: the whole platform.
* university_admin / reviewer with a university: opportunities that university manages (``scope_clause``) and its own
  students' activity. A reviewer sees only the opportunity and review figures.
* organization: only its own opportunities.
Student-level data is only ever aggregated, never listed."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func

from ..extensions import db
from ..models import (AIConversation, ApplicationTracker, Department, Opportunity, OpportunityCategory, Organization,
                      RecommendationLog, Role, SavedOpportunity, StudentProfile, University, User)
from .opportunities import org_for, scope_clause, today

REVIEW_STATES = ("pending_review", "under_review", "verified", "approved")


def _counts(q):
    return {k: v for k, v in q.all()}


def overview(user) -> dict:
    role = user.role_name
    scope = scope_clause(user)
    base = Opportunity.query.filter(Opportunity.deleted_at.is_(None))
    if scope is not None:
        base = base.filter(scope)
    ids = base.with_entities(Opportunity.id).subquery()

    by_status = _counts(base.with_entities(Opportunity.status, func.count()).group_by(Opportunity.status))
    public = base.filter(Opportunity.status == "published", Opportunity.verification_status == "verified")
    day0 = today()
    out = {
        "role": role, "generated_on": day0.isoformat(),
        "opportunities": {
            "total": sum(by_status.values()), "by_status": by_status, "published": by_status.get("published", 0),
            "closing_in_7_days": public.filter(Opportunity.deadline.isnot(None), Opportunity.deadline >= day0,
                                               Opportunity.deadline <= day0 + timedelta(days=7)).count(),
            "overdue_published": public.filter(Opportunity.deadline < day0).count(),
            "by_category": [{"slug": s, "name": n, "count": c} for s, n, c in
                            public.join(OpportunityCategory, OpportunityCategory.id == Opportunity.category_id)
                            .with_entities(OpportunityCategory.slug, OpportunityCategory.name, func.count())
                            .group_by(OpportunityCategory.slug, OpportunityCategory.name)
                            .order_by(func.count().desc(), OpportunityCategory.name).all()],
        },
        "review_queue": {s: by_status.get(s, 0) for s in REVIEW_STATES},
    }
    if role == "organization":
        org = org_for(user)
        out["organization"] = {"verification_status": org.verification_status if org else None}
        return out

    if role in ("super_admin", "reviewer"):
        out["organizations"] = _counts(Organization.query.filter(Organization.deleted_at.is_(None))
                                       .with_entities(Organization.verification_status, func.count())
                                       .group_by(Organization.verification_status))
    if role not in ("super_admin", "university_admin"):
        return out

    uid = None if role == "super_admin" else user.university_id
    sp = StudentProfile.query
    if uid is not None:
        sp = sp.filter(StudentProfile.university_id == uid)
    students_q = sp.join(User, User.id == StudentProfile.user_id).filter(User.deleted_at.is_(None))
    student_ids = students_q.with_entities(StudentProfile.user_id).subquery()
    out["students"] = {
        "total": students_q.count(),
        "by_department": [{"department": f"{d} ({u})" if role == "super_admin" else d, "count": c} for d, u, c in
                          students_q.join(Department, Department.id == StudentProfile.department_id)
                          .join(University, University.id == StudentProfile.university_id)
                          .with_entities(Department.name, University.short_name, func.count())
                          .group_by(Department.name, University.short_name)
                          .order_by(func.count().desc()).limit(10).all()],
        "by_degree_level": _counts(students_q.with_entities(StudentProfile.degree_level, func.count())
                                   .group_by(StudentProfile.degree_level)),
    }
    since = day0 - timedelta(days=13)
    recs = (RecommendationLog.query.filter(RecommendationLog.created_at >= since, RecommendationLog.success.is_(True))
            .filter(RecommendationLog.user_id.in_(db.select(student_ids.c.user_id)))
            .with_entities(func.date(RecommendationLog.created_at), func.count())
            .group_by(func.date(RecommendationLog.created_at)).all())
    series = {str(d): c for d, c in recs}
    tracked = ApplicationTracker.query.filter(ApplicationTracker.user_id.in_(db.select(student_ids.c.user_id)))
    top_saved = (db.session.query(Opportunity.id, Opportunity.title, func.count(SavedOpportunity.id))
                 .join(SavedOpportunity, SavedOpportunity.opportunity_id == Opportunity.id)
                 .filter(SavedOpportunity.user_id.in_(db.select(student_ids.c.user_id)))
                 .group_by(Opportunity.id, Opportunity.title).order_by(func.count(SavedOpportunity.id).desc(), Opportunity.title).limit(5).all())
    out["engagement"] = {
        "saved_total": SavedOpportunity.query.filter(SavedOpportunity.user_id.in_(db.select(student_ids.c.user_id))).count(),
        "tracked_total": tracked.count(),
        "tracked_by_status": _counts(tracked.with_entities(ApplicationTracker.status, func.count()).group_by(ApplicationTracker.status)),
        "tracker_note": "Tracked applications are students' own self-reported records; EduPath does not submit or verify applications.",
        "assistant_conversations": AIConversation.query.filter(AIConversation.user_id.in_(db.select(student_ids.c.user_id))).count(),
        "recommendation_requests_14d": [{"date": (since + timedelta(days=i)).isoformat(),
                                         "count": series.get((since + timedelta(days=i)).isoformat(), 0)} for i in range(14)],
        "top_saved": [{"opportunity_id": i, "title": t, "saves": c} for i, t, c in top_saved],
    }
    if role == "super_admin":
        out["users"] = {"by_role": _counts(User.query.filter(User.deleted_at.is_(None)).join(Role, Role.id == User.role_id)
                                           .with_entities(Role.name, func.count()).group_by(Role.name)),
                        "universities": University.query.filter(University.deleted_at.is_(None)).count()}
    return out
