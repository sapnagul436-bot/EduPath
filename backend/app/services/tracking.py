"""Saved opportunities and the personal application tracker.

IMPORTANT - what an "application" means here
    EduPath does **not** submit applications to organizations and has no integration that could. An
    ``ApplicationTracker`` row is the *student's own record*: statuses such as ``applied`` mean "the student says they
    applied" and are never verified by the organization. Every serialized tracker says so explicitly
    (``TRACKING_DISCLAIMER``) and points to the opportunity's real ``application_url`` where one exists.

Ownership: every query is filtered by ``user_id``; another student's rows are indistinguishable from missing rows (404).
"""
from __future__ import annotations

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from ..extensions import db
from ..models import (ApplicationStatusHistory, ApplicationTracker, Opportunity, OpportunityCategory,
                      SavedOpportunity)
from ..models.base import ApplicationStatus as AS, utcnow
from .opportunities import is_public, today

TRACKING_DISCLAIMER = {
    "scope": "edupath_personal_tracker",
    "submitted_through_edupath": False,
    "verified_by_organization": False,
    "message": ("This is your own record. EduPath does not submit applications for you and cannot confirm that an "
                "organization received one. Apply through the organization's own application link."),
}

# Wording is deliberately honest: statuses are what the *student* reports.
STATUS_INFO = {
    AS.INTERESTED: ("Interested", "دلچسپی ہے", "You want to keep an eye on this opportunity."),
    AS.PLANNING: ("Planning to apply", "درخواست دینے کا ارادہ", "You intend to apply through the organization."),
    AS.APPLIED: ("Applied (self-reported)", "درخواست دے دی (آپ کی اطلاع کے مطابق)",
                 "You report that you applied directly to the organization."),
    AS.UNDER_REVIEW: ("Under review (self-reported)", "زیرِ جائزہ (آپ کی اطلاع کے مطابق)",
                      "You report that the organization is reviewing your application."),
    AS.ACCEPTED: ("Accepted (self-reported)", "منظور (آپ کی اطلاع کے مطابق)",
                  "You report that the organization accepted you."),
    AS.REJECTED: ("Not selected (self-reported)", "منتخب نہیں ہوئے (آپ کی اطلاع کے مطابق)",
                  "You report that the organization did not select you."),
}
APPLIED_OR_LATER = (AS.APPLIED, AS.UNDER_REVIEW, AS.ACCEPTED, AS.REJECTED)
NEEDS_APPLIED_FIRST = (AS.UNDER_REVIEW, AS.ACCEPTED, AS.REJECTED)


class TrackingError(Exception):
    def __init__(self, message, status=400, code="bad_request", details=None):
        super().__init__(message)
        self.message, self.status, self.code, self.details = message, status, code, details


def status_catalogue():
    return [{"status": s, "label": STATUS_INFO[s][0], "label_ur": STATUS_INFO[s][1],
             "description": STATUS_INFO[s][2], "requires_applied_date": s in APPLIED_OR_LATER} for s in AS.ALL]


# --------------------------------------------------------------------------- shared helpers
def availability(opp: Opportunity) -> str:
    """open | closed (deadline passed) | unavailable (no longer public: withdrawn, archived, deleted...)."""
    if not is_public(opp):
        return "unavailable"
    if opp.deadline is not None and opp.deadline < today():
        return "closed"
    return "open"


def opportunity_card(opp: Opportunity) -> dict:
    """What a student may see about an opportunity they saved/tracked. Withdrawn items expose almost nothing."""
    state = availability(opp)
    if state == "unavailable":
        return {"id": opp.id, "title": opp.title, "availability": state}
    return {"id": opp.id, "title": opp.title, "summary": opp.summary,
            "category": opp.category.to_dict() if opp.category else None, "provider_name": opp.provider_name,
            "location_type": opp.location_type, "city": opp.city, "country": opp.country,
            "deadline": opp.deadline.isoformat() if opp.deadline else None, "availability": state,
            "how_to_apply": {"application_url": opp.application_url, "source_url": opp.source_url}}


def _public_or_404(opportunity_id: int) -> Opportunity:
    opp = db.session.get(Opportunity, opportunity_id)
    if opp is None or not is_public(opp):
        raise TrackingError("Opportunity not found.", 404, "not_found")
    return opp


