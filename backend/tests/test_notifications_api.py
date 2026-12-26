"""Phase 12 (part 1): notification centre API, preferences, creation rules, wording."""
import re
from datetime import timedelta

import pytest
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import AuditLog, Notification, NotificationPreference, Opportunity, User
from app.services import notification_messages as msg
from app.services import notifications as svc
from app.services import opportunities as opp_svc
from app.services import tracking as tracking_svc

from .conftest import student_payload
from .opp_helpers import add_opp, world  # noqa: F401

N = "/api/v1/notifications"
URDU = re.compile(r"[\u0600-\u06ff]")


def uid(email="stud@example.com"):
    return User.query.filter_by(email=email).one().id


def make(email="stud@example.com", key="deadline_saved", n=1, opp=None, **params):
    """Create ``n`` distinct notifications for a user (committed)."""
    out = []
    for i in range(n):
        p = {"opportunity": params.pop("opportunity", f"Fictional Programme {i}") if i == 0 else f"Fictional Programme {i}",
             "days_left": 3, "deadline": "2030-01-01", **params}
        row = svc.notify(uid(email), key, p, opportunity_id=opp.id if opp else None,
                         dedupe_key=f"t-{email}-{key}-{i}-{Notification.query.count()}")
        assert row is not None
        out.append(row)
    db.session.commit()
    return out


@pytest.fixture()
def other(app, world):
    c = app.test_client()
    assert c.post("/api/v1/auth/register", json=student_payload(world.A, email="other@example.com")).status_code == 201
    return c


# ================================================================================================ access control
CALLS = [("get", N), ("get", N + "/unread-count"), ("post", N + "/read-all"), ("post", N + "/1/read"),
         ("get", N + "/preferences"), ("patch", N + "/preferences")]


@pytest.mark.parametrize("method,path", CALLS)
def test_anonymous_is_refused(world, method, path):
    kw = {"json": {"review_updates": True}} if method == "patch" else ({"json": {}} if method == "post" else {})
    assert getattr(world.anon, method)(path, **kw).status_code == 401


@pytest.mark.parametrize("who", ["student", "admin_a", "rev_a", "org", "sa"])
def test_every_role_has_its_own_notification_centre(world, who):
    c = getattr(world, who)
    assert c.get(N).status_code == 200 and c.get(N + "/unread-count").json["data"] == {"unread": 0}
    assert c.get(N + "/preferences").status_code == 200


def test_a_super_admin_cannot_read_other_peoples_notifications(world):
    make("stud@example.com", n=2)
    assert world.sa.get(N).json["data"] == []
    nid = Notification.query.first().id
    assert world.sa.post(f"{N}/{nid}/read").status_code == 404


# ================================================================================================ listing
def test_list_is_newest_first_paginated_and_reports_unread(world):
    rows = make(n=5)
    r = world.student.get(N + "?per_page=2")
    assert [i["id"] for i in r.json["data"]] == [rows[4].id, rows[3].id]
    assert r.json["meta"] | {} == {"page": 1, "per_page": 2, "total": 5, "pages": 3, "unread_count": 5, "language": "en"}
    assert [i["id"] for i in world.student.get(N + "?per_page=2&page=3").json["data"]] == [rows[0].id]
    assert world.student.get(N + "?page=99").json["data"] == []


def test_list_filters_unread_and_category(world):
    a, b = make(key="deadline_saved", n=1)[0], make(key="opportunity_unavailable", opportunity="Gone Co")[0]
    world.student.post(f"{N}/{a.id}/read")
    ids = lambda qs: [i["id"] for i in world.student.get(N + qs).json["data"]]  # noqa: E731
    assert ids("?unread=true") == [b.id] and ids("?unread=false") == [a.id]
    assert ids("?category=deadline_reminders") == [a.id]
    assert ids("?category=saved_opportunity_updates") == [b.id]
    assert ids("?unread=") == ids("")  # blank filters are ignored


@pytest.mark.parametrize("qs", ["page=0", "per_page=101", "unread=maybe", "category=other", "lang=fr", "x=1"])
def test_list_validation(world, qs):
    assert world.student.get(f"{N}?{qs}").status_code == 422


