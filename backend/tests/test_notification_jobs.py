"""Phase 12 (part 2): workflow notifications, the reminder job, timezone handling, CLI, e-mail dispatch."""
import re
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

from app.extensions import db
from app.models import (ApplicationTracker, AuditLog, Notification, Opportunity, SavedOpportunity, User)
from app.services import notifications as svc
from app.services import opportunities as opp_svc
from app.services.notifications import window_for

from .conftest import student_payload
from .opp_helpers import act, add_opp, mk, world  # noqa: F401

URDU = re.compile(r"[\u0600-\u06ff]")
N, SAVED, APPS = "/api/v1/notifications", "/api/v1/saved", "/api/v1/applications"
TODAY = opp_svc.today()


def D(days):
    return TODAY + timedelta(days=days)


def uid(email="stud@example.com"):
    return User.query.filter_by(email=email).one().id


def notes(email="stud@example.com", **flt):
    return Notification.query.filter_by(user_id=uid(email), **flt).order_by(Notification.id).all()


def run(on=None):
    stats = svc.send_deadline_reminders(on)
    db.session.commit()
    return stats


def save(client, o):
    assert client.post(SAVED, json={"opportunity_id": o.id}).status_code in (200, 201)


def track(client, o, status="interested", **body):
    r = client.post(APPS, json={"opportunity_id": o.id, "status": status, **body})
    assert r.status_code == 201, r.json
    return r.json["data"]["id"]


@pytest.fixture()
def other(app, world):
    c = app.test_client()
    assert c.post("/api/v1/auth/register", json=student_payload(world.A, email="other@example.com")).status_code == 201
    return c


@pytest.fixture()
def biz_student(app, world):
    """A business student: ineligible for computer-science-only opportunities."""
    c = app.test_client()
    r = c.post("/api/v1/auth/register", json=student_payload(
        world.A, email="biz@example.com", department_id=world.A["biz"], programme_id=world.A["mba"],
        degree_level="masters", semester=2, skills=["Excel"], interests=["Finance"]))
    assert r.status_code == 201, r.json
    return c


# ================================================================================================ window logic
@pytest.mark.parametrize("days_left,windows,expected", [
    (9, [7, 3, 1], None), (8, [7, 3, 1], None), (7, [7, 3, 1], 7), (6, [7, 3, 1], 7), (4, [7, 3, 1], 7),
    (3, [7, 3, 1], 3), (2, [7, 3, 1], 3), (1, [7, 3, 1], 1), (0, [7, 3, 1], 1), (-1, [7, 3, 1], None),
    (5, [2], None), (2, [2], 2), (0, [2], 2), (30, [30], 30), (31, [30], None),
])
def test_window_for(days_left, windows, expected):
    assert window_for(days_left, windows) == expected


# ================================================================================================ workflow notifications
def _publish_by_staff(world, title="Staff Opportunity"):
    oid = mk(world.admin_a, title=title).json["data"]["id"]
    for client, action in ((world.admin_a, "submit"), (world.rev_a, "start_review"), (world.rev_a, "verify"),
                           (world.rev_a, "approve"), (world.sa, "publish")):
        assert act(client, oid, action).status_code == 200, action
    return oid


def test_staff_creator_hears_about_verify_approve_and_publish_from_others(world):
    oid = _publish_by_staff(world)
    got = [(n.type, n.params["opportunity"]) for n in notes("admin_a@example.com")]
    assert got == [("opportunity_verified", "Staff Opportunity"), ("opportunity_approved", "Staff Opportunity"),
                   ("opportunity_published", "Staff Opportunity")]
    assert all(n.opportunity_id == oid for n in notes("admin_a@example.com"))
    assert all(n.category == "review_updates" for n in notes("admin_a@example.com"))


def test_staff_creator_hears_about_rejection_with_the_note_in_both_languages(world):
    oid = mk(world.admin_a, title="Weak Proposal").json["data"]["id"]
    act(world.admin_a, oid, "submit")
    act(world.rev_a, oid, "start_review")
    act(world.rev_a, oid, "reject", "Deadline is not documented")
    n = notes("admin_a@example.com")[-1]
    assert n.type == "opportunity_rejected" and "Deadline is not documented" in n.body
    ur = world.admin_a.get(N + "?lang=ur").json["data"][0]
    assert "Deadline is not documented" in ur["body"] and URDU.search(ur["title"])


