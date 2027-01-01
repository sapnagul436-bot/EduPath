"""Opportunity management service: scoping, editing, workflow, search.

Workflow (single source of truth: ``TRANSITIONS``)::

    draft ─submit→ pending_review ─start_review→ under_review ─verify→ verified ─approve→ approved ─publish→ published ─archive→ archived
      ↑                │ withdraw                      └──────────────reject (any review stage)──────────────→ rejected ─submit→ …

Invariants enforced here *and* by a database CHECK constraint:
  * ``publication_status == 'published'`` ⇒ ``verification_status == 'verified'``.
  * Only ``approved`` opportunities can be published.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import current_app, has_app_context

from sqlalchemy import and_, false, func, or_, select
from sqlalchemy import update as sa_update
from sqlalchemy.orm import joinedload

from ..extensions import db
from ..models import (Department, DegreeProgramme, Opportunity, OpportunityCategory,
                      OpportunityEligibleDegreeLevel, OpportunityEligibleDepartment,
                      OpportunityEligibleProgramme, OpportunityEligibleSemester,
                      OpportunityEligibleUniversity, OpportunityReviewHistory, Organization, Skill,
                      University, opportunity_skills)
from ..models.base import (OpportunityStatus as S, PublicationStatus, VerificationStatus, utcnow)
from . import profiles

log = logging.getLogger(__name__)

RELEVANCE_CAP = 500  # max candidates scored by the engine for sort=relevance


class WorkflowError(Exception):
    def __init__(self, message, status=400, code="error", details=None):
        super().__init__(message)
        self.message, self.status, self.code, self.details = message, status, code, details


def today() -> date:
    """The application's calendar date, in ``APP_TIMEZONE`` (default Asia/Karachi, where the first university is).

    Deadlines are calendar dates, so "is it past the deadline?" must use the *local* date, and every component
    (database filters, expiry job, recommendation engine) must use this same function. Timestamps stay in UTC.
    """
    name = current_app.config.get("APP_TIMEZONE", "UTC") if has_app_context() else "UTC"
    return datetime.now(_zone(name)).date()


@lru_cache(maxsize=8)
def _zone(name: str):
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        log.error("Unknown APP_TIMEZONE %r; falling back to UTC", name)
        return timezone.utc


def make_engine():
    """The recommendation engine, pinned to the application's date so it agrees with the database filters."""
    from ai_engine import RecommendationEngine, ScoringConfig
    adapt = bool(current_app.config.get("RECOMMENDATION_ADAPT_TO_PROFILE", True)) if has_app_context() else True
    return RecommendationEngine(config=ScoringConfig(adapt_to_profile=adapt), today=today())


# --------------------------------------------------------------------------- scoping
def org_for(user) -> Organization | None:
    return Organization.query.filter_by(owner_user_id=user.id, deleted_at=None).first()


def is_owner(user, opp) -> bool:
    if user.role_name == "organization":
        org = org_for(user)
        return bool(org and opp.organization_id == org.id)
    return opp.created_by == user.id


def can_manage(user, opp) -> bool:
    """Staff scope. Mirrors ``scope_clause`` exactly (see tests)."""
    role = user.role_name
    if role == "super_admin":
        return True
    if role in ("university_admin", "reviewer"):
        uid = user.university_id
        if uid is None:  # global reviewer: the un-owned queue (organization submissions)
            return opp.owner_university_id is None
        if opp.owner_university_id == uid:
            return True
        unis = {e.university_id for e in opp.eligible_universities}
        return opp.owner_university_id is None and unis == {uid}
    return False


def scope_clause(user):
    """SQL filter equivalent of ``can_manage`` / ownership. ``None`` means no restriction."""
    role = user.role_name
    if role == "super_admin":
        return None
    if role == "organization":
        org = org_for(user)
        return Opportunity.organization_id == org.id if org else false()
    if role in ("university_admin", "reviewer"):
        uid = user.university_id
        if uid is None:
            return Opportunity.owner_university_id.is_(None)
        E = OpportunityEligibleUniversity
        has_u = select(E.opportunity_id).where(E.opportunity_id == Opportunity.id, E.university_id == uid).exists()
        has_other = select(E.opportunity_id).where(E.opportunity_id == Opportunity.id, E.university_id != uid).exists()
        return or_(Opportunity.owner_university_id == uid,
                   and_(Opportunity.owner_university_id.is_(None), has_u, ~has_other))
    return false()