def test_lists_are_private_per_user(world, other):
    mine, theirs = make("stud@example.com", n=2), make("other@example.com", n=3)
    assert {i["id"] for i in world.student.get(N).json["data"]} == {n.id for n in mine}
    assert {i["id"] for i in other.get(N).json["data"]} == {n.id for n in theirs}
    assert world.student.get(N).json["meta"]["total"] == 2


def test_opportunity_available_flag_follows_the_opportunity(world):
    o = add_opp("Linked Opportunity", "internship")
    make(opp=o)
    assert world.student.get(N).json["data"][0]["opportunity_available"] is True
    o.status = o.publication_status = "archived"
    db.session.commit()
    assert world.student.get(N).json["data"][0]["opportunity_available"] is False


# ================================================================================================ read state
def test_unread_count_and_mark_one_read_is_idempotent(world):
    rows = make(n=3)
    assert world.student.get(N + "/unread-count").json["data"] == {"unread": 3}
    r = world.student.post(f"{N}/{rows[0].id}/read")
    assert r.status_code == 200 and r.json["data"]["is_read"] is True
    first = r.json["data"]["read_at"]
    assert first and world.student.get(N + "/unread-count").json["data"] == {"unread": 2}
    again = world.student.post(f"{N}/{rows[0].id}/read").json["data"]
    assert again["read_at"] == first and world.student.get(N + "/unread-count").json["data"] == {"unread": 2}


def test_cannot_read_someone_elses_notification_and_nothing_changes(world, other):
    theirs = make("other@example.com")[0]
    for c in (world.student, world.admin_a, world.org):
        assert c.post(f"{N}/{theirs.id}/read").status_code == 404
    assert world.student.post(f"{N}/999999/read").json == world.student.post(f"{N}/{theirs.id}/read").json
    db.session.refresh(theirs)
    assert theirs.is_read is False and theirs.read_at is None


def test_read_all_marks_only_my_unread_and_respects_category(world, other):
    make(key="deadline_saved", n=2)
    make(key="opportunity_unavailable", opportunity="Gone Co")
    make("other@example.com", n=2)
    r = world.student.post(N + "/read-all", json={"category": "deadline_reminders"})
    assert r.json["data"] == {"updated": 2, "unread": 1}
    r = world.student.post(N + "/read-all", json={})
    assert r.json["data"] == {"updated": 1, "unread": 0}
    assert world.student.post(N + "/read-all").json["data"]["updated"] == 0
    assert other.get(N + "/unread-count").json["data"] == {"unread": 2}, "someone else's notifications untouched"


@pytest.mark.parametrize("body", [{"category": "nope"}, {"all": True}, {"category": 5}])
def test_read_all_validation(world, body):
    assert world.student.post(N + "/read-all", json=body).status_code == 422


# ================================================================================================ languages
def test_text_is_rendered_in_the_readers_language(world):
    make(opportunity="Fictional Lab Placement")
    en = world.student.get(N).json["data"][0]
    ur = world.student.get(N + "?lang=ur").json["data"][0]
    assert en["language"] == "en" and not URDU.search(en["title"] + en["body"])
    assert ur["language"] == "ur" and URDU.search(ur["title"]) and URDU.search(ur["body"])
    assert "Fictional Lab Placement" in en["title"] and "Fictional Lab Placement" in ur["title"], \
        "opportunity titles are user content and are never translated"
    assert en["title"] != ur["title"]


def test_default_language_is_the_users_preferred_language(world):
    make()
    User.query.filter_by(email="stud@example.com").one().preferred_language = "ur"
    db.session.commit()
    r = world.student.get(N)
    assert r.json["meta"]["language"] == "ur" and URDU.search(r.json["data"][0]["title"])
    assert world.student.get(N + "?lang=en").json["data"][0]["language"] == "en"


def test_legacy_rows_without_a_message_key_still_display(world):
    db.session.add(Notification(user_id=uid(), type="opportunity_approved", category="review_updates",
                                title="Old English title", body="Old body", dedupe_key="legacy-1"))
    db.session.commit()
    d = world.student.get(N + "?lang=ur").json["data"][0]
    assert d["title"] == "Old English title" and d["body"] == "Old body"