def test_nobody_is_notified_about_their_own_action(world):
    oid = mk(world.admin_a, title="Self Run").json["data"]["id"]
    for client, action in ((world.admin_a, "submit"), (world.sa, "start_review"), (world.sa, "verify"),
                           (world.admin_a, "approve"), (world.admin_a, "publish")):
        assert act(client, oid, action).status_code == 200, action
    assert [n.type for n in notes("admin_a@example.com")] == ["opportunity_verified"], \
        "only the super admin's verify step was someone else's action"
    assert Notification.query.filter(Notification.user_id != uid("admin_a@example.com")).count() == 0


def test_organization_owner_still_gets_exactly_approve_reject_publish_not_verify(world):
    ok_id = mk(world.org, title="Org Verified Path").json["data"]["id"]
    for client, action in ((world.org, "submit"), (world.rev_global, "start_review"), (world.rev_global, "verify"),
                           (world.rev_global, "approve"), (world.sa, "publish")):
        act(client, ok_id, action)
    assert [n.type for n in notes("org@example.com")] == ["opportunity_approved", "opportunity_published"]


def test_workflow_notification_preferences_are_respected(world):
    world.admin_a.patch(N + "/preferences", json={"review_updates": False})
    _publish_by_staff(world, "Muted Opportunity")
    assert notes("admin_a@example.com") == []


def test_repeating_a_cycle_notifies_each_time_but_never_twice_for_one_step(world):
    oid = mk(world.admin_a, title="Cycle").json["data"]["id"]
    for _ in range(2):  # reject, (creator resubmits), reject again: two distinct events, two notifications
        act(world.admin_a, oid, "submit")
        act(world.rev_a, oid, "start_review")
        act(world.rev_a, oid, "reject", "Needs work")
    assert [n.type for n in notes("admin_a@example.com")] == ["opportunity_rejected"] * 2
    assert len({n.dedupe_key for n in notes("admin_a@example.com")}) == 2


# ---- withdrawn opportunities tell the people who saved or tracked them -----------------------------------
def _published(world, title="Soon Gone"):
    return db.session.get(Opportunity, _publish_by_staff(world, title))


def test_archiving_a_public_opportunity_notifies_savers_and_trackers_once(world, other, biz_student):
    o = _published(world)
    save(world.student, o)
    track(other, o)
    assert act(world.admin_a, o.id, "archive").status_code == 200
    for email in ("stud@example.com", "other@example.com"):
        got = notes(email)
        assert [n.type for n in got] == ["opportunity_unavailable"] and got[0].params == {"opportunity": "Soon Gone"}
    assert notes("biz@example.com") == [], "someone who neither saved nor tracked it hears nothing"
    assert Notification.query.filter(Notification.type == "opportunity_unavailable").count() == 2


def test_archiving_something_that_was_never_public_notifies_nobody(world):
    o = add_opp("Never Public", "internship", status="approved", verification_status="verified",
                publication_status="unpublished")
    save_row = SavedOpportunity(user_id=uid(), opportunity_id=o.id)
    db.session.add(save_row)
    db.session.commit()
    assert act(world.sa, o.id, "archive").status_code == 200
    assert Notification.query.filter_by(type="opportunity_unavailable").count() == 0


def test_unavailable_notices_respect_the_saved_updates_preference(world):
    o = _published(world)
    save(world.student, o)
    world.student.patch(N + "/preferences", json={"saved_opportunity_updates": False})
    act(world.admin_a, o.id, "archive")
    assert notes() == []


# ================================================================================================ reminders: basics
def test_saved_opportunity_gets_one_reminder_and_reruns_add_nothing(world):
    o = add_opp("Fictional Scholarship", "scholarship", deadline=D(7))
    save(world.student, o)
    first = run(TODAY)
    assert first["created"] == 1 and first["by_key"] == {"deadline_saved": 1}
    for _ in range(3):
        assert run(TODAY)["created"] == 0
    n = notes()
    assert len(n) == 1 and n[0].type == "deadline_reminder" and n[0].category == "deadline_reminders"
    assert n[0].opportunity_id == o.id and n[0].params["days_left"] == 7 and n[0].params["deadline"] == D(7).isoformat()
    assert "closes in 7 days" in n[0].body and "organization's own application link" in n[0].body


