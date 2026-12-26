"""Notifications: creation, the notification centre (list / unread / read), preferences, reminders, e-mail.

Design rules (all covered by tests):
* **Idempotent creation.** ``(user_id, dedupe_key)`` is unique in the database; ``notify`` also pre-checks and, if two
  workers race, absorbs the unique-violation inside a SAVEPOINT so one failure never aborts the caller's transaction.
* **Ownership.** Every read/update is filtered by ``user_id``; someone else's id behaves exactly like a missing id.
* **Preferences gate creation.** A switched-off category creates no row at all (nothing to leak, nothing to e-mail).
* **Reminder jobs are safe to re-run**: keys encode the event (opportunity + reminder window), never the run time.
  A missed day is caught up (the 7-day reminder sent on day 6 says "in 6 days"), and nothing is ever sent twice.
* **Honest wording about applications.** Tracker notifications only report what the student recorded; no message
  claims an application was submitted, received or decided by an organization (see ``notification_messages``).
* **Only for what the user can reach**: reminders consider public (published + verified, undeleted) opportunities whose
  deadline has not passed, evaluated on the application calendar (``APP_TIMEZONE``).
"""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Optional

from flask import current_app
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models import (ApplicationTracker, AuditLog, Notification, NotificationPreference, Opportunity, Organization,
                      Role, SavedOpportunity, StudentProfile, User)
from ..models.base import ApplicationStatus as AS, Status, utcnow
from . import notification_messages as msg
from .mailer import send_email
from .opportunities import is_public, make_engine, today
from .recommendations import engine_inputs, skill_flags_for

log = logging.getLogger(__name__)

DEFAULT_REMINDER_DAYS = (7, 3, 1)
MAX_REMINDER_DAYS, MAX_WINDOWS = 30, 5
APPLIED_OR_LATER = (AS.APPLIED, AS.UNDER_REVIEW, AS.ACCEPTED, AS.REJECTED)
NOT_YET_APPLIED = (AS.INTERESTED, AS.PLANNING)
EMAIL_MAX_AGE = timedelta(days=3)  # never mail old history


class NotificationError(Exception):
    def __init__(self, message, status=400, code="bad_request"):
        super().__init__(message)
        self.message, self.status, self.code = message, status, code


# ======================================================================================== preferences
def parse_days(csv: str | None) -> list[int]:
    try:
        days = sorted({int(x) for x in (csv or "").split(",") if x.strip()}, reverse=True)
    except ValueError:
        days = []
    return [d for d in days if 1 <= d <= MAX_REMINDER_DAYS] or list(DEFAULT_REMINDER_DAYS)


def _pref_row(user_id: int) -> Optional[NotificationPreference]:
    return db.session.get(NotificationPreference, user_id)


def get_preferences(user) -> dict:
    row = _pref_row(user.id)
    out = {c: (getattr(row, c) if row else True) for c in msg.CATEGORIES}
    out["reminder_days"] = parse_days(row.reminder_days if row else None)
    out["email_notifications"] = bool(user.email_notifications)
    return out


def update_preferences(user, fields: dict) -> dict:
    row = _pref_row(user.id)
    if row is None:
        row = NotificationPreference(user_id=user.id)
        db.session.add(row)
    for c in msg.CATEGORIES:
        if c in fields:
            setattr(row, c, bool(fields[c]))
    if "reminder_days" in fields:
        row.reminder_days = ",".join(str(d) for d in sorted(set(fields["reminder_days"]), reverse=True))
    if "email_notifications" in fields:
        user.email_notifications = bool(fields["email_notifications"])
    row.updated_at = utcnow()
    db.session.flush()
    return get_preferences(user)


def _category_enabled(user_id: int, category: str) -> bool:
    row = _pref_row(user_id)
    return True if row is None else bool(getattr(row, category))


# ======================================================================================== creation
def _recipient_ok(user_id: int) -> bool:
    # scalar columns only: loading the whole User drags in its role and permissions (the identity map is weak, so
    # that was re-fetched for every notification the reminder job created)
    row = db.session.query(User.status, User.deleted_at).filter(User.id == user_id).first()
    return row is not None and row.deleted_at is None and row.status == Status.ACTIVE