def test_catalogue_is_complete_and_consistent_in_both_languages():
    from string import Formatter
    for key, langs in msg.CATALOG.items():
        assert set(langs) == {"en", "ur"}, key
        for part in (0, 1):
            en_fields = {f for _, f, _, _ in Formatter().parse(langs["en"][part]) if f}
            ur_fields = {f for _, f, _, _ in Formatter().parse(langs["ur"][part]) if f}
            assert en_fields == ur_fields, f"{key}: placeholders differ between languages"
        assert URDU.search(langs["ur"][0]) and URDU.search(langs["ur"][1]), key
    assert set(msg.META) == set(msg.CATALOG)


def test_when_phrases_are_localised_and_boundaries_correct():
    assert [msg.when_phrase(d, "en") for d in (0, 1, 2, 7)] == ["today", "tomorrow", "in 2 days", "in 7 days"]
    assert [msg.when_phrase(d, "ur") for d in (0, 1, 2)] == ["آج", "کل", "2 دن میں"]
    assert msg.when_phrase(-3, "en") == "today", "never prints a negative number"


def test_a_missing_template_parameter_never_breaks_rendering():
    title, body = msg.render("deadline_saved", {}, "en")
    assert isinstance(title, str) and isinstance(body, str)
    assert msg.render("deadline_saved", {"opportunity": "X", "days_left": 1}, "xx")[0] == \
        msg.render("deadline_saved", {"opportunity": "X", "days_left": 1}, "en")[0]


# ================================================================================================ honest wording
FORBIDDEN = ("submitted", "was received", "received your", "has accepted", "accepted you", "was accepted by",
             "was rejected by", "approved your application", "your application was")


@pytest.mark.parametrize("key", [k for k in msg.CATALOG if k.startswith(("application_", "deadline_", "personal_"))])
def test_tracker_and_reminder_wording_never_claims_an_external_submission(key):
    for status in msg.STATUS_LABELS:
        for lang in ("en", "ur"):
            title, body = msg.render(key, {"opportunity": "Fictional Programme", "status": status, "days_left": 2,
                                           "deadline": "2030-01-01"}, lang)
            text = (title + " " + body).lower()
            assert not any(w in text for w in FORBIDDEN), (key, status, lang, text)


def test_application_status_notification_states_it_is_the_students_own_record():
    title, body = msg.render("application_status", {"opportunity": "Fictional Programme", "status": "applied"}, "en")
    assert "your own record" in body and "nothing was sent to the organization" in body and "self-reported" in body
    _, body_ur = msg.render("application_status", {"opportunity": "Fictional Programme", "status": "accepted"}, "ur")
    assert "آپ کا اپنا ریکارڈ" in body_ur and "آپ کی اطلاع کے مطابق" in body_ur


# ================================================================================================ creation rules
def test_notify_is_idempotent_per_user_and_key(world):
    p = {"opportunity": "Fictional Programme", "days_left": 2, "deadline": "2030-01-01"}
    a = svc.notify(uid(), "deadline_saved", p, dedupe_key="same")
    b = svc.notify(uid(), "deadline_saved", p, dedupe_key="same")
    c = svc.notify(uid(), "deadline_saved", p, dedupe_key="different")
    db.session.commit()
    assert a is not None and b is None and c is not None and Notification.query.count() == 2


def test_the_same_key_may_exist_for_different_users(world, other):
    p = {"opportunity": "Fictional Programme", "days_left": 2, "deadline": "2030-01-01"}
    assert svc.notify(uid(), "deadline_saved", p, dedupe_key="k") and svc.notify(uid("other@example.com"),
                                                                                  "deadline_saved", p, dedupe_key="k")


def test_losing_a_race_is_absorbed_without_breaking_the_transaction(world, monkeypatch):
    """Two workers pass the pre-check at once: the unique constraint decides, the savepoint absorbs the loss."""
    p = {"opportunity": "Fictional Programme", "days_left": 2, "deadline": "2030-01-01"}
    assert svc.notify(uid(), "deadline_saved", p, dedupe_key="race") is not None
    db.session.commit()
    monkeypatch.setattr(svc, "_exists", lambda *a, **k: False)  # the pre-check "missed" the other worker's row
    sibling = svc.notify(uid(), "deadline_saved", p, dedupe_key="fresh")  # earlier work in the same transaction
    assert svc.notify(uid(), "deadline_saved", p, dedupe_key="race") is None
    db.session.commit()
    assert sorted(n.dedupe_key for n in Notification.query) == ["fresh", "race"] and sibling is not None