def test_walking_through_the_windows_day_by_day(world):
    o = add_opp("Fictional Scholarship", "scholarship", deadline=D(10))
    save(world.student, o)
    created = {}
    for offset in range(0, 12):  # run once per day from today to a day after the deadline
        created[offset] = run(D(offset))["created"]
        run(D(offset))  # and a duplicate run on the same day
    # deadline is day 10: windows open at days_left 7 (offset 3), 3 (offset 7), 1 (offset 9); nothing after it passes
    assert [k for k, v in created.items() if v] == [3, 7, 9]
    assert [n.params["days_left"] for n in notes()] == [7, 3, 1]
    assert len(notes()) == 3


def test_a_missed_day_is_caught_up_with_the_true_days_left(world):
    o = add_opp("Fictional Scholarship", "scholarship", deadline=D(10))
    save(world.student, o)
    run(D(4))  # job did not run on day 3 (7 days left); first run sees 6 days left
    n = notes()
    assert len(n) == 1 and n[0].params["days_left"] == 6 and "in 6 days" in n[0].body
    run(D(4))
    assert len(notes()) == 1
    run(D(5))  # 5 days left is still the 7-day window: no second reminder
    assert len(notes()) == 1


def test_deadline_boundaries(world):
    today_ = add_opp("Closes Today", "internship", deadline=D(0))
    gone = add_opp("Closed Yesterday", "internship", deadline=D(-1))
    far = add_opp("Too Far", "internship", deadline=D(31))
    edge = add_opp("Thirty Days", "internship", deadline=D(30))
    undated = add_opp("No Deadline", "internship", deadline=None)
    for o in (today_, gone, far, edge, undated):
        save(world.student, o)
    run(TODAY)
    got = {n.params["opportunity"]: n.params["days_left"] for n in notes()}
    assert got == {"Closes Today": 0}, "inclusive of today; nothing for yesterday, undated, or beyond the default windows"
    assert "closes today" in notes()[0].body


def test_a_deadline_exactly_on_the_run_date_is_still_open(world):
    o = add_opp("Last Day", "internship", deadline=D(1))
    save(world.student, o)
    run(D(1))
    assert [n.params["days_left"] for n in notes()] == [0]
    run(D(2))
    assert len(notes()) == 1, "once the deadline has passed nothing more is sent"


def test_no_reminders_for_opportunities_the_user_cannot_reach(world):
    cases = {
        "archived": dict(status="archived", publication_status="archived"),
        "draft": dict(status="draft"),
        "unverified": dict(status="approved", verification_status="unverified"),
        "expired": dict(status="expired", publication_status="unpublished"),
    }
    for name, kw in cases.items():
        o = add_opp(f"Case {name}", "internship", deadline=D(2), **kw)
        db.session.add(SavedOpportunity(user_id=uid(), opportunity_id=o.id))
    # looks live (status 'published') but was never verified or publicly published -> must stay invisible.
    # add_opp forces publication_status for 'published', so flip the status field after insertion.
    ghost = add_opp("Live-looking but unverified", "internship", status="approved",
                    verification_status="unverified", deadline=D(2))
    ghost.status = "published"
    db.session.add(SavedOpportunity(user_id=uid(), opportunity_id=ghost.id))
    gone = add_opp("Soft deleted", "internship", deadline=D(2))
    db.session.add(SavedOpportunity(user_id=uid(), opportunity_id=gone.id))
    gone.deleted_at = opp_svc.utcnow()
    db.session.commit()
    assert run(TODAY)["created"] == 0 and notes() == []


def test_a_withdrawn_opportunity_stops_getting_reminders(world):
    o = add_opp("Fictional Scholarship", "scholarship", deadline=D(7))
    save(world.student, o)
    o.status = o.publication_status = "archived"
    db.session.commit()
    assert run(TODAY)["created"] == 0


def test_only_active_students_get_deadline_reminders(world, other):
    o = add_opp("Fictional Scholarship", "scholarship", deadline=D(2))
    save(world.student, o)
    save(other, o)
    User.query.filter_by(email="other@example.com").one().status = "inactive"
    db.session.commit()
    run(TODAY)
    assert len(notes("stud@example.com")) == 1 and notes("other@example.com") == []
    assert Notification.query.filter(Notification.user_id.in_([uid("admin_a@example.com"), uid("org@example.com")])).count() == 0


# ================================================================================================ reminders: tracked / personal
def test_tracked_but_not_applied_gets_a_tracker_flavoured_reminder(world):
    o = add_opp("Fictional Scholarship", "scholarship", deadline=D(3))
    track(world.student, o, "planning_to_apply")
    run(TODAY)
    n = notes()
    assert [x.message_key for x in n] == ["deadline_tracked"] and "have not marked it as applied" in n[0].body