def notify(user_id: int, key: str, params: dict | None = None, *, opportunity_id: int | None = None,
           dedupe_key: str | None = None) -> Optional[Notification]:
    """Create one notification, or return ``None`` if it is a duplicate, switched off by the user's preferences, or the
    recipient is inactive. The caller owns the transaction (commit/rollback)."""
    type_, category = msg.META[key]
    if not _recipient_ok(user_id) or not _category_enabled(user_id, category):
        return None
    dedupe = (dedupe_key or f"{key}:{opportunity_id}")[:120]
    if _exists(user_id, dedupe):
        return None
    title, body = msg.render(key, params, "en")
    n = Notification(user_id=user_id, type=type_, category=category, title=title[:200], body=body, message_key=key,
                     params=params or {}, opportunity_id=opportunity_id, dedupe_key=dedupe)
    try:
        with db.session.begin_nested():  # SAVEPOINT: a lost race must not poison the surrounding transaction
            db.session.add(n)
            db.session.flush()
    except IntegrityError:
        return None
    return n


def _exists(user_id: int, dedupe_key: str) -> bool:
    return db.session.query(Notification.id).filter_by(user_id=user_id, dedupe_key=dedupe_key).first() is not None


# ======================================================================================== the notification centre
def to_api(n: Notification, lang: str, available: dict | None = None) -> dict:
    if n.message_key and n.message_key in msg.CATALOG:
        title, body = msg.render(n.message_key, n.params, lang)
    else:  # legacy rows keep the text they were created with
        title, body = n.title, n.body
    d = {"id": n.id, "type": n.type, "category": n.category, "title": title, "body": body, "language": lang,
         "opportunity_id": n.opportunity_id, "is_read": n.is_read,
         "read_at": n.read_at.isoformat() if n.read_at else None, "created_at": n.created_at.isoformat()}
    if n.opportunity_id is not None and available is not None:
        d["opportunity_available"] = available.get(n.opportunity_id, False)
    return d


def unread_count(user) -> int:
    return Notification.query.filter_by(user_id=user.id, is_read=False).count()