def test_the_database_itself_forbids_duplicates(world):
    for _ in range(2):
        db.session.add(Notification(user_id=uid(), type="x", title="t", dedupe_key="dup"))
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_inactive_and_deleted_users_receive_nothing(world, other):
    u = User.query.filter_by(email="other@example.com").one()
    u.status = "inactive"
    db.session.commit()
    assert svc.notify(u.id, "deadline_saved", {"opportunity": "X", "days_left": 1}, dedupe_key="a") is None
    u.status, u.deleted_at = "active", opp_svc.utcnow()
    db.session.commit()
    assert svc.notify(u.id, "deadline_saved", {"opportunity": "X", "days_left": 1}, dedupe_key="b") is None
    assert Notification.query.count() == 0


def test_type_category_and_params_are_stored(world):
    row = svc.notify(uid(), "opportunity_unavailable", {"opportunity": "Gone Co"}, dedupe_key="m")
    db.session.commit()
    assert (row.type, row.category, row.message_key, row.params) == (
        "opportunity_unavailable", "saved_opportunity_updates", "opportunity_unavailable", {"opportunity": "Gone Co"})
    assert row.is_read is False and row.read_at is None and row.emailed_at is None
    assert row.title == "No longer available: Gone Co"  # English rendering kept for legacy consumers


# ================================================================================================ preferences
def test_default_preferences(world):
    assert world.student.get(N + "/preferences").json["data"] == {
        "application_updates": True, "deadline_reminders": True, "saved_opportunity_updates": True,
        "review_updates": True, "reminder_days": [7, 3, 1], "email_notifications": True}


def test_preferences_can_be_changed_partially_and_persist(world):
    r = world.student.patch(N + "/preferences", json={"deadline_reminders": False, "reminder_days": [2, 10, 5]})
    assert r.status_code == 200
    d = world.student.get(N + "/preferences").json["data"]
    assert d["deadline_reminders"] is False and d["application_updates"] is True and d["reminder_days"] == [10, 5, 2]
    assert world.student.patch(N + "/preferences", json={"email_notifications": False}).json["data"][
        "email_notifications"] is False
    assert User.query.filter_by(email="stud@example.com").one().email_notifications is False
    assert NotificationPreference.query.count() == 1, "one row per user"


def test_preference_changes_are_audited_and_isolated(world, other):
    world.student.patch(N + "/preferences", json={"review_updates": False})
    row = AuditLog.query.filter_by(action="notification.preferences").one()
    assert row.actor_id == uid() and row.detail == {"changed": ["review_updates"]}
    assert other.get(N + "/preferences").json["data"]["review_updates"] is True


@pytest.mark.parametrize("body", [{}, {"review_updates": None}, {"deadline_reminders": "sometimes"},
                                  {"reminder_days": []}, {"reminder_days": [0]}, {"reminder_days": [31]},
                                  {"reminder_days": [3, 3]}, {"reminder_days": [1, 2, 3, 4, 5, 6]},
                                  {"reminder_days": ["soon"]}, {"user_id": 2}, {"language": "ur"}])
def test_preference_validation(world, body):
    assert world.student.patch(N + "/preferences", json=body).status_code == 422
    assert NotificationPreference.query.count() == 0


def test_a_switched_off_category_creates_no_row_at_all(world):
    world.student.patch(N + "/preferences", json={"deadline_reminders": False})
    assert svc.notify(uid(), "deadline_saved", {"opportunity": "X", "days_left": 1}, dedupe_key="p") is None
    assert svc.notify(uid(), "application_status", {"opportunity": "X", "status": "applied"}, dedupe_key="q") is not None
    db.session.commit()
    assert [n.category for n in Notification.query] == ["application_updates"]


# ================================================================================================ tracker integration
def _tracked(world, opp, status="interested"):
    r = world.student.post("/api/v1/applications", json={"opportunity_id": opp.id, "status": status})
    assert r.status_code == 201, r.json
    return r.json["data"]["id"]