def is_public(opp) -> bool:
    return (opp.deleted_at is None and opp.status == S.PUBLISHED
            and opp.publication_status == PublicationStatus.PUBLISHED
            and opp.verification_status == VerificationStatus.VERIFIED)


def can_view(user, opp) -> bool:
    if opp.deleted_at is not None:
        return False
    if is_public(opp):
        return True
    if user is None or not user.is_authenticated:
        return False
    return can_manage(user, opp) or is_owner(user, opp)


# --------------------------------------------------------------------------- workflow table
TRANSITIONS = {
    "submit":       dict(frm={S.DRAFT, S.REJECTED}, to=S.PENDING_REVIEW, perms=("opportunity.create",), owner_ok=True),
    "withdraw":     dict(frm={S.PENDING_REVIEW}, to=S.DRAFT, perms=("opportunity.create",), owner_ok=True),
    "start_review": dict(frm={S.PENDING_REVIEW}, to=S.UNDER_REVIEW, perms=("opportunity.review",)),
    "verify":       dict(frm={S.UNDER_REVIEW}, to=S.VERIFIED, perms=("opportunity.review",)),
    "approve":      dict(frm={S.VERIFIED}, to=S.APPROVED, perms=("opportunity.approve",)),
    "reject":       dict(frm={S.PENDING_REVIEW, S.UNDER_REVIEW, S.VERIFIED, S.APPROVED}, to=S.REJECTED,
                         perms=("opportunity.review", "opportunity.approve")),
    "publish":      dict(frm={S.APPROVED}, to=S.PUBLISHED, perms=("opportunity.publish",)),
    "archive":      dict(frm={S.PUBLISHED, S.APPROVED, S.VERIFIED, S.EXPIRED}, to=S.ARCHIVED,
                         perms=("opportunity.publish",)),
}
EDITABLE_BY_OWNER = {S.DRAFT, S.PENDING_REVIEW, S.REJECTED}
EDITABLE_BY_STAFF = {S.DRAFT, S.PENDING_REVIEW, S.UNDER_REVIEW, S.VERIFIED, S.APPROVED, S.PUBLISHED, S.REJECTED}
REVERT_ON_EDIT = {S.VERIFIED, S.APPROVED, S.PUBLISHED}
NON_MATERIAL = {"summary", "keywords", "related_interests", "subcategory"}  # edits to these never invalidate verification


def _authorize(user, opp, action):
    spec = TRANSITIONS[action]
    permitted = (spec.get("owner_ok") and is_owner(user, opp) and user.has_permission("opportunity.create")) or \
                (can_manage(user, opp) and any(user.has_permission(p) for p in spec["perms"]))
    if not permitted:
        raise WorkflowError("You do not have permission to perform this action on this opportunity.", 403, "forbidden")
    if opp.status not in spec["frm"]:
        raise WorkflowError(f"Cannot {action.replace('_', ' ')} an opportunity that is '{opp.status}'.", 409, "invalid_transition")
    return spec


def allowed_actions(user, opp) -> list[str]:
    if user is None or not user.is_authenticated:
        return []
    out = []
    for a in TRANSITIONS:
        try:
            _authorize(user, opp, a)
            out.append(a)
        except WorkflowError:
            pass
    return out


def can_edit(user, opp) -> bool:
    if can_manage(user, opp) and user.has_permission("opportunity.create"):
        return opp.status in EDITABLE_BY_STAFF
    return is_owner(user, opp) and user.has_permission("opportunity.create") and opp.status in EDITABLE_BY_OWNER


def _history(opp, user, action, from_status, to_status, note=None):
    row = OpportunityReviewHistory(opportunity_id=opp.id, reviewer_id=user.id if user else None, action=action,
                                   from_status=from_status, to_status=to_status, note=note)
    db.session.add(row)
    db.session.flush()
    return row


# --------------------------------------------------------------------------- field application
_SCALARS = ["summary", "description", "subcategory", "provider_name", "opportunity_type", "source_url",
            "application_url", "country", "city", "location_type", "start_date", "end_date", "deadline",
            "min_cgpa", "max_cgpa", "eligibility_criteria", "required_documents", "benefits",
            "financial_support", "language_requirements"]
_NOT_NULL = {"location_type"}


def _invalid(msg, details=None):
    return WorkflowError(msg, 422, "invalid_reference", details)