def list_for(user, *, page=1, per_page=20, unread=None, category=None, lang=None):
    lang = lang or user.preferred_language or "en"
    q = Notification.query.filter_by(user_id=user.id)
    if unread is True:
        q = q.filter_by(is_read=False)
    elif unread is False:
        q = q.filter_by(is_read=True)
    if category:
        q = q.filter_by(category=category)
    total = q.count()
    rows = (q.order_by(Notification.created_at.desc(), Notification.id.desc())
            .offset((page - 1) * per_page).limit(per_page).all())
    ids = {n.opportunity_id for n in rows if n.opportunity_id}
    available = {o.id: is_public(o) for o in Opportunity.query.filter(Opportunity.id.in_(ids)).all()} if ids else {}
    meta = {"page": page, "per_page": per_page, "total": total, "pages": max(1, -(-total // per_page)),
            "unread_count": unread_count(user), "language": lang}
    return [to_api(n, lang, available) for n in rows], meta


def mark_read(user, notification_id: int, lang=None) -> dict:
    n = Notification.query.filter_by(id=notification_id, user_id=user.id).first()
    if n is None:
        raise NotificationError("Notification not found.", 404, "not_found")
    if not n.is_read:  # idempotent: read_at keeps the first time
        n.is_read, n.read_at = True, utcnow()
        db.session.commit()
    return to_api(n, lang or user.preferred_language or "en")


def mark_all_read(user, category: str | None = None) -> int:
    q = update(Notification).where(Notification.user_id == user.id, Notification.is_read.is_(False))
    if category:
        q = q.where(Notification.category == category)
    res = db.session.execute(q.values(is_read=True, read_at=utcnow()))
    db.session.commit()
    return res.rowcount or 0


# ======================================================================================== workflow notifications
_ORG_ACTIONS = {"approve": "opportunity_approved", "reject": "opportunity_rejected", "publish": "opportunity_published"}
_STAFF_ACTIONS = {"verify": "opportunity_verified", **_ORG_ACTIONS}


def notify_opportunity_review(opp: Opportunity, action: str, history_id: int, note: str | None, actor_id: int | None):
    """Tell the people who own an opportunity what a reviewer did.

    * The organization's owner hears about approval, rejection and publication (``verify`` is an internal step that
      approval follows; a separate message would be noise).
    * A *staff* creator (university admin/reviewer) additionally hears about verification.
    * Nobody is notified about their own action, and nobody twice.
    """
    owner_id = None
    if opp.organization_id:
        org = db.session.get(Organization, opp.organization_id)
        owner_id = org.owner_user_id if org else None
    recipients: dict[int, str] = {}
    if owner_id and action in _ORG_ACTIONS:
        recipients[owner_id] = _ORG_ACTIONS[action]
    if opp.created_by and opp.created_by != owner_id and action in _STAFF_ACTIONS:
        recipients[opp.created_by] = _STAFF_ACTIONS[action]
    for uid, key in recipients.items():
        if uid == actor_id:
            continue
        notify(uid, key, {"opportunity": opp.title, "note": note or ""}, opportunity_id=opp.id,
               dedupe_key=f"opp-{opp.id}-{action}-{history_id}")


def notify_opportunity_unavailable(opp: Opportunity, history_id: int):
    """A public opportunity was archived: tell students who saved or tracked it (their own record is kept)."""
    users = {r[0] for r in db.session.query(SavedOpportunity.user_id).filter_by(opportunity_id=opp.id)}
    users |= {r[0] for r in db.session.query(ApplicationTracker.user_id).filter_by(opportunity_id=opp.id)}
    for uid in sorted(users):
        notify(uid, "opportunity_unavailable", {"opportunity": opp.title}, opportunity_id=opp.id,
               dedupe_key=f"unavailable:{opp.id}:{history_id}")


def notify_application_status(tracker: ApplicationTracker, history_id: int, title: str):
    notify(tracker.user_id, "application_status", {"opportunity": title, "status": tracker.status},
           opportunity_id=tracker.opportunity_id, dedupe_key=f"app-status:{history_id}")


# ======================================================================================== reminder job
def window_for(days_left: int, windows: list[int]) -> Optional[int]:
    """Smallest configured window that covers ``days_left`` (0 = closes today); ``None`` if it is too far away.

    windows [7,3,1]: 9 -> None, 7 -> 7, 6 -> 7 (missed day, caught up), 3 -> 3, 2 -> 3, 1 -> 1, 0 -> 1.
    """
    if days_left < 0:
        return None
    fits = [w for w in windows if w >= days_left]
    return min(fits) if fits else None


def _active_students_q():
    return (db.session.query(User.id).join(Role, User.role_id == Role.id)
            .filter(Role.name == "student", User.status == Status.ACTIVE, User.deleted_at.is_(None)))


def _public_open(on):
    return (Opportunity.deleted_at.is_(None), Opportunity.status == "published",
            Opportunity.publication_status == "published", Opportunity.verification_status == "verified",
            db.or_(Opportunity.deadline.is_(None), Opportunity.deadline >= on))


def send_deadline_reminders(on=None) -> dict:
    """Create deadline reminders for ``on`` (default: today in ``APP_TIMEZONE``). Safe to run any number of times.

    1. tracked, not yet applied -> ``deadline_tracked``;  2. saved -> ``deadline_saved``;
    3. the student's own ``personal_deadline`` -> ``personal_deadline``;
    4. closing-soon opportunities the student is **Eligible** for and that match well -> ``deadline_recommended``.
    A student who has recorded 'applied' (or later) for an opportunity gets no deadline reminder for it.
    The caller commits.
    """
    on = on or today()
    stats = {"date": on.isoformat(), "created": 0, "by_key": {}}
    student_ids = {r[0] for r in _active_students_q().all()}
    prefs: dict[int, tuple[bool, list[int]]] = {}

    def pref(uid):
        if uid not in prefs:
            row = _pref_row(uid)
            prefs[uid] = (True if row is None else row.deadline_reminders,
                          parse_days(row.reminder_days if row else None))
        return prefs[uid]

    def send(uid, key, params, opp_id, dedupe):
        n = notify(uid, key, params, opportunity_id=opp_id, dedupe_key=dedupe)
        if n is not None:
            stats["created"] += 1
            stats["by_key"][key] = stats["by_key"].get(key, 0) + 1

    horizon = on + timedelta(days=MAX_REMINDER_DAYS)
    closing = {o.id: o for o in Opportunity.query.filter(
        *_public_open(on), Opportunity.deadline.isnot(None), Opportunity.deadline <= horizon).all()}

    trackers = ApplicationTracker.query.filter(ApplicationTracker.user_id.in_(student_ids or {0})).all()
    applied = {(t.user_id, t.opportunity_id) for t in trackers if t.status in APPLIED_OR_LATER}
    done: set[tuple[int, int]] = set()

    def opp_reminder(uid, opp, key):
        enabled, windows = pref(uid)
        if not enabled or (uid, opp.id) in applied or (uid, opp.id) in done:
            return
        days_left = (opp.deadline - on).days
        w = window_for(days_left, windows)
        if w is None:
            return
        done.add((uid, opp.id))
        send(uid, key, {"opportunity": opp.title, "days_left": days_left, "deadline": msg.iso(opp.deadline)},
             opp.id, f"deadline:{opp.id}:{w}")

    # 1. tracked but not yet applied
    for t in sorted(trackers, key=lambda t: t.id):
        if t.status in NOT_YET_APPLIED and t.opportunity_id in closing:
            opp_reminder(t.user_id, closing[t.opportunity_id], "deadline_tracked")
    # 2. saved
    for uid, oid in db.session.query(SavedOpportunity.user_id, SavedOpportunity.opportunity_id).order_by(
            SavedOpportunity.id).all():
        if uid in student_ids and oid in closing:
            opp_reminder(uid, closing[oid], "deadline_saved")
    # 3. the student's own deadline (only while they have not applied, and only for an opportunity still open)
    own = [t for t in trackers if t.status in NOT_YET_APPLIED and t.personal_deadline
           and on <= t.personal_deadline <= horizon]
    open_ids = {o.id for o in Opportunity.query.filter(
        Opportunity.id.in_({t.opportunity_id for t in own} or {0}), *_public_open(on)).all()} if own else set()
    titles = {o.id: o.title for o in Opportunity.query.filter(Opportunity.id.in_(open_ids or {0})).all()}
    for t in sorted(own, key=lambda t: t.id):
        enabled, windows = pref(t.user_id)
        if not enabled or t.opportunity_id not in open_ids:
            continue
        days_left = (t.personal_deadline - on).days
        w = window_for(days_left, windows)
        if w is not None:
            send(t.user_id, "personal_deadline", {"opportunity": titles[t.opportunity_id], "days_left": days_left,
                                                  "deadline": msg.iso(t.personal_deadline)},
                 t.opportunity_id, f"personal-deadline:{t.id}:{w}")
    # 4. closing soon and a genuinely good, eligible match
    if closing:
        _recommended_deadline_alerts(on, closing, student_ids, pref, opp_reminder)

    db.session.add(AuditLog(actor_id=None, action="notification.reminders_run", entity_type="notification",
                            detail={"date": stats["date"], "created": stats["created"], "by_key": stats["by_key"]}))
    return stats


def _recommended_deadline_alerts(on, closing, student_ids, pref, opp_reminder):
    min_rel = float(current_app.config.get("REMINDER_MIN_RELEVANCE", 60))
    rows = list(closing.values())
    inputs = engine_inputs(rows, skill_flags_for(rows))
    engine = make_engine()
    profiles = StudentProfile.query.filter(StudentProfile.user_id.in_(student_ids or {0})).all()
    for prof in profiles:
        if not pref(prof.user_id)[0]:
            continue
        res = engine.recommend(prof.to_engine_input(), inputs, top_k=None, include_ineligible=False)
        for r in res["recommendations"]:
            if r.get("eligibility_status") == "Eligible" and (r.get("relevance_score") or 0) >= min_rel:
                opp_reminder(prof.user_id, closing[int(r["opportunity_id"])], "deadline_recommended")


# ======================================================================================== e-mail
def dispatch_pending_emails(limit: int = 200) -> dict:
    """Send e-mail copies of recent notifications to users who opted in (``users.email_notifications``).

    Does nothing (and touches no rows) while mail is not configured. Each row is *claimed* with a conditional UPDATE
    before sending, so two dispatchers never send the same message; a failed send releases the claim for the next run.
    Commits as it goes.
    """
    cfg = current_app.config
    stats = {"sent": 0, "failed": 0, "enabled": bool(cfg.get("MAIL_ENABLED") and cfg.get("MAIL_SERVER"))}
    if not stats["enabled"]:
        return stats
    cutoff = utcnow() - EMAIL_MAX_AGE
    rows = (db.session.query(Notification, User).join(User, Notification.user_id == User.id)
            .filter(Notification.emailed_at.is_(None), Notification.created_at >= cutoff,
                    User.email_notifications.is_(True), User.status == Status.ACTIVE, User.deleted_at.is_(None))
            .order_by(Notification.id).limit(limit).all())
    for n, user in rows:
        claimed = db.session.execute(update(Notification).where(Notification.id == n.id, Notification.emailed_at.is_(None))
                                     .values(emailed_at=utcnow())).rowcount
        db.session.commit()
        if not claimed:
            continue
        lang = user.preferred_language or "en"
        item = to_api(n, lang)
        footer = ("\n\n— EduPath\nYou can change which notifications you receive in your EduPath settings."
                  if lang != "ur" else "\n\n— EduPath\nآپ EduPath کی ترتیبات میں اطلاعات کا انتخاب بدل سکتے ہیں۔")
        if send_email(user.email, item["title"], (item["body"] or "") + footer):
            stats["sent"] += 1
        else:
            stats["failed"] += 1
            db.session.execute(update(Notification).where(Notification.id == n.id).values(emailed_at=None))
            db.session.commit()
    return stats
