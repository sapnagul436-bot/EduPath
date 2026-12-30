"""Concurrency: real simultaneous requests against a real multi-connection database.

SQLite (in-memory, single connection) cannot interleave transactions, so these only run when ``TEST_DATABASE_URL``
points at a server such as MySQL 8. Every race is repeated several rounds so a lost-update bug shows up reliably.
"""
import os
import threading

import pytest

from app.extensions import db
from app.models import (AuditLog, Notification, Opportunity, OpportunityReviewHistory, SavedOpportunity,
                        User)
from app.services.notifications import notify

from .conftest import student_payload
from .opp_helpers import act, add_opp, client_for, mk, world  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"),
                                reason="needs a real multi-connection database: set TEST_DATABASE_URL")
ROUNDS = 6


def race(*calls):
    """Run callables at the same instant on separate threads; return their results in order."""
    barrier, out, errors = threading.Barrier(len(calls)), [None] * len(calls), []

    def runner(i, fn):
        try:
            barrier.wait(10)
            out[i] = fn()
        except Exception as e:  # noqa: BLE001 - surfaced below
            errors.append(e)
    threads = [threading.Thread(target=runner, args=(i, fn)) for i, fn in enumerate(calls)]
    [t.start() for t in threads]
    [t.join(30) for t in threads]
    assert not errors, errors
    return out


def test_simultaneous_saves_create_exactly_one_row(world, app):
    aid = add_opp("Race save", unis=[world.A["uni"]]).id
    c1, c2 = client_for(app, "stud@example.com"), client_for(app, "stud@example.com")
    for _ in range(ROUNDS):
        r1, r2 = race(lambda: c1.post("/api/v1/saved", json={"opportunity_id": aid}),
                      lambda: c2.post("/api/v1/saved", json={"opportunity_id": aid}))
        assert sorted([r1.status_code, r2.status_code]) == [200, 201], (r1.json, r2.json)
        db.session.rollback()  # end the REPEATABLE READ snapshot so we see what other connections committed
        assert SavedOpportunity.query.filter_by(opportunity_id=aid).count() == 1
        assert c1.delete(f"/api/v1/saved/{aid}").status_code == 200


def test_simultaneous_tracking_creates_exactly_one_application(world, app):
    aid = add_opp("Race track", unis=[world.A["uni"]]).id
    c1, c2 = client_for(app, "stud@example.com"), client_for(app, "stud@example.com")
    r1, r2 = race(lambda: c1.post("/api/v1/applications", json={"opportunity_id": aid}),
                  lambda: c2.post("/api/v1/applications", json={"opportunity_id": aid}))
    assert {r1.status_code, r2.status_code} <= {200, 201, 409}, (r1.json, r2.json)
    assert 201 in (r1.status_code, r2.status_code)
    from app.models import ApplicationTracker
    db.session.rollback()  # end the REPEATABLE READ snapshot so we see what other connections committed
    assert ApplicationTracker.query.filter_by(opportunity_id=aid).count() == 1


def test_simultaneous_identical_review_actions_apply_once(world, app):
    """Two reviewers click 'start review' on the same item at the same moment: one wins, one is told it is too late."""
    r1c, r2c = client_for(app, "rev_a@example.com"), client_for(app, "rev_a@example.com")
    for n in range(ROUNDS):
        oid = mk(world.admin_a, title=f"Race review {n}").json["data"]["id"]
        assert act(world.admin_a, oid, "submit").status_code == 200
        a, b = race(lambda: act(r1c, oid, "start_review"), lambda: act(r2c, oid, "start_review"))
        codes = sorted([a.status_code, b.status_code])
        assert codes[0] == 200 and codes[1] in (409, 422), (a.json, b.json)  # never two successes, never a 500
        db.session.rollback()  # end the REPEATABLE READ snapshot so we see what other connections committed
        rows = OpportunityReviewHistory.query.filter_by(opportunity_id=oid, action="start_review").count()
        assert rows == 1, f"{rows} history rows for one transition"
        assert db.session.get(Opportunity, oid).status == "under_review"


def test_simultaneous_publish_and_withdraw_never_publish_unverified(world, app):
    """A publish racing a reject/withdraw must leave a consistent row: published implies verified."""
    rev, adm = client_for(app, "rev_a@example.com"), client_for(app, "admin_a@example.com")
    sa = client_for(app, "sa@example.com")
    for n in range(ROUNDS):
        oid = mk(world.admin_a, title=f"Race publish {n}").json["data"]["id"]
        for who, step in ((adm, "submit"), (rev, "start_review"), (rev, "verify"), (adm, "approve")):
            assert act(who, oid, step).status_code == 200
        race(lambda: act(adm, oid, "publish"), lambda: act(sa, oid, "reject"))
        db.session.rollback()  # end the REPEATABLE READ snapshot so we see what other connections committed
        o = db.session.get(Opportunity, oid)
        if o.publication_status == "published":
            assert o.verification_status == "verified"  # the CHECK constraint plus the service agree
        assert OpportunityReviewHistory.query.filter_by(opportunity_id=oid).count() >= 5


def test_duplicate_notification_is_created_once_under_a_race(world, app):
    uid = User.query.filter_by(email="stud@example.com").one().id
    aid = add_opp("Race notify", unis=[world.A["uni"]]).id

    def fire():
        with app.app_context():
            n = notify(uid, "opportunity_published", {"title": "x"}, opportunity_id=aid, dedupe_key="race-key")
            db.session.commit()
            db.session.remove()
            return n is not None
    results = race(*[fire for _ in range(4)])
    assert any(results)
    db.session.rollback()  # end the REPEATABLE READ snapshot so we see what other connections committed
    assert Notification.query.filter_by(user_id=uid, dedupe_key="race-key").count() == 1


def test_simultaneous_registration_with_same_email(world, app):
    payload = student_payload(world.A, email="twin@example.com")
    c1, c2 = app.test_client(), app.test_client()
    a, b = race(lambda: c1.post("/api/v1/auth/register", json=payload),
                lambda: c2.post("/api/v1/auth/register", json=payload))
    assert sorted([a.status_code, b.status_code]) == [201, 409], (a.json, b.json)
    db.session.rollback()  # end the REPEATABLE READ snapshot so we see what other connections committed
    assert User.query.filter(db.func.lower(User.email) == "twin@example.com").count() == 1