def _category(slug):
    cat = OpportunityCategory.query.filter_by(slug=slug, is_active=True).first()
    if not cat:
        raise WorkflowError(f"Unknown or inactive category '{slug}'.", 422, "invalid_category")
    return cat


def _sync(collection, key, wanted, factory):
    wanted = set(wanted)
    for row in list(collection):
        if key(row) not in wanted:
            collection.remove(row)
    have = {key(r) for r in collection}
    for k in sorted(wanted - have):
        collection.append(factory(k))


def _validate_targets(user, uni_ids, dept_ids, prog_ids):
    scoped = user.role_name in ("university_admin", "reviewer") and user.university_id is not None
    if uni_ids:
        found = {u.id for u in University.query.filter(University.id.in_(uni_ids), University.deleted_at.is_(None))}
        if found != set(uni_ids):
            raise _invalid("Unknown university in eligible_university_ids.")
        if scoped and set(uni_ids) != {user.university_id}:
            raise WorkflowError("You can only restrict an opportunity to your own university (or leave it open to all).",
                                403, "forbidden_university")
    depts = {}
    if dept_ids:
        depts = {d.id: d for d in Department.query.filter(Department.id.in_(dept_ids), Department.deleted_at.is_(None))}
        if set(depts) != set(dept_ids):
            raise _invalid("Unknown department in eligible_department_ids.")
        for d in depts.values():
            if uni_ids and d.university_id not in uni_ids:
                raise _invalid("A department does not belong to the eligible universities.")
            if scoped and d.university_id != user.university_id:
                raise WorkflowError("Departments must belong to your university.", 403, "forbidden_university")
    if prog_ids:
        progs = {p.id: p for p in DegreeProgramme.query.filter(DegreeProgramme.id.in_(prog_ids), DegreeProgramme.deleted_at.is_(None))}
        if set(progs) != set(prog_ids):
            raise _invalid("Unknown programme in eligible_programme_ids.")
        for p in progs.values():
            if dept_ids and p.department_id not in dept_ids:
                raise _invalid("A programme does not belong to the eligible departments.")
            uni = p.department.university_id
            if uni_ids and uni not in uni_ids:
                raise _invalid("A programme does not belong to the eligible universities.")
            if scoped and uni != user.university_id:
                raise WorkflowError("Programmes must belong to your university.", 403, "forbidden_university")


def _set_skills(opp, required, preferred):
    req_l = {s.lower() for s in required}
    preferred = [p for p in preferred if p.lower() not in req_l]
    pref_l = {p.lower() for p in preferred}
    rows = profiles.get_or_create_named(Skill, list(required) + preferred)
    db.session.flush()
    opp.skills = rows
    db.session.flush()
    t = opportunity_skills
    db.session.execute(sa_update(t).where(t.c.opportunity_id == opp.id).values(is_required=True))
    pref_ids = [r.id for r in rows if r.name.lower() in pref_l]
    if pref_ids:
        db.session.execute(sa_update(t).where(t.c.opportunity_id == opp.id, t.c.skill_id.in_(pref_ids)).values(is_required=False))
    db.session.expire(opp, ["skills"])