def _page(q, page, per_page):
    total = q.order_by(None).count()
    rows = q.offset((page - 1) * per_page).limit(per_page).all()
    return rows, {"page": page, "per_page": per_page, "total": total, "pages": max(1, -(-total // per_page))}


# --------------------------------------------------------------------------- saved opportunities
def save(user, opportunity_id: int):
    """Idempotent: saving twice never creates a second row. Returns ``(row, created)``."""
    opp = _public_or_404(opportunity_id)
    existing = SavedOpportunity.query.filter_by(user_id=user.id, opportunity_id=opp.id).first()
    if existing:
        return existing, False
    row = SavedOpportunity(user_id=user.id, opportunity_id=opp.id)
    db.session.add(row)
    try:
        db.session.commit()
    except IntegrityError:  # a concurrent request won the race: the unique constraint is the arbiter
        db.session.rollback()
        return SavedOpportunity.query.filter_by(user_id=user.id, opportunity_id=opp.id).one(), False
    return row, True


def unsave(user, opportunity_id: int) -> None:
    row = SavedOpportunity.query.filter_by(user_id=user.id, opportunity_id=opportunity_id).first()
    if row is None:
        raise TrackingError("This opportunity is not in your saved list.", 404, "not_found")
    db.session.delete(row)
    db.session.commit()


def list_saved(user, *, page=1, per_page=20, category=None, availability_filter="all", q=None, sort="saved_at",
               order=None):
    query = (SavedOpportunity.query.join(Opportunity, SavedOpportunity.opportunity_id == Opportunity.id)
             .options(joinedload(SavedOpportunity.opportunity).joinedload(Opportunity.category))
             .filter(SavedOpportunity.user_id == user.id))
    if category:
        query = query.join(OpportunityCategory, Opportunity.category_id == OpportunityCategory.id) \
                     .filter(OpportunityCategory.slug == category)
    if q:
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        query = query.filter(Opportunity.title.ilike(like, escape="\\"))
    public = (Opportunity.deleted_at.is_(None), Opportunity.status == "published",
              Opportunity.publication_status == "published", Opportunity.verification_status == "verified")
    if availability_filter == "unavailable":
        query = query.filter(~db.and_(*public))
    elif availability_filter in ("open", "closed"):
        query = query.filter(*public)
        deadline_open = db.or_(Opportunity.deadline.is_(None), Opportunity.deadline >= today())
        query = query.filter(deadline_open if availability_filter == "open" else ~deadline_open)
    order = order or ("asc" if sort == "deadline" else "desc")
    if sort == "deadline":
        col = Opportunity.deadline.asc() if order == "asc" else Opportunity.deadline.desc()
        query = query.order_by(Opportunity.deadline.is_(None), col, SavedOpportunity.id.desc())  # no-deadline last
    else:
        # MySQL DATETIME has whole-second precision, so saves made within one second tie: break ties by id, in the
        # same direction as the requested order (oldest first must also mean first saved first).
        query = query.order_by(*((SavedOpportunity.created_at.asc(), SavedOpportunity.id.asc()) if order == "asc"
                                 else (SavedOpportunity.created_at.desc(), SavedOpportunity.id.desc())))
    rows, meta = _page(query, page, per_page)
    tracked = {t.opportunity_id: t for t in ApplicationTracker.query.filter(
        ApplicationTracker.user_id == user.id,
        ApplicationTracker.opportunity_id.in_([r.opportunity_id for r in rows] or [0])).all()}
    items = [{"saved_at": r.created_at.isoformat(), "opportunity": opportunity_card(r.opportunity),
              "application": ({"id": tracked[r.opportunity_id].id, "status": tracked[r.opportunity_id].status}
                              if r.opportunity_id in tracked else None)} for r in rows]
    return items, meta


# --------------------------------------------------------------------------- application tracker
def _tracker_dict(t: ApplicationTracker, detail=False) -> dict:
    d = {"id": t.id, "opportunity_id": t.opportunity_id, "status": t.status,
         "status_label": STATUS_INFO[t.status][0], "notes": t.notes,
         "applied_on": t.applied_on.isoformat() if t.applied_on else None,
         "personal_deadline": t.personal_deadline.isoformat() if t.personal_deadline else None,
         "created_at": t.created_at.isoformat() if t.created_at else None,
         "updated_at": t.updated_at.isoformat() if t.updated_at else None,
         "opportunity": opportunity_card(t.opportunity), "tracking": TRACKING_DISCLAIMER}
    if detail:
        d["history"] = [h.to_dict() for h in t.history]
    return d


def _owned(user, tracker_id: int) -> ApplicationTracker:
    t = ApplicationTracker.query.filter_by(id=tracker_id, user_id=user.id).first()
    if t is None:
        raise TrackingError("Application record not found.", 404, "not_found")
    return t


def _validate_applied_on(status, applied_on):
    if applied_on is not None and applied_on > today():
        raise TrackingError("applied_on cannot be in the future.", 422, "validation_error",
                            [{"field": "applied_on", "message": "cannot be in the future"}])
    if applied_on is not None and status not in APPLIED_OR_LATER:
        raise TrackingError("applied_on only makes sense once the status is 'applied' or later.", 422,
                            "validation_error", [{"field": "applied_on", "message": "status is before 'applied'"}])


def create_tracker(user, *, opportunity_id, status=AS.INTERESTED, notes=None, applied_on=None, personal_deadline=None):
    opp = _public_or_404(opportunity_id)
    existing = ApplicationTracker.query.filter_by(user_id=user.id, opportunity_id=opp.id).first()
    if existing:
        raise TrackingError("You are already tracking this opportunity.", 409, "already_tracked",
                            {"application_id": existing.id})
    _validate_applied_on(status, applied_on)
    if status in APPLIED_OR_LATER and applied_on is None:
        if status != AS.APPLIED:  # a date we cannot infer: never invent one
            raise TrackingError("Provide applied_on (the date you applied) for this status.", 422, "validation_error",
                                [{"field": "applied_on", "message": "required for this status"}])
        applied_on = today()
    t = ApplicationTracker(user_id=user.id, opportunity_id=opp.id, status=status, notes=notes,
                           applied_on=applied_on, personal_deadline=personal_deadline)
    t.history.append(ApplicationStatusHistory(from_status=None, to_status=status, note="Started tracking"))
    db.session.add(t)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        existing = ApplicationTracker.query.filter_by(user_id=user.id, opportunity_id=opp.id).one()
        raise TrackingError("You are already tracking this opportunity.", 409, "already_tracked",
                            {"application_id": existing.id})
    return t


def update_tracker(user, tracker_id, fields: dict):
    """``fields`` holds only what the client sent. Returns ``(tracker, status_changed)``."""
    t = _owned(user, tracker_id)
    old = t.status
    new = fields.get("status", old)
    changed = new != old
    if changed and new in NEEDS_APPLIED_FIRST and old not in APPLIED_OR_LATER:
        raise TrackingError(f"Mark the opportunity as 'applied' before '{new}'.", 409, "invalid_transition",
                            {"from": old, "to": new})
    if "applied_on" in fields:
        _validate_applied_on(new, fields["applied_on"])
        t.applied_on = fields["applied_on"]
    if changed and new == AS.APPLIED and t.applied_on is None:
        t.applied_on = today()
    if new in NEEDS_APPLIED_FIRST and t.applied_on is None:
        raise TrackingError("Provide applied_on (the date you applied) for this status.", 422, "validation_error",
                            [{"field": "applied_on", "message": "required for this status"}])
    if "notes" in fields:
        t.notes = fields["notes"]
    if "personal_deadline" in fields:
        t.personal_deadline = fields["personal_deadline"]
    if changed:
        t.status = new
        entry = ApplicationStatusHistory(from_status=old, to_status=new, note=fields.get("note"), created_at=utcnow())
        t.history.append(entry)
        db.session.flush()
        # same transaction as the change: both persist or neither does. Worded as the student's own record.
        from . import notifications as notif
        notif.notify_application_status(t, entry.id, t.opportunity.title)
    t.updated_at = utcnow()
    db.session.commit()
    return t, changed


def delete_tracker(user, tracker_id) -> ApplicationTracker:
    t = _owned(user, tracker_id)
    db.session.delete(t)  # history rows go with it (cascade)
    db.session.commit()
    return t


def get_tracker(user, tracker_id) -> dict:
    return _tracker_dict(_owned(user, tracker_id), detail=True)


def list_trackers(user, *, page=1, per_page=20, status=None, sort="updated"):
    q = (ApplicationTracker.query.join(Opportunity, ApplicationTracker.opportunity_id == Opportunity.id)
         .options(joinedload(ApplicationTracker.opportunity).joinedload(Opportunity.category))
         .filter(ApplicationTracker.user_id == user.id))
    if status:
        q = q.filter(ApplicationTracker.status == status)
    if sort == "deadline":  # the student's own deadline first, else the opportunity's; undated last
        eff = func.coalesce(ApplicationTracker.personal_deadline, Opportunity.deadline)
        q = q.order_by(eff.is_(None), eff.asc(), ApplicationTracker.id.desc())
    elif sort == "created":
        q = q.order_by(ApplicationTracker.created_at.desc(), ApplicationTracker.id.desc())
    else:
        q = q.order_by(ApplicationTracker.updated_at.desc(), ApplicationTracker.id.desc())
    rows, meta = _page(q, page, per_page)
    counts = dict(db.session.query(ApplicationTracker.status, func.count(ApplicationTracker.id))
                  .filter(ApplicationTracker.user_id == user.id).group_by(ApplicationTracker.status).all())
    meta["counts_by_status"] = {s: counts.get(s, 0) for s in AS.ALL}
    meta["tracking"] = TRACKING_DISCLAIMER
    return [_tracker_dict(t) for t in rows], meta