def test_status_change_notifies_once_in_the_same_transaction(world):
    o = add_opp("Fictional Placement", "internship")
    tid = _tracked(world, o)
    assert Notification.query.count() == 0, "starting to track is not a status change"
    world.student.patch(f"/api/v1/applications/{tid}", json={"status": "planning_to_apply"})
    world.student.patch(f"/api/v1/applications/{tid}", json={"status": "applied"})
    notes = Notification.query.order_by(Notification.id).all()
    assert [n.params["status"] for n in notes] == ["planning_to_apply", "applied"]
    assert all(n.type == "application_status" and n.opportunity_id == o.id for n in notes)
    assert len({n.dedupe_key for n in notes}) == 2
    d = world.student.get(N + "?lang=ur").json["data"][0]
    assert "Fictional Placement" in d["title"] and URDU.search(d["body"]) and "آپ کا اپنا ریکارڈ" in d["body"]


def test_no_notification_for_notes_only_edits_or_an_unchanged_status(world):
    o = add_opp("Fictional Placement", "internship")
    tid = _tracked(world, o)
    world.student.patch(f"/api/v1/applications/{tid}", json={"notes": "just a note"})
    world.student.patch(f"/api/v1/applications/{tid}", json={"status": "interested", "note": "same status"})
    assert Notification.query.count() == 0


def test_tracker_notification_is_atomic_with_the_status_change(world, monkeypatch):
    o = add_opp("Fictional Placement", "internship")
    tid = _tracked(world, o)
    monkeypatch.setattr(svc, "notify_application_status", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    user = User.query.filter_by(email="stud@example.com").one()
    with pytest.raises(RuntimeError):
        tracking_svc.update_tracker(user, tid, {"status": "planning_to_apply"})
    db.session.rollback()
    from app.models import ApplicationTracker
    t = db.session.get(ApplicationTracker, tid)
    assert t.status == "interested" and len(t.history) == 1, "a failed notification must not leave a half-applied change"


def test_application_notifications_respect_the_preference(world):
    world.student.patch(N + "/preferences", json={"application_updates": False})
    o = add_opp("Fictional Placement", "internship")
    tid = _tracked(world, o)
    world.student.patch(f"/api/v1/applications/{tid}", json={"status": "applied"})
    assert Notification.query.count() == 0
    assert world.student.get(f"/api/v1/applications/{tid}").json["data"]["status"] == "applied", "tracking itself unaffected"


# ================================================================================================ performance, limits
def _count(fn):
    n = {"q": 0}
    hook = lambda *a, **k: n.__setitem__("q", n["q"] + 1)  # noqa: E731
    event.listen(db.engine, "before_cursor_execute", hook)
    try:
        fn()
    finally:
        event.remove(db.engine, "before_cursor_execute", hook)
    return n["q"]


def test_list_query_count_does_not_grow_with_the_number_of_notifications(world):
    opps = [add_opp(f"Linked {i:02d}", "internship") for i in range(40)]
    for i in range(3):
        make(opp=opps[i], opportunity=f"Linked {i:02d}")
    fetch = lambda: world.student.get(N + "?per_page=100")  # noqa: E731
    small = _count(fetch)
    for i in range(3, 40):
        row = svc.notify(uid(), "deadline_saved", {"opportunity": f"Linked {i:02d}", "days_left": 2,
                                                   "deadline": "2030-01-01"}, opportunity_id=opps[i].id,
                         dedupe_key=f"bulk-{i}")
        assert row
    db.session.commit()
    large = _count(fetch)
    assert large == small, f"3 notifications -> {small} queries, 40 -> {large}"


@pytest.fixture()
def limited():
    from app.config import TestingConfig as T
    keys = ("RATELIMIT_ENABLED", "RATELIMIT_LOGIN", "RATELIMIT_REGISTER", "RATELIMIT_PASSWORD_RESET",
            "RATELIMIT_TRACKING")
    saved = {k: getattr(T, k) for k in keys}
    T.RATELIMIT_ENABLED = True
    T.RATELIMIT_LOGIN = T.RATELIMIT_REGISTER = T.RATELIMIT_PASSWORD_RESET = "10000 per minute"
    T.RATELIMIT_TRACKING = "3 per minute"
    yield
    for k, v in saved.items():
        setattr(T, k, v)


def test_write_endpoints_are_rate_limited_reads_are_not(limited, world):
    codes = [world.student.post(N + "/read-all", json={}).status_code for _ in range(5)]
    assert codes == [200, 200, 200, 429, 429]
    assert [world.student.get(N).status_code for _ in range(8)] == [200] * 8
    assert world.student.patch(N + "/preferences", json={"review_updates": False}).status_code == 200  # own budget