def apply_fields(user, opp, fields: dict) -> set[str]:
    """Apply validated ``fields`` to ``opp`` (must be flushed). Returns names of fields that actually changed."""
    changed: set[str] = set()

    if "title" in fields:
        if not fields["title"]:
            raise WorkflowError("title cannot be empty.", 422, "validation_error")
        if fields["title"] != opp.title:
            opp.title = fields["title"]
            changed.add("title")
    if "category" in fields:
        if not fields["category"]:
            raise WorkflowError("category cannot be empty.", 422, "validation_error")
        cat = _category(fields["category"])
        if cat.id != opp.category_id:
            opp.category_id = cat.id
            changed.add("category")

    for k in _SCALARS:
        if k in fields:
            v = fields[k]
            if v is None and k in _NOT_NULL:
                continue
            if getattr(opp, k) != v:
                setattr(opp, k, v)
                changed.add(k)

    if opp.min_cgpa is not None and opp.max_cgpa is not None and opp.min_cgpa > opp.max_cgpa:
        raise WorkflowError("min_cgpa cannot exceed max_cgpa.", 422, "validation_error")
    if opp.start_date and opp.end_date and opp.end_date < opp.start_date:
        raise WorkflowError("end_date cannot be before start_date.", 422, "validation_error")

    for tag_field in ("keywords", "related_interests"):
        if tag_field in fields:
            new = profiles.csv(fields[tag_field] or [])
            if new != getattr(opp, tag_field):
                setattr(opp, tag_field, new)
                changed.add(tag_field)

    if "required_skills" in fields or "preferred_skills" in fields:
        cur_req, cur_pref = opp.skills_by_flag() if opp.id else ([], [])
        req = fields["required_skills"] if fields.get("required_skills") is not None else (
            [] if "required_skills" in fields else cur_req)
        pref = fields["preferred_skills"] if fields.get("preferred_skills") is not None else (
            [] if "preferred_skills" in fields else cur_pref)
        if ({s.lower() for s in req}, {s.lower() for s in pref}) != ({s.lower() for s in cur_req}, {s.lower() for s in cur_pref}):
            _set_skills(opp, req, pref)
            changed.add("skills")

    # eligibility relations (explicit null == [] == open to all)
    rels = {
        "eligible_university_ids": ("eligible_universities", lambda r: r.university_id,
                                    lambda k: OpportunityEligibleUniversity(university_id=k)),
        "eligible_department_ids": ("eligible_departments", lambda r: r.department_id,
                                    lambda k: OpportunityEligibleDepartment(department_id=k)),
        "eligible_programme_ids": ("eligible_programmes", lambda r: r.programme_id,
                                   lambda k: OpportunityEligibleProgramme(programme_id=k)),
        "eligible_degree_levels": ("eligible_degree_levels", lambda r: r.degree_level,
                                   lambda k: OpportunityEligibleDegreeLevel(degree_level=k)),
        "eligible_semesters": ("eligible_semesters", lambda r: r.semester,
                               lambda k: OpportunityEligibleSemester(semester=k)),
    }
    touched = [k for k in rels if k in fields]
    if touched:
        def final(field, attr, key):
            return set(fields[field] or []) if field in fields else {key(r) for r in getattr(opp, attr)}
        uni = final("eligible_university_ids", "eligible_universities", rels["eligible_university_ids"][1])
        dep = final("eligible_department_ids", "eligible_departments", rels["eligible_department_ids"][1])
        prg = final("eligible_programme_ids", "eligible_programmes", rels["eligible_programme_ids"][1])
        if any(k in fields for k in ("eligible_university_ids", "eligible_department_ids", "eligible_programme_ids")):
            _validate_targets(user, uni, dep, prg)
        for field in touched:
            attr, key, factory = rels[field]
            before = {key(r) for r in getattr(opp, attr)}
            wanted = set(fields[field] or [])
            if before != wanted:
                _sync(getattr(opp, attr), key, wanted, factory)
                changed.add(field)
    return changed


# --------------------------------------------------------------------------- create / edit / delete
_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")


def normalise_title(title: str) -> str:
    """Case, punctuation, spacing, a leading "the" and year numbers are ignored when comparing titles, so
    "The Python  Internship (2027)!" and "python internship" are the same opportunity."""
    t = _YEAR.sub(" ", (title or "").casefold())
    t = re.sub(r"[^\w]+", " ", t, flags=re.UNICODE).strip()
    return re.sub(r"^the ", "", t)


def _find_duplicate(title, provider, exclude_id=None):
    """An active opportunity from the same provider whose normalised title matches (None if there is none)."""
    q = Opportunity.query.filter(Opportunity.deleted_at.is_(None),
                                 Opportunity.status.notin_([S.ARCHIVED, S.EXPIRED, S.REJECTED]),
                                 func.lower(func.coalesce(Opportunity.provider_name, "")) == (provider or "").strip().lower())
    if exclude_id:
        q = q.filter(Opportunity.id != exclude_id)
    wanted = normalise_title(title)
    return next((o for o in q if normalise_title(o.title) == wanted), None) if wanted else None