def test_saved_and_tracked_together_produce_one_reminder_not_two(world):
    o = add_opp("Fictional Scholarship", "scholarship", deadline=D(3))
    save(world.student, o)
    track(world.student, o)
    run(TODAY)
    run(TODAY)
    assert [x.message_key for x in notes()] == ["deadline_tracked"]


@pytest.mark.parametrize("status", ["applied", "under_review", "accepted", "rejected"])
def test_nothing_is_sent_once_the_student_records_that_they_applied(world, status):
    o = add_opp("Fictional Scholarship", "scholarship", deadline=D(2))
    save(world.student, o)
    track(world.student, o, status, **({"applied_on": D(-2).isoformat()} if status != "applied" else {}))
    run(TODAY)
    assert notes() == []


def test_moving_to_applied_stops_later_reminders(world):
    o = add_opp("Fictional Scholarship", "scholarship", deadline=D(10))
    tid = track(world.student, o)
    run(D(3))
    assert len(notes()) == 1
    world.student.patch(f"{APPS}/{tid}", json={"status": "applied"})
    before = Notification.query.filter_by(type="deadline_reminder").count()
    run(D(7))
    run(D(9))
    assert Notification.query.filter_by(type="deadline_reminder").count() == before


def test_personal_deadline_reminder(world):
    o = add_opp("Fictional Scholarship", "scholarship", deadline=D(60))
    tid = track(world.student, o, personal_deadline=D(3).isoformat())
    stats = run(TODAY)
    assert stats["by_key"] == {"personal_deadline": 1}
    n = notes()[0]
    assert n.params["deadline"] == D(3).isoformat() and "personal deadline you set" in n.body
    assert n.dedupe_key == f"personal-deadline:{tid}:3"
    assert run(TODAY)["created"] == 0


def test_personal_deadline_is_skipped_when_applied_or_opportunity_withdrawn(world, other):
    a = add_opp("Applied Already", "scholarship", deadline=D(60))
    b = add_opp("Withdrawn Later", "scholarship", deadline=D(60))
    track(world.student, a, "applied", personal_deadline=D(2).isoformat())
    track(other, b, personal_deadline=D(2).isoformat())
    b.status = b.publication_status = "archived"
    db.session.commit()
    assert run(TODAY)["created"] == 0


def test_reminder_preferences_off_and_custom_days(world, other):
    o = add_opp("Fictional Scholarship", "scholarship", deadline=D(5))
    save(world.student, o)
    save(other, o)
    world.student.patch(N + "/preferences", json={"deadline_reminders": False})
    other.patch(N + "/preferences", json={"reminder_days": [2]})
    run(TODAY)
    assert notes("stud@example.com") == [] and notes("other@example.com") == [], "5 days left is outside [2]"
    run(D(3))
    assert notes("stud@example.com") == [] and len(notes("other@example.com")) == 1
    assert notes("other@example.com")[0].dedupe_key == f"deadline:{o.id}:2"


# ================================================================================================ reminders: recommended
def _fit(title="Python Research Internship", deadline=2, **kw):
    return add_opp(title, "internship", provider_name="Example Labs", req=["Python"], depts=[1], levels=["bachelors"],
                   sems=[5], min_cgpa=3.0, deadline=D(deadline), **kw)


def test_eligible_and_relevant_closing_soon_opportunity_is_flagged_without_saving(world, app):
    app.config["REMINDER_MIN_RELEVANCE"] = 0
    o = _fit()
    run(TODAY)
    n = notes()
    assert [x.message_key for x in n] == ["deadline_recommended"] and n[0].opportunity_id == o.id
    assert "check the details and eligibility" in n[0].body
    assert run(TODAY)["created"] == 0


def test_ineligible_students_are_never_told(world, app, biz_student):
    app.config["REMINDER_MIN_RELEVANCE"] = 0
    _fit()
    run(TODAY)
    assert notes("biz@example.com") == [] and len(notes("stud@example.com")) == 1


def test_possibly_eligible_is_not_enough_for_an_alert(world, app):
    app.config["REMINDER_MIN_RELEVANCE"] = 0
    from app.models import StudentProfile
    StudentProfile.query.filter_by(user_id=uid()).one().cgpa = None  # eligibility now unknown, not met
    db.session.commit()
    _fit()
    run(TODAY)
    assert notes() == []


