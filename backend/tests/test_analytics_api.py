"""Dashboard analytics: role-scoped, computed from the database, aggregated only."""
from datetime import timedelta

import pytest

from app.extensions import db
from app.models import SavedOpportunity, User
from app.services import opportunities as opp_svc

from .conftest import student_payload
from .opp_helpers import add_opp, world  # noqa: F401

URL = "/api/v1/analytics/overview"


def D(n):
    return opp_svc.today() + timedelta(days=n)


@pytest.fixture()
def data(world):
    A, B = world.A, world.B
    add_opp("A open", "internship", owner_university_id=A["uni"], deadline=D(3))
    add_opp("A scholarship", "scholarship", owner_university_id=A["uni"], deadline=D(40))
    add_opp("B only", "scholarship", owner_university_id=B["uni"], deadline=D(5))
    add_opp("A pending", "internship", owner_university_id=A["uni"], status="pending_review")
    add_opp("B pending", "internship", owner_university_id=B["uni"], status="pending_review")
    add_opp("Global", "job", deadline=D(2))
    return world


def test_anonymous_and_students_are_refused(data):
    assert data.anon.get(URL).status_code == 401
    assert data.student.get(URL).status_code == 403


def test_super_admin_sees_everything(data):
    d = data.sa.get(URL).json["data"]
    assert d["opportunities"]["total"] == 6 and d["opportunities"]["published"] == 4
    assert d["opportunities"]["closing_in_7_days"] == 3          # A open, B only, Global
    assert d["review_queue"]["pending_review"] == 2
    assert d["students"]["total"] == 1 and d["users"]["by_role"]["student"] == 1
    assert sum(c["count"] for c in d["opportunities"]["by_category"]) == 4
    assert {"verified", "unverified"} <= set(d["organizations"])


def test_university_admin_only_sees_own_university(data):
    a = data.admin_a.get(URL).json["data"]
    b = data.admin_b.get(URL).json["data"]
    assert a["opportunities"]["total"] == 3 and a["review_queue"]["pending_review"] == 1
    assert b["opportunities"]["total"] == 2 and b["review_queue"]["pending_review"] == 1
    assert a["students"]["total"] == 1 and b["students"]["total"] == 0
    assert "users" not in a and "organizations" not in a


def test_reviewer_gets_queue_numbers_but_no_student_data(data):
    d = data.rev_a.get(URL).json["data"]
    assert d["review_queue"]["pending_review"] == 1 and "students" not in d and "engagement" not in d
    assert "organizations" in d


def test_organization_sees_only_its_own_opportunities(data):
    assert data.org.get(URL).json["data"]["opportunities"]["total"] == 0
    r = data.org.post("/api/v1/opportunities", json={"title": "Mine", "category": "internship", "provider_name": "Verified Labs"})
    assert r.status_code == 201
    d = data.org.get(URL).json["data"]
    assert d["opportunities"]["total"] == 1 and d["organization"]["verification_status"] == "verified" and "students" not in d
    assert data.org2.get(URL).json["data"]["opportunities"]["total"] == 0


def test_engagement_counts_match_the_database_and_are_honest(data):
    o = add_opp("Saved one", "internship", deadline=D(9))
    uid = User.query.filter_by(email="stud@example.com").one().id
    db.session.add(SavedOpportunity(user_id=uid, opportunity_id=o.id))
    db.session.commit()
    assert data.student.post("/api/v1/applications", json={"opportunity_id": o.id, "status": "applied"}).status_code == 201
    data.student.get("/api/v1/recommendations")
    e = data.sa.get(URL).json["data"]["engagement"]
    assert e["saved_total"] == 1 and e["tracked_total"] == 1 and e["tracked_by_status"] == {"applied": 1}
    assert "self-reported" in e["tracker_note"] and len(e["recommendation_requests_14d"]) == 14
    assert sum(x["count"] for x in e["recommendation_requests_14d"]) == 1
    assert e["top_saved"] == [{"opportunity_id": o.id, "title": "Saved one", "saves": 1}]
    assert data.admin_b.get(URL).json["data"]["engagement"]["saved_total"] == 0   # other university's students


def test_numbers_change_when_data_changes(data):
    before = data.sa.get(URL).json["data"]["opportunities"]["total"]
    add_opp("New one", "job")
    assert data.sa.get(URL).json["data"]["opportunities"]["total"] == before + 1


# ---- per-student opportunity state ---------------------------------------------------------------------------------
def test_opportunity_state_reports_saved_and_tracked_and_hides_private(data, app):
    o = add_opp("State test", "internship", deadline=D(9))
    url = f"/api/v1/me/opportunity-state/{o.id}"
    assert data.student.get(url).json["data"] == {"saved": False, "tracker_id": None, "tracker_status": None}
    assert data.student.post("/api/v1/saved", json={"opportunity_id": o.id}).status_code == 201
    t = data.student.post("/api/v1/applications", json={"opportunity_id": o.id, "status": "planning_to_apply"}).json["data"]
    s = data.student.get(url).json["data"]
    assert s == {"saved": True, "tracker_id": t["id"], "tracker_status": "planning_to_apply"}
    other = app.test_client()
    assert other.post("/api/v1/auth/register", json=student_payload(data.A, email="o2@example.com")).status_code == 201
    assert other.get(url).json["data"]["saved"] is False                       # never leaks another student's state
    draft = add_opp("Draft secret", "internship", status="draft")
    assert data.student.get(f"/api/v1/me/opportunity-state/{draft.id}").status_code == 404
    assert data.student.get("/api/v1/me/opportunity-state/99999").status_code == 404
    assert data.sa.get(url).status_code == 403 and data.anon.get(url).status_code == 401


# ---- management list carries the caller's own permitted actions ---------------------------------------------------
def test_manage_list_items_include_only_actions_the_caller_may_take(data):
    o = add_opp("Needs review", "internship", owner_university_id=data.A["uni"], status="pending_review",
                verification_status="unverified")
    rev = {i["id"]: i for i in data.rev_a.get("/api/v1/opportunities/manage?status=pending_review").json["data"]}
    adm = {i["id"]: i for i in data.admin_a.get("/api/v1/opportunities/manage?status=pending_review").json["data"]}
    assert "start_review" in rev[o.id]["allowed_actions"] and "publish" not in rev[o.id]["allowed_actions"]
    assert isinstance(rev[o.id]["can_edit"], bool)
    # the list never offers an action the detail endpoint would refuse
    detail = data.rev_a.get(f"/api/v1/opportunities/{o.id}").json["data"]
    assert rev[o.id]["allowed_actions"] == detail["allowed_actions"] and rev[o.id]["can_edit"] == detail["can_edit"]
    pub = data.anon.get("/api/v1/opportunities?per_page=5").json["data"]
    assert pub and all("allowed_actions" not in i for i in pub)        # public listing is unchanged