def create(user, data) -> Opportunity:
    fields = data.model_dump(exclude_unset=True)
    title, slug = fields.pop("title"), fields.pop("category")
    owner_uni = fields.pop("owner_university_id", None)
    role = user.role_name

    org = None
    if role == "organization":
        org = org_for(user)
        if not org:
            raise WorkflowError("Organization profile not found.", 403, "forbidden")
        if owner_uni is not None:
            raise WorkflowError("Organizations cannot set owner_university_id.", 403, "forbidden")
    elif role == "super_admin":
        if owner_uni is not None and not db.session.get(University, owner_uni):
            raise WorkflowError("Unknown owner_university_id.", 422, "invalid_reference")
    elif user.university_id is not None:  # scoped staff: forced to own university
        if owner_uni not in (None, user.university_id):
            raise WorkflowError("You can only create opportunities for your own university.", 403, "forbidden_university")
        owner_uni = user.university_id

    cat = _category(slug)
    if _find_duplicate(title, fields.get("provider_name")):
        raise WorkflowError("An active opportunity with this title and provider already exists.", 409, "duplicate")

    opp = Opportunity(title=title, category_id=cat.id, status=S.DRAFT, created_by=user.id,
                      organization_id=org.id if org else None, owner_university_id=owner_uni,
                      verification_status=VerificationStatus.UNVERIFIED, publication_status=PublicationStatus.UNPUBLISHED)
    db.session.add(opp)
    db.session.flush()
    apply_fields(user, opp, fields)
    _history(opp, user, "create", None, S.DRAFT)
    return opp


def update(user, opp, data) -> tuple[Opportunity, dict]:
    if not can_edit(user, opp):
        if can_manage(user, opp) or is_owner(user, opp):
            raise WorkflowError(f"An opportunity that is '{opp.status}' cannot be edited by you.", 409, "not_editable")
        raise WorkflowError("You do not have permission to edit this opportunity.", 403, "forbidden")
    fields = data.model_dump(exclude_unset=True)
    if "title" in fields or "provider_name" in fields:
        title = fields.get("title") or opp.title
        provider = fields["provider_name"] if "provider_name" in fields else opp.provider_name
        if _find_duplicate(title, provider, exclude_id=opp.id):
            raise WorkflowError("An active opportunity with this title and provider already exists.", 409, "duplicate")
    changed = apply_fields(user, opp, fields)
    info = {"changed": sorted(changed), "reverted": False}
    if not changed:
        return opp, info
    if opp.status in REVERT_ON_EDIT and (changed - NON_MATERIAL):
        prev = opp.status
        opp.status = S.PENDING_REVIEW
        opp.verification_status = VerificationStatus.UNVERIFIED
        opp.publication_status = PublicationStatus.UNPUBLISHED
        opp.verified_at = opp.published_at = None
        _history(opp, user, "edit_reverted", prev, S.PENDING_REVIEW,
                 f"Material fields changed after {prev}: {', '.join(sorted(changed - NON_MATERIAL))}. Re-review required.")
        info["reverted"] = True
    else:
        _history(opp, user, "edit", opp.status, opp.status, f"Changed: {', '.join(sorted(changed))}")
    return opp, info


def delete_draft(user, opp):
    if not (is_owner(user, opp) or (can_manage(user, opp) and user.has_permission("opportunity.create"))):
        raise WorkflowError("You do not have permission to delete this opportunity.", 403, "forbidden")
    if opp.status not in (S.DRAFT, S.REJECTED):
        raise WorkflowError("Only draft or rejected opportunities can be deleted. Archive it instead.", 409, "not_deletable")
    _history(opp, user, "delete", opp.status, opp.status)
    opp.soft_delete()


# --------------------------------------------------------------------------- transitions
def _preconditions(user, opp, action, note):
    problems = []
    if action == "submit":
        if len((opp.description or "").strip()) < 20:
            problems.append({"field": "description", "message": "A description of at least 20 characters is required."})
        if opp.deadline and opp.deadline < today():
            problems.append({"field": "deadline", "message": "The deadline is in the past."})
        if not opp.category or not opp.category.is_active:
            problems.append({"field": "category", "message": "Category is inactive."})
        if opp.organization_id:
            org = db.session.get(Organization, opp.organization_id)
            if not org or org.deleted_at or org.status != "active":
                raise WorkflowError("This organization is not active.", 403, "org_not_verified")
            if org.verification_status != VerificationStatus.VERIFIED:
                raise WorkflowError("Your organization must be verified before opportunities can be submitted for review.",
                                    403, "org_not_verified")
    elif action == "verify":
        if not (opp.source_url or "").strip():
            problems.append({"field": "source_url", "message": "An official source URL is required to verify an opportunity."})
        if (_cfg("OPPORTUNITY_SEPARATE_VERIFIER") and user.role_name != "super_admin"
                and opp.created_by == user.id):
            raise WorkflowError("A different person must verify this opportunity (separation of duties).", 403, "separate_verifier")
    elif action == "reject":
        if len((note or "").strip()) < 3:
            problems.append({"field": "note", "message": "A rejection note is required."})
    elif action == "publish":
        # Hard stop: never publish what is not verified.
        if opp.verification_status != VerificationStatus.VERIFIED or not opp.verified_at:
            raise WorkflowError("Unverified opportunities cannot be published.", 409, "not_verified")
        if not (opp.source_url or "").strip():
            problems.append({"field": "source_url", "message": "An official source URL is required."})
        if opp.deadline and opp.deadline < today():
            problems.append({"field": "deadline", "message": "The deadline has passed; edit it or archive the opportunity."})
    if problems:
        raise WorkflowError("The opportunity is not ready for this step.", 422, "precondition_failed", problems)