def test_relevance_threshold_is_respected(world, app):
    _fit()
    app.config["REMINDER_MIN_RELEVANCE"] = 101
    assert run(TODAY)["created"] == 0
    app.config["REMINDER_MIN_RELEVANCE"] = 0
    assert run(TODAY)["created"] == 1


def test_default_threshold_alerts_for_a_strong_match(world):
    _fit()
    run(TODAY)
    assert [x.message_key for x in notes()] == ["deadline_recommended"], "a strong, eligible match clears the default 60"


def test_recommended_alert_never_duplicates_a_personal_reminder(world, app):
    app.config["REMINDER_MIN_RELEVANCE"] = 0
    o = _fit()
    save(world.student, o)
    run(TODAY)
    assert [x.message_key for x in notes()] == ["deadline_saved"]


def test_recommended_alert_respects_the_deadline_preference_and_applied_status(world, app):
    app.config["REMINDER_MIN_RELEVANCE"] = 0
    o = _fit()
    track(world.student, o, "applied")
    run(TODAY)
    assert notes() == []
    world.student.patch(N + "/preferences", json={"deadline_reminders": False})
    db.session.query(ApplicationTracker).delete()
    db.session.commit()
    run(TODAY)
    assert notes() == []


def test_staff_and_organizations_never_get_student_reminders(world, app):
    app.config["REMINDER_MIN_RELEVANCE"] = 0
    _fit()
    run(TODAY)
    for email in ("admin_a@example.com", "rev_a@example.com", "org@example.com", "sa@example.com"):
        assert notes(email) == []


# ================================================================================================ timezone
EAST, WEST = "Pacific/Kiritimati", "Pacific/Pago_Pago"  # UTC+14 / UTC-11: at least a calendar day apart


def test_the_job_uses_the_configured_application_calendar(world, app):
    app.config["APP_TIMEZONE"] = WEST
    west_today = opp_svc.today()
    o = add_opp("Edge Of Day", "internship", deadline=west_today)
    save(world.student, o)
    stats = run()  # no explicit date: "today" comes from APP_TIMEZONE
    assert stats["date"] == west_today.isoformat() and len(notes()) == 1 and notes()[0].params["days_left"] == 0
    # same stored deadline, a timezone that is already a day ahead: it has passed there
    db.session.query(Notification).delete()
    db.session.commit()
    app.config["APP_TIMEZONE"] = EAST
    assert opp_svc.today() > west_today
    stats = run()
    assert stats["date"] == opp_svc.today().isoformat() and notes() == []


def test_default_date_matches_the_timezone_exactly(world, app):
    from datetime import datetime
    for zone in ("Asia/Karachi", EAST, WEST):
        app.config["APP_TIMEZONE"] = zone
        assert run()["date"] == datetime.now(ZoneInfo(zone)).date().isoformat()


# ================================================================================================ job hygiene
def test_each_run_is_audited(world):
    run(TODAY)
    run(TODAY)
    rows = AuditLog.query.filter_by(action="notification.reminders_run").all()
    assert len(rows) == 2 and rows[0].actor_id is None and rows[0].detail["date"] == TODAY.isoformat()


def test_job_is_a_no_op_on_an_empty_database_of_opportunities(world):
    assert run(TODAY)["created"] == 0


def test_cli_commands_run_and_are_repeatable(world, app):
    o = add_opp("Fictional Scholarship", "scholarship", deadline=D(2))
    save(world.student, o)
    runner = app.test_cli_runner()
    r = runner.invoke(args=["send-deadline-reminders", "--date", TODAY.isoformat()])
    assert r.exit_code == 0 and "1 new" in r.output, r.output
    r = runner.invoke(args=["send-deadline-reminders", "--date", TODAY.isoformat()])
    assert r.exit_code == 0 and "0 new" in r.output
    assert runner.invoke(args=["send-deadline-reminders", "--date", "not-a-date"]).exit_code != 0
    assert len(notes()) == 1
    r = runner.invoke(args=["send-notification-emails"])
    assert r.exit_code == 0 and "disabled" in r.output


# ================================================================================================ e-mail
@pytest.fixture()
def mail(app, monkeypatch):
    app.config.update(MAIL_ENABLED=True, MAIL_SERVER="smtp.example.invalid")
    sent = []

    def fake(to, subject, body):
        sent.append((to, subject, body))
        return True
    monkeypatch.setattr(svc, "send_email", fake)
    return sent


