"""Product-quality phase: recommendations learn from the student's own feedback, saves and tracking."""
from datetime import timedelta

import pytest

from app.models import User
from app.services import opportunities as opp_svc
from app.services.learning import MIN_SIGNALS, dismissed_ids, learned_categories

from .conftest import student_payload
from .opp_helpers import add_opp, world  # noqa: F401

BASE = "/api/v1/recommendations"


def D(days):
    return opp_svc.today() + timedelta(days=days)


@pytest.fixture()
def cat(world):
    A = world.A
    c = {
        "h1": add_opp("Campus Hackathon One", "hackathon", provider_name="Org A", deadline=D(10)),
        "h2": add_opp("Campus Hackathon Two", "hackathon", provider_name="Org B", deadline=D(12)),
        "h3": add_opp("Campus Hackathon Three", "hackathon", provider_name="Org C", deadline=D(14)),
        "s1": add_opp("Open Scholarship", "scholarship", provider_name="Org D", deadline=D(20)),
        "py": add_opp("Python Internship", "internship", provider_name="Org E", req=["Python"], depts=[A["cs"]],
                      deadline=D(9)),
    }
    return {k: v.id for k, v in c.items()}


def items(c, qs=""):
    r = c.get(BASE + ("?" + qs if qs else ""))
    assert r.status_code == 200, r.json
    return r.json["data"], r.json["meta"]


def fb(c, oid, useful):
    r = c.post(f"{BASE}/{oid}/feedback", json={"useful": useful})
    assert r.status_code in (200, 201), r.json


def test_not_useful_items_are_left_out_of_personal_lists_but_stay_searchable(world, cat):
    before, _ = items(world.student, "limit=50")
    assert cat["py"] in [i["opportunity_id"] for i in before]
    fb(world.student, cat["py"], False)
    after, meta = items(world.student, "limit=50")
    assert cat["py"] not in [i["opportunity_id"] for i in after]
    assert meta["dismissed_hidden"] == 1
    listing = world.student.get("/api/v1/opportunities?per_page=100").json["data"]
    assert cat["py"] in [i["id"] for i in listing]  # discovery is not filtered by feedback


def test_changing_feedback_back_to_useful_restores_the_item(world, cat):
    fb(world.student, cat["py"], False)
    fb(world.student, cat["py"], True)
    assert cat["py"] in [i["opportunity_id"] for i in items(world.student, "limit=50")[0]]


def test_dismissal_applies_to_the_student_only(world, cat, app):
    other = app.test_client()
    r = other.post("/api/v1/auth/register", json=student_payload(world.A, email="second@example.com",
                                                                skills=["Python"], interests=["AI"], cgpa=3.2))
    assert r.status_code == 201, r.json
    fb(world.student, cat["py"], False)
    assert cat["py"] not in [i["opportunity_id"] for i in items(world.student, "limit=50")[0]]
    assert cat["py"] in [i["opportunity_id"] for i in items(other, "limit=50")[0]]


def test_deadline_and_latest_modes_are_not_personalised_so_feedback_does_not_hide_items(world, cat):
    fb(world.student, cat["py"], False)
    assert cat["py"] in [i["opportunity_id"] for i in items(world.student, "mode=deadline&limit=50")[0]]


def test_a_category_is_learned_only_after_enough_signals(world, cat):
    uid = User.query.filter_by(email="stud@example.com").one().id
    fb(world.student, cat["h1"], True)
    assert learned_categories(uid) == []  # one signal is noise
    assert MIN_SIGNALS == 2
    world.student.post("/api/v1/saved", json={"opportunity_id": cat["h2"]})
    assert learned_categories(uid) == ["hackathon"]


def test_learned_category_is_reported_and_explained(world, cat):
    fb(world.student, cat["h1"], True)
    world.student.post("/api/v1/saved", json={"opportunity_id": cat["h2"]})
    data, meta = items(world.student, "limit=50")
    assert meta["learned_categories"] == ["hackathon"]
    third = next(i for i in data if i["opportunity_id"] == cat["h3"])
    assert "category you prefer" in third["explanation"]


def test_disliked_opportunities_do_not_teach_their_category(world, cat):
    fb(world.student, cat["h1"], True)
    fb(world.student, cat["h2"], False)
    world.student.post("/api/v1/saved", json={"opportunity_id": cat["h2"]})
    _, meta = items(world.student, "limit=50")
    assert meta["learned_categories"] == []


def test_explicit_preferences_are_kept_and_not_duplicated(world, cat):
    fb(world.student, cat["h1"], True)
    world.student.post("/api/v1/saved", json={"opportunity_id": cat["h2"]})
    _, meta = items(world.student, "limit=50")
    assert meta["learned_categories"].count("hackathon") == 1


def test_response_reports_profile_coverage_and_gaps(world, cat):
    data, _ = items(world.student, "limit=50")
    one = data[0]
    assert 0 < one["profile_coverage"] <= 1
    assert isinstance(one["profile_gaps"], list)
    assert "eligibility_checks" in one


def test_not_eligible_items_are_not_called_recommended(world):
    add_opp("Honours Fellowship", "fellowship", provider_name="Gamma", min_cgpa=3.99, deadline=D(25))
    data, _ = items(world.student, "include_ineligible=true&limit=50")
    bad = [i for i in data if i["eligibility_status"] == "Not Eligible"]
    assert bad and all(not i["explanation"].startswith("Recommended because") for i in bad)
    assert any(c["result"] == "not_met" for c in bad[0]["eligibility_checks"])


def test_learning_helpers_handle_a_student_with_no_activity(world):
    assert dismissed_ids(987654) == set() and learned_categories(987654) == []