def _cfg(key):
    from flask import current_app
    return current_app.config.get(key)


def transition(user, opp, action, note=None) -> OpportunityReviewHistory:
    spec = _authorize(user, opp, action)
    _preconditions(user, opp, action, note)
    prev = opp.status
    opp.status = spec["to"]

    if action == "submit":
        opp.verification_status = VerificationStatus.UNVERIFIED
        opp.publication_status = PublicationStatus.UNPUBLISHED
        opp.verified_at = opp.published_at = opp.reviewed_by = None
    elif action == "withdraw":
        pass
    elif action == "start_review":
        opp.reviewed_by = user.id
    elif action == "verify":
        opp.verification_status = VerificationStatus.VERIFIED
        opp.verified_at, opp.reviewed_by = utcnow(), user.id
    elif action == "approve":
        opp.reviewed_by = user.id
    elif action == "reject":
        opp.verification_status = VerificationStatus.REJECTED
        opp.publication_status = PublicationStatus.UNPUBLISHED
        opp.verified_at = opp.published_at = None
        opp.reviewed_by = user.id
    elif action == "publish":
        opp.publication_status = PublicationStatus.PUBLISHED
        opp.published_at = utcnow()
    elif action == "archive":
        opp.publication_status = PublicationStatus.ARCHIVED

    row = _history(opp, user, action, prev, opp.status, note)
    db.session.flush()  # history row id is part of every notification's dedupe key
    _notify_parties(opp, action, row, note, prev, user)
    return row


def _notify_parties(opp, action, history_row, note, prev_status, actor):
    """Notifications caused by a workflow step (imported lazily: the notification service builds on this module)."""
    from . import notifications as notif
    notif.notify_opportunity_review(opp, action, history_row.id, note, actor.id if actor else None)
    if action == "archive" and prev_status == S.PUBLISHED:  # it was public, so students may have saved/tracked it
        notif.notify_opportunity_unavailable(opp, history_row.id)


def expire_overdue(on: date | None = None) -> list[int]:
    """Mark published opportunities whose deadline has passed as expired. Run daily (``flask expire-opportunities``)."""
    on = on or today()
    rows = Opportunity.query.filter(Opportunity.status == S.PUBLISHED, Opportunity.deadline.isnot(None),
                                    Opportunity.deadline < on, Opportunity.deleted_at.is_(None)).all()
    for opp in rows:
        opp.status = S.EXPIRED
        opp.publication_status = PublicationStatus.UNPUBLISHED
        _history(opp, None, "expire", S.PUBLISHED, S.EXPIRED, f"Deadline {opp.deadline.isoformat()} passed.")
    return [o.id for o in rows]


# --------------------------------------------------------------------------- search
def _open_or(model, col, wanted):
    """Opportunity has no restriction of this kind, or explicitly lists ``wanted``."""
    any_rows = select(model.opportunity_id).where(model.opportunity_id == Opportunity.id).exists()
    has = select(model.opportunity_id).where(model.opportunity_id == Opportunity.id, col == wanted).exists()
    return or_(~any_rows, has)


def _like(term):
    esc = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{esc}%"