def _make_note(email="stud@example.com", key="deadline_saved", n=0):
    row = svc.notify(uid(email), key, {"opportunity": f"Fictional {n}", "days_left": 2, "deadline": "2030-01-01"},
                     dedupe_key=f"e-{email}-{n}")
    db.session.commit()
    return row


def test_nothing_is_sent_or_claimed_while_mail_is_not_configured(world):
    row = _make_note()
    stats = svc.dispatch_pending_emails()
    assert stats == {"sent": 0, "failed": 0, "enabled": False}
    db.session.refresh(row)
    assert row.emailed_at is None, "must stay pending so it is sent once mail is configured"


def test_emails_go_to_opted_in_users_once(world, other, mail):
    a = _make_note("stud@example.com")
    _make_note("other@example.com", n=1)
    other.patch(N + "/preferences", json={"email_notifications": False})
    stats = svc.dispatch_pending_emails()
    assert stats["sent"] == 1 and [m[0] for m in mail] == ["stud@example.com"]
    to, subject, body = mail[0]
    assert subject.startswith("Deadline") and "Fictional 0" in subject and "EduPath" in body
    db.session.refresh(a)
    assert a.emailed_at is not None
    assert svc.dispatch_pending_emails()["sent"] == 0 and len(mail) == 1


def test_email_uses_the_users_language(world, mail):
    User.query.filter_by(email="stud@example.com").one().preferred_language = "ur"
    db.session.commit()
    _make_note()
    svc.dispatch_pending_emails()
    assert URDU.search(mail[0][1]) and URDU.search(mail[0][2])


def test_a_failed_send_releases_the_claim_and_is_retried(world, app, monkeypatch):
    app.config.update(MAIL_ENABLED=True, MAIL_SERVER="smtp.example.invalid")
    outcomes = iter([False, True])
    monkeypatch.setattr(svc, "send_email", lambda *a: next(outcomes))
    row = _make_note()
    assert svc.dispatch_pending_emails() == {"sent": 0, "failed": 1, "enabled": True}
    db.session.refresh(row)
    assert row.emailed_at is None
    assert svc.dispatch_pending_emails()["sent"] == 1
    db.session.refresh(row)
    assert row.emailed_at is not None


def test_old_notifications_are_never_mailed(world, mail):
    row = _make_note()
    row.created_at = opp_svc.utcnow() - timedelta(days=4)
    db.session.commit()
    assert svc.dispatch_pending_emails()["sent"] == 0 and mail == []


def test_already_claimed_rows_are_skipped(world, mail):
    row = _make_note()
    row.emailed_at = opp_svc.utcnow()
    db.session.commit()
    assert svc.dispatch_pending_emails()["sent"] == 0


def test_inactive_users_are_not_mailed(world, mail):
    _make_note()
    User.query.filter_by(email="stud@example.com").one().status = "inactive"
    db.session.commit()
    assert svc.dispatch_pending_emails()["sent"] == 0


# ================================================================================================ performance
def _count_queries(fn):
    from sqlalchemy import event
    n = {"q": 0}

    def hook(*_a, **_k):
        n["q"] += 1
    event.listen(db.engine, "before_cursor_execute", hook)
    try:
        fn()
    finally:
        event.remove(db.engine, "before_cursor_execute", hook)
    return n["q"]


def test_reminder_job_query_cost_is_bounded_per_notification_with_no_per_item_loading(world, other):
    """Each created notification costs a small constant number of statements (recipient and preference lookups, duplicate
    check, SAVEPOINT, insert, RELEASE: about 6). Nothing else may scale with the number of saved/tracked items (no N+1 loading of opportunities,
    skills, eligibility rows, users or permissions)."""
    opps = [add_opp(f"Bulk {i:02d}", "scholarship", deadline=D(2)) for i in range(20)]
    created = {}

    def job():
        created["n"] = svc.send_deadline_reminders(TODAY)["created"]
        db.session.rollback()          # measure only; leave nothing behind so both runs do identical work

    for o in opps[:3]:
        save(world.student, o)
    small, n_small = _count_queries(job), created["n"]
    for o in opps[3:]:
        save(world.student, o)
    for o in opps[:12]:
        track(other, o, "planning_to_apply")
    large, n_large = _count_queries(job), created["n"]
    assert n_large > n_small >= 3
    per_item = (large - small) / (n_large - n_small)
    assert per_item <= 7, f"{per_item:.1f} statements per extra notification (expected ~6): {small}->{large}"
