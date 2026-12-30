"""Role-scoped reports (CSV / Excel / JSON).

Every report declares which roles may run it and builds its rows from the same scope rules the API uses
(``scope_clause``), so an export can never contain more than the caller can already see on screen:

* students export only their own tracker and bookmarks;
* organizations see their own opportunities with *aggregate* save/track counts, never who saved them;
* university administrators and reviewers see their university's opportunities and review activity, and
  *aggregate* student engagement by department (no names, e-mails or CGPA);
* only a super administrator gets platform-wide reports.

Cells are neutralised against spreadsheet formula injection (a text value that starts with = + - @ tab or CR is
prefixed with an apostrophe in CSV and stored as a plain string in Excel).
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Callable

from sqlalchemy import func

from ..extensions import db
from ..models import (AIConversation, ApplicationTracker, Department, Opportunity, OpportunityCategory,
                      OpportunityReviewHistory, Organization, SavedOpportunity, StudentProfile, University, User)
from .opportunities import scope_clause, today

MAX_ROWS = 20000
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


class ReportError(ValueError):
    """Bad request parameters (becomes HTTP 422)."""


@dataclass(frozen=True)
class Report:
    key: str
    title: str
    description: str
    roles: tuple
    date_field: str  # which timestamp the from/to range filters, for the catalogue
    build: Callable  # (user, start, end) -> (columns, query-or-iterable of tuples)


def _iso(v):
    if isinstance(v, datetime):
        return v.replace(microsecond=0).isoformat() + "Z" if v.tzinfo is None else v.isoformat()
    return v.isoformat() if isinstance(v, date) else v


def _range(col, start, end):
    conds = []
    if start:
        conds.append(col >= datetime.combine(start, datetime.min.time()))
    if end:
        conds.append(col < datetime.combine(end + timedelta(days=1), datetime.min.time()))
    return conds


def _counts(model, col, ids):
    if not ids:
        return {}
    return dict(db.session.query(col, func.count()).filter(col.in_(ids)).group_by(col).all())


# ------------------------------------------------------------------------------------------------- builders
def _my_applications(user, start, end):
    q = (db.session.query(ApplicationTracker, Opportunity, OpportunityCategory)
         .join(Opportunity, Opportunity.id == ApplicationTracker.opportunity_id)
         .join(OpportunityCategory, OpportunityCategory.id == Opportunity.category_id)
         .filter(ApplicationTracker.user_id == user.id, *_range(ApplicationTracker.created_at, start, end))
         .order_by(ApplicationTracker.id))
    cols = ["tracker_id", "opportunity_id", "title", "provider", "category", "status_self_reported", "applied_on",
            "personal_deadline", "opportunity_deadline", "notes", "created_at_utc", "updated_at_utc"]
    return cols, [(t.id, o.id, o.title, o.provider_name, c.name, t.status, t.applied_on, t.personal_deadline,
                   o.deadline, t.notes, t.created_at, t.updated_at) for t, o, c in q.limit(MAX_ROWS + 1)]


def _my_saved(user, start, end):
    q = (db.session.query(SavedOpportunity, Opportunity, OpportunityCategory)
         .join(Opportunity, Opportunity.id == SavedOpportunity.opportunity_id)
         .join(OpportunityCategory, OpportunityCategory.id == Opportunity.category_id)
         .filter(SavedOpportunity.user_id == user.id, Opportunity.deleted_at.is_(None),
                 *_range(SavedOpportunity.created_at, start, end)).order_by(SavedOpportunity.id))
    cols = ["opportunity_id", "title", "provider", "category", "deadline", "status", "saved_at_utc"]
    return cols, [(o.id, o.title, o.provider_name, c.name, o.deadline, o.status, s.created_at) for s, o, c in q.limit(MAX_ROWS + 1)]


def _opportunities(user, start, end):
    cond = scope_clause(user)
    q = (db.session.query(Opportunity, OpportunityCategory)
         .join(OpportunityCategory, OpportunityCategory.id == Opportunity.category_id)
         .filter(Opportunity.deleted_at.is_(None), *_range(Opportunity.created_at, start, end)).order_by(Opportunity.id))
    if cond is not None:
        q = q.filter(cond)
    rows = q.limit(MAX_ROWS + 1).all()
    ids = [o.id for o, _ in rows]
    saves = _counts(SavedOpportunity, SavedOpportunity.opportunity_id, ids)
    tracked = _counts(ApplicationTracker, ApplicationTracker.opportunity_id, ids)
    cols = ["id", "title", "category", "provider", "status", "verification_status", "deadline", "created_at_utc",
            "published_at_utc", "saved_by_students", "tracked_by_students"]
    return cols, [(o.id, o.title, c.name, o.provider_name, o.status, o.verification_status, o.deadline, o.created_at,
                   o.published_at, saves.get(o.id, 0), tracked.get(o.id, 0)) for o, c in rows]


def _review_history_query(user, start, end):
    cond = scope_clause(user)
    q = (db.session.query(OpportunityReviewHistory, Opportunity, User)
         .join(Opportunity, Opportunity.id == OpportunityReviewHistory.opportunity_id)
         .outerjoin(User, User.id == OpportunityReviewHistory.reviewer_id)
         .filter(*_range(OpportunityReviewHistory.created_at, start, end)))
    if cond is not None:
        q = q.filter(cond)
    if user.role_name == "reviewer":
        q = q.filter(OpportunityReviewHistory.reviewer_id == user.id)  # a reviewer sees their own actions, not colleagues'
    return q


def _review_history(user, start, end):
    q = _review_history_query(user, start, end).order_by(OpportunityReviewHistory.id)
    cols = ["opportunity_id", "title", "action", "from_status", "to_status", "actor", "note", "at_utc"]
    return cols, [(o.id, o.title, h.action, h.from_status, h.to_status, u.full_name if u else "", h.note, h.created_at)
                  for h, o, u in q.limit(MAX_ROWS + 1)]


def _reviewer_workload(user, start, end):
    sub = _review_history_query(user, start, end).subquery()
    h = sub.c
    q = (db.session.query(h.reviewer_id, func.count(), func.max(h.created_at),
                          *[func.sum(db.case((h.action == a, 1), else_=0)) for a in ("start_review", "verify", "approve", "reject", "publish")])
         .group_by(h.reviewer_id))
    names = {u.id: u.full_name for u in User.query.filter(User.id.in_([r[0] for r in q.all() if r[0]] or [0]))}
    cols = ["staff_member", "actions_total", "reviews_started", "verified", "approved", "rejected", "published", "last_action_utc"]
    rows = [(names.get(r[0], "(removed user)"), r[1], int(r[3] or 0), int(r[4] or 0), int(r[5] or 0), int(r[6] or 0),
             int(r[7] or 0), r[2]) for r in q.all()]
    return cols, sorted(rows, key=lambda r: (-r[1], r[0]))


def _student_engagement(user, start, end):
    uni_filter = [] if user.role_name == "super_admin" else [StudentProfile.university_id == user.university_id]
    active = [User.status == "active", User.deleted_at.is_(None)]
    key = (StudentProfile.university_id, StudentProfile.department_id, StudentProfile.degree_level)
    base = (db.session.query(*key, func.count(StudentProfile.id)).join(User, User.id == StudentProfile.user_id)
            .filter(*uni_filter, *active, *_range(User.created_at, start, end)).group_by(*key))
    students = {k[:3]: k[3] for k in base.all()}

    def agg(model, extra=()):
        q = (db.session.query(*key, func.count()).select_from(model)
             .join(StudentProfile, StudentProfile.user_id == model.user_id)
             .join(User, User.id == StudentProfile.user_id).filter(*uni_filter, *active, *extra).group_by(*key))
        return {r[:3]: r[3] for r in q.all()}
    saves = agg(SavedOpportunity, _range(SavedOpportunity.created_at, start, end))
    tracked = agg(ApplicationTracker, _range(ApplicationTracker.created_at, start, end))
    applied = agg(ApplicationTracker, [ApplicationTracker.status.in_(["applied", "under_review", "accepted", "rejected"]),
                                       *_range(ApplicationTracker.created_at, start, end)])
    chats = agg(AIConversation, _range(AIConversation.created_at, start, end))
    unis = {u.id: u.short_name or u.name for u in University.query.all()}
    depts = {d.id: d.name for d in Department.query.all()}
    cols = ["university", "department", "degree_level", "students", "saved_opportunities", "tracked_applications",
            "self_reported_applied_or_later", "assistant_conversations"]
    rows = [(unis.get(k[0], k[0]), depts.get(k[1], k[1]), k[2], n, saves.get(k, 0), tracked.get(k, 0), applied.get(k, 0),
             chats.get(k, 0)) for k, n in students.items()]
    return cols, sorted(rows, key=lambda r: (str(r[0]), str(r[1]), str(r[2])))


def _organizations(user, start, end):
    orgs = (Organization.query.filter(Organization.deleted_at.is_(None), *_range(Organization.created_at, start, end))
            .order_by(Organization.name).limit(MAX_ROWS + 1).all())
    counts = _counts(Opportunity, Opportunity.organization_id, [o.id for o in orgs])
    pubs = dict(db.session.query(Opportunity.organization_id, func.count()).filter(
        Opportunity.organization_id.in_([o.id for o in orgs] or [0]), Opportunity.status == "published",
        Opportunity.deleted_at.is_(None)).group_by(Opportunity.organization_id).all())
    cols = ["id", "name", "type", "country", "city", "contact_email", "verification_status", "account_status",
            "opportunities", "published", "created_at_utc"]
    return cols, [(o.id, o.name, o.org_type, o.country, o.city, o.contact_email, o.verification_status, o.status,
                   counts.get(o.id, 0), pubs.get(o.id, 0), o.created_at) for o in orgs]


def _platform_summary(user, start, end):
    rows = [("generated_on", today().isoformat())]
    rows += [(f"opportunities_{s}", n) for s, n in db.session.query(Opportunity.status, func.count()).filter(
        Opportunity.deleted_at.is_(None), *_range(Opportunity.created_at, start, end)).group_by(Opportunity.status).order_by(Opportunity.status)]
    rows += [(f"published_in_{n}", c) for n, c in db.session.query(OpportunityCategory.name, func.count()).join(
        Opportunity, Opportunity.category_id == OpportunityCategory.id).filter(Opportunity.status == "published", Opportunity.deleted_at.is_(None))
        .group_by(OpportunityCategory.name).order_by(OpportunityCategory.name)]
    from ..models import Role
    rows += [(f"users_{r}", n) for r, n in db.session.query(Role.name, func.count(User.id)).join(User, User.role_id == Role.id)
             .filter(User.deleted_at.is_(None)).group_by(Role.name).order_by(Role.name)]
    rows += [(f"organizations_{s}", n) for s, n in db.session.query(Organization.verification_status, func.count()).filter(
        Organization.deleted_at.is_(None)).group_by(Organization.verification_status).order_by(Organization.verification_status)]
    rows += [("saved_opportunities", SavedOpportunity.query.count()), ("tracked_applications", ApplicationTracker.query.count()),
             ("assistant_conversations", AIConversation.query.count())]
    return ["metric", "value"], rows


REPORTS = {r.key: r for r in (
    Report("my-applications", "My tracked applications", "Your own application tracker. Statuses are self-reported: EduPath does not submit applications.",
           ("student",), "tracked on", _my_applications),
    Report("my-saved", "My saved opportunities", "Opportunities you bookmarked.", ("student",), "saved on", _my_saved),
    Report("opportunities", "Opportunities", "Opportunities in your scope with status, deadline and aggregate save / tracking counts (never who).",
           ("organization", "reviewer", "university_admin", "super_admin"), "created on", _opportunities),
    Report("review-history", "Review history", "Every review action (start, verify, approve, reject, publish) with notes, in your scope.",
           ("reviewer", "university_admin", "super_admin"), "action date", _review_history),
    Report("reviewer-workload", "Reviewer workload", "Review actions per staff member in your scope (reviewers see only their own row).",
           ("reviewer", "university_admin", "super_admin"), "action date", _reviewer_workload),
    Report("student-engagement", "Student engagement", "Aggregate saves, tracked applications and assistant use per department and degree level. No personal data.",
           ("university_admin", "super_admin"), "activity date", _student_engagement),
    Report("organizations", "Organizations", "All organizations with verification status and opportunity counts.", ("super_admin",), "registered on", _organizations),
    Report("platform-summary", "Platform summary", "Platform-wide counts by status, category, role and verification.", ("super_admin",), "created on", _platform_summary),
)}


def available(user):
    return [r for r in REPORTS.values() if user.role_name in r.roles]


def parse_date(value, name):
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ReportError(f"{name} must be a date in YYYY-MM-DD form.")


def run(user, key, start=None, end=None):
    """Return (report, columns, rows, truncated). Raises KeyError for unknown/forbidden keys (callers answer 404/403)."""
    rep = REPORTS[key]
    if user.role_name not in rep.roles:
        raise PermissionError(key)
    if start and end and start > end:
        raise ReportError("from must not be after to.")
    cols, rows = rep.build(user, start, end)
    rows = list(rows)
    truncated = len(rows) > MAX_ROWS
    return rep, cols, rows[:MAX_ROWS], truncated


# ------------------------------------------------------------------------------------------------- serialisation
def safe_text(v):
    """CSV-safe cell: neutralise spreadsheet formulas in text."""
    if isinstance(v, str) and v.startswith(_FORMULA_PREFIXES):
        return "'" + v
    return v


def to_csv(cols, rows) -> bytes:
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow([safe_text(c) for c in cols])
    for r in rows:
        w.writerow(["" if v is None else safe_text(_iso(v)) for v in r])
    return b"\xef\xbb\xbf" + buf.getvalue().encode("utf-8")  # BOM so Excel reads Urdu/UTF-8 correctly


def to_xlsx(cols, rows, title) -> bytes:
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Font
    wb = Workbook(write_only=True)
    ws = wb.create_sheet(title=title[:31] or "Report")
    bold = Font(bold=True)
    head = []
    for c in cols:
        cell = WriteOnlyCell(ws, value=str(c))
        cell.font, cell.data_type = bold, "s"
        head.append(cell)
    ws.append(head)
    for r in rows:
        out = []
        for v in r:
            v = _iso(v) if isinstance(v, datetime) else v
            cell = WriteOnlyCell(ws, value=v)
            if isinstance(v, str):
                cell.data_type = "s"  # always a string, never a formula, whatever it starts with
            out.append(cell)
        ws.append(out)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