def build_query(user, p, mode):
    q = Opportunity.query.options(joinedload(Opportunity.category)).filter(Opportunity.deleted_at.is_(None))
    if mode == "public":
        q = q.filter(Opportunity.status == S.PUBLISHED, Opportunity.publication_status == PublicationStatus.PUBLISHED,
                     Opportunity.verification_status == VerificationStatus.VERIFIED,
                     or_(Opportunity.deadline.is_(None), Opportunity.deadline >= today()))
    else:
        clause = scope_clause(user)
        if clause is not None:
            q = q.filter(clause)
        if p.status:
            q = q.filter(Opportunity.status == p.status)
        if p.verification_status:
            q = q.filter(Opportunity.verification_status == p.verification_status)
        if p.mine:
            q = q.filter(Opportunity.created_by == user.id)

    if p.q:
        like = _like(p.q.strip())
        q = q.filter(or_(Opportunity.title.ilike(like, escape="\\"), Opportunity.provider_name.ilike(like, escape="\\"),
                         Opportunity.summary.ilike(like, escape="\\"), Opportunity.description.ilike(like, escape="\\"),
                         Opportunity.keywords.ilike(like, escape="\\"),
                         Opportunity.related_interests.ilike(like, escape="\\")))
    if p.provider:
        q = q.filter(Opportunity.provider_name.ilike(_like(p.provider.strip()), escape="\\"))
    if p.category:
        q = q.join(OpportunityCategory, OpportunityCategory.id == Opportunity.category_id).filter(
            OpportunityCategory.slug == p.category)
    if p.university_id:
        q = q.filter(_open_or(OpportunityEligibleUniversity, OpportunityEligibleUniversity.university_id, p.university_id))
    if p.department_id:
        q = q.filter(_open_or(OpportunityEligibleDepartment, OpportunityEligibleDepartment.department_id, p.department_id))
    if p.programme_id:
        q = q.filter(_open_or(OpportunityEligibleProgramme, OpportunityEligibleProgramme.programme_id, p.programme_id))
    if p.degree_level:
        q = q.filter(_open_or(OpportunityEligibleDegreeLevel, OpportunityEligibleDegreeLevel.degree_level, p.degree_level))
    if p.semester:
        q = q.filter(_open_or(OpportunityEligibleSemester, OpportunityEligibleSemester.semester, p.semester))
    if p.cgpa is not None:  # opportunities a student with this CGPA is not excluded from
        q = q.filter(or_(Opportunity.min_cgpa.is_(None), Opportunity.min_cgpa <= p.cgpa),
                     or_(Opportunity.max_cgpa.is_(None), Opportunity.max_cgpa >= p.cgpa))
    if p.open_to_all:
        for m in (OpportunityEligibleUniversity, OpportunityEligibleDepartment, OpportunityEligibleProgramme):
            q = q.filter(~select(m.opportunity_id).where(m.opportunity_id == Opportunity.id).exists())
    if p.location:
        like = _like(p.location.strip())
        q = q.filter(or_(Opportunity.city.ilike(like, escape="\\"), Opportunity.country.ilike(like, escape="\\")))
    if p.location_type:
        q = q.filter(Opportunity.location_type == p.location_type)
    if p.closing_within:
        q = q.filter(Opportunity.deadline >= today(), Opportunity.deadline <= today() + timedelta(days=p.closing_within))
    if p.deadline_from:
        q = q.filter(Opportunity.deadline >= p.deadline_from)
    if p.deadline_to:
        q = q.filter(Opportunity.deadline <= p.deadline_to)
    names = [s.strip().lower() for s in (p.skills or "").split(",") if s.strip()]
    if names:
        q = q.filter(select(opportunity_skills.c.opportunity_id).join(Skill, Skill.id == opportunity_skills.c.skill_id)
                     .where(opportunity_skills.c.opportunity_id == Opportunity.id, func.lower(Skill.name).in_(names)).exists())
    return q


def _order(q, sort):
    if sort == "deadline":
        return q.order_by(Opportunity.deadline.is_(None), Opportunity.deadline.asc(), Opportunity.id.asc())
    return q.order_by(func.coalesce(Opportunity.published_at, Opportunity.created_at).desc(), Opportunity.id.desc())


def search(user, p, mode="public"):
    """Return (items, meta). ``mode`` is 'public' (published only) or 'manage' (role-scoped)."""
    q = build_query(user, p, mode)
    meta = {"page": p.page, "per_page": p.per_page, "sort": p.sort}

    student = getattr(user, "profile", None) if user is not None and user.is_authenticated and user.role_name == "student" else None
    if p.sort == "relevance" and mode == "public" and student is not None:
        return _relevance_page(q, p, student, meta)

    if p.sort == "relevance":
        meta["relevance_applied"] = False
        meta["note"] ="Relevance ranking needs a signed-in student profile; showing latest instead."
    total = q.order_by(None).count()
    rows = _order(q, "latest" if p.sort == "relevance" else p.sort).offset((p.page - 1) * p.per_page).limit(p.per_page).all()
    meta.update(total=total, pages=max(1, -(-total // p.per_page)))
    items = [o.to_dict() for o in rows]
    if mode == "public" and student is not None:
        annotate_for_student(student, rows, items)
    if mode == "manage":  # the management screens show only the buttons this person may actually use
        for o, d in zip(rows, items):
            d["allowed_actions"] = allowed_actions(user, o)
            d["can_edit"] = can_edit(user, o)
    return items, meta


def annotate_for_student(profile, rows, items, have_eligibility=False):
    """Add the signed-in student's own context to a page of results: whether each item is saved or tracked and, unless
    the relevance path already did it, the engine's eligibility verdict (one engine call for the page)."""
    if not rows:
        return
    from ..models import ApplicationTracker, SavedOpportunity
    ids = [o.id for o in rows]
    saved = {r[0] for r in db.session.execute(select(SavedOpportunity.opportunity_id).where(
        SavedOpportunity.user_id == profile.user_id, SavedOpportunity.opportunity_id.in_(ids)))}
    tracked = dict(db.session.execute(select(ApplicationTracker.opportunity_id, ApplicationTracker.status).where(
        ApplicationTracker.user_id == profile.user_id, ApplicationTracker.opportunity_id.in_(ids))).all())
    verdicts = {}
    if not have_eligibility:
        from .recommendations import engine_inputs, skill_flags_for
        res = make_engine().recommend(_student_input(profile), engine_inputs(rows, skill_flags_for(rows)),
                                      top_k=None, include_ineligible=True)
        verdicts = {str(r["opportunity_id"]): r for r in res["recommendations"]}
    for o, d in zip(rows, items):
        d["saved"] = o.id in saved
        d["tracker_status"] = tracked.get(o.id)
        if not have_eligibility:
            r = verdicts.get(str(o.id))
            d["eligibility_status"] = r["eligibility_status"] if r else None


def _student_input(profile):
    from .learning import student_engine_input
    return student_engine_input(profile)[0]


def _relevance_page(q, p, student, meta):
    total = q.order_by(None).count()
    rows = _order(q, "latest").limit(RELEVANCE_CAP).all()
    by_id = {str(o.id): o for o in rows}
    result = make_engine().recommend(_student_input(student), [o.to_engine_input() for o in rows],
                                              top_k=None, include_ineligible=True)
    scored = {str(r["opportunity_id"]): r for r in result["recommendations"]}
    ordered = [by_id[k] for k in scored if k in by_id] + [o for k, o in by_id.items() if k not in scored]
    start = (p.page - 1) * p.per_page
    items = []
    for o in ordered[start:start + p.per_page]:
        d = o.to_dict()
        r = scored.get(str(o.id))
        d["relevance_score"] = r["relevance_score"] if r else None
        d["eligibility_status"] = r["eligibility_status"] if r else None
        items.append(d)
    meta.update(total=total, pages=max(1, -(-total // p.per_page)), relevance_applied=True,
                relevance_truncated=total > RELEVANCE_CAP)
    annotate_for_student(student, ordered[start:start + p.per_page], items, have_eligibility=True)
    return items, meta


def my_eligibility(user, opp):
    """Engine assessment of one opportunity for the signed-in student (None for other roles)."""
    if user is None or not user.is_authenticated or user.role_name != "student" or not user.profile:
        return None
    res = make_engine().recommend(_student_input(user.profile), [opp.to_engine_input()],
                                           top_k=None, include_ineligible=True)
    if not res["recommendations"]:
        return {"eligibility_status": "Eligibility Unknown", "reasons": [], "missing_info": [],
                "note": "Not evaluated (opportunity is not currently active)."}
    r = res["recommendations"][0]
    return {"eligibility_status": r["eligibility_status"], "reasons": r["eligibility_reasons"],
            "missing_info": r["missing_info"], "relevance_score": r["relevance_score"]}


def related(opp, limit=5):
    pool = Opportunity.query.filter(Opportunity.deleted_at.is_(None), Opportunity.status == S.PUBLISHED,
                                    Opportunity.verification_status == VerificationStatus.VERIFIED,
                                    or_(Opportunity.deadline.is_(None), Opportunity.deadline >= today())) \
        .order_by(Opportunity.id.desc()).limit(RELEVANCE_CAP).all()
    if opp.id not in {o.id for o in pool}:
        pool.append(opp)
    items = make_engine().similar(opp.id, [o.to_engine_input() for o in pool], top_k=limit) if is_public(opp) else []
    return items
