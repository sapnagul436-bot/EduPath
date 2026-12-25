"""Phase 9: /api/v1/recommendations (service + API)."""
from datetime import timedelta

import pytest
from sqlalchemy import event

from app.extensions import db
from app.models import (Opportunity, RecommendationFeedback, RecommendationLog, SavedOpportunity, StudentProfile,
                        User)
from app.services import opportunities as opp_svc
from app.services import recommendations as svc

from .conftest import login, student_payload
from .opp_helpers import add_opp, world  # noqa: F401

BASE = "/api/v1/recommendations"


def D(days):
    return opp_svc.today() + timedelta(days=days)


def get(c, qs=""):
    return c.get(BASE + ("?" + qs if qs else ""))


def ids(r):
    assert r.status_code == 200, r.json
    return [i["opportunity_id"] for i in r.json["data"]]


@pytest.fixture()
def catalog(world):
    """Student (Alpha CS, sem 5, bachelors, CGPA 3.2, Python/SQL, AI) against a varied published catalogue."""
    A = world.A
    c = {}
    c["py"] = add_opp("Python Research Internship", "internship", provider_name="Example Labs", req=["Python"],
                      depts=[A["cs"]], levels=["bachelors"], sems=[5, 6], min_cgpa=3.0, deadline=D(10))
    c["course"] = add_opp("Intro Data Course", "online-course", provider_name="Learn Fictional", req=["SQL"],
                          deadline=D(60))
    c["biz"] = add_opp("Business Case Competition", "competition", provider_name="Beta Foundation",
                       depts=[A["biz"]], deadline=D(20))
    c["elite"] = add_opp("Honours Fellowship", "fellowship", provider_name="Gamma Trust", min_cgpa=3.8, deadline=D(25))
    c["nodl"] = add_opp("Open Mentoring Programme", "internship", provider_name="Delta Org", keywords="ai, mentoring",
                        deadline=None)
    # never recommendable
    add_opp("Hidden draft", status="draft")
    add_opp("Hidden expired", deadline=D(-1))
    add_opp("Hidden archived", status="archived", publication_status="archived")
    add_opp("Hidden unverified", verification_status="unverified", status="approved", publication_status="unpublished")
    return {k: v.id for k, v in c.items()}


# ---- access control --------------------------------------------------------------------------------------------
def test_requires_login(world):
    for path in ("", "/1", "/feedback"):
        assert world.anon.get(BASE + path).status_code == 401
    assert world.anon.post(BASE + "/1/feedback", json={"useful": True}).status_code == 401


@pytest.mark.parametrize("who", ["admin_a", "rev_a", "org", "sa"])
def test_only_students_can_use_recommendations(world, catalog, who):
    c = getattr(world, who)
    assert get(c).status_code == 403
    assert c.get(f"{BASE}/{catalog['py']}").status_code == 403
    assert c.post(f"{BASE}/{catalog['py']}/feedback", json={"useful": True}).status_code == 403


# ---- personalised mode -----------------------------------------------------------------------------------------
def test_personalized_ranks_by_relevance_and_hides_what_must_be_hidden(world, catalog):
    r = get(world.student)
    got = ids(r)
    assert got[0] == catalog["py"], "skill + department + level + semester match ranks first"
    assert set(got) == {catalog["py"], catalog["course"], catalog["nodl"]}
    scores = [i["relevance_score"] for i in r.json["data"]]
    assert scores == sorted(scores, reverse=True)
    assert [i["rank"] for i in r.json["data"]] == [1, 2, 3]
    for item in r.json["data"]:
        assert item["personalised"] is True and item["eligibility_status"] == "Eligible"
        assert item["opportunity"]["title"] and item["opportunity"]["category"]["slug"]
        assert item["explanation"]
    # business-department item and CGPA-3.8 item are excluded and *accounted for*, not silently lost
    assert r.json["meta"]["excluded_reasons"] == {"not_eligible": 2}
    assert r.json["meta"]["candidates"] == 5


def test_include_ineligible_labels_instead_of_hiding(world, catalog):
    r = get(world.student, "include_ineligible=true")
    status = {i["opportunity_id"]: i["eligibility_status"] for i in r.json["data"]}
    assert status[catalog["biz"]] == "Not Eligible" and status[catalog["elite"]] == "Not Eligible"
    assert status[catalog["py"]] == "Eligible"
    elig = [i for i in r.json["data"] if i["eligibility_status"] == "Eligible"]
    assert max(r.json["data"].index(i) for i in elig) < min(
        r.json["data"].index(i) for i in r.json["data"] if i["eligibility_status"] == "Not Eligible"), \
        "eligible items always outrank ineligible ones"


def test_missing_cgpa_is_possibly_eligible_never_silently_ineligible(world, catalog):
    p = StudentProfile.query.join(StudentProfile.user).filter(User.email == "stud@example.com").one()
    p.cgpa = None
    db.session.commit()
    r = get(world.student)
    by = {i["opportunity_id"]: i for i in r.json["data"]}
    assert by[catalog["py"]]["eligibility_status"] == "Possibly Eligible"
    assert "cgpa" in by[catalog["py"]]["missing_info"]
    assert catalog["elite"] in by, "an unknown CGPA must not exclude a CGPA-restricted opportunity"


def test_limit_min_score_and_category_filters(world, catalog):
    assert len(ids(get(world.student, "limit=1"))) == 1
    only_internships = ids(get(world.student, "category=internship"))
    assert set(only_internships) == {catalog["py"], catalog["nodl"]}
    assert ids(get(world.student, "min_score=99")) == []
    assert get(world.student, "category=does-not-exist").status_code == 422


def test_duplicates_are_returned_once(world, catalog):
    add_opp("Python Research Internship", "internship", provider_name="Example Labs", req=["Python"],
            depts=[world.A["cs"]], levels=["bachelors"], sems=[5, 6], min_cgpa=3.0, deadline=D(10))
    got = ids(get(world.student, "limit=50"))
    assert len(got) == len(set(got))
    titles = [i["opportunity"]["title"] for i in get(world.student, "limit=50").json["data"]]
    assert titles.count("Python Research Internship") == 1


def test_urdu_explanations(world, catalog):
    en = get(world.student, "language=en").json["data"][0]["explanation"]
    ur = get(world.student, "language=ur").json["data"][0]["explanation"]
    assert en != ur
    assert any("\u0600" <= ch <= "\u06ff" for ch in ur), "Urdu explanation must use Arabic-script text"
    assert not any("\u0600" <= ch <= "\u06ff" for ch in en)


# ---- other strategies ------------------------------------------------------------------------------------------
def test_latest_mode_is_honest_that_it_is_not_personalised(world, catalog):
    r = get(world.student, "mode=latest")
    assert set(ids(r)) == {catalog[k] for k in ("py", "course", "biz", "elite", "nodl")}
    assert all(i["personalised"] is False and "eligibility_status" not in i for i in r.json["data"])


def test_deadline_mode_is_soonest_first_and_windowed(world, catalog):
    r = get(world.student, "mode=deadline&within_days=30")
    assert ids(r) == [catalog["py"], catalog["biz"], catalog["elite"]]  # +10, +20, +25 days
    assert [i["days_left"] for i in r.json["data"]] == [10, 20, 25]
    assert ids(get(world.student, "mode=deadline&within_days=15")) == [catalog["py"]]


def test_department_mode_only_lists_items_that_name_the_students_department(world, catalog):
    assert ids(get(world.student, "mode=department")) == [catalog["py"]]


def test_cross_disciplinary_excludes_department_targeted_items(world, catalog):
    got = set(ids(get(world.student, "mode=cross_disciplinary")))
    assert catalog["py"] not in got and got <= {catalog["course"], catalog["nodl"]}


def test_saved_mode_needs_saved_items_and_never_returns_them(world, catalog):
    r = get(world.student, "mode=saved")
    assert ids(r) == [] and "Save some opportunities" in r.json["meta"]["note"]
    uid = User.query.filter_by(email="stud@example.com").one().id
    db.session.add(SavedOpportunity(user_id=uid, opportunity_id=catalog["py"]))
    db.session.commit()
    r = get(world.student, "mode=saved")
    assert catalog["py"] not in ids(r)


# ---- validation -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("qs", ["mode=bogus", "limit=0", "limit=51", "limit=abc", "min_score=101", "language=fr",
                                "within_days=0", "unknown=1", "include_ineligible=maybe"])
def test_bad_query_is_rejected(world, catalog, qs):
    r = get(world.student, qs)
    assert r.status_code == 422 and r.json["error"]["code"] == "validation_error"


def test_student_without_profile_gets_a_clear_conflict(world, catalog):
    uid = User.query.filter_by(email="stud@example.com").one().id
    StudentProfile.query.filter_by(user_id=uid).delete()
    db.session.commit()
    r = get(world.student)
    assert r.status_code == 409 and r.json["error"]["code"] == "profile_required"


# ---- logging ----------------------------------------------------------------------------------------------------
def test_every_generation_is_logged_without_personal_text(world, catalog):
    get(world.student, "limit=2")
    row = RecommendationLog.query.one()
    assert row.mode == "personalized" and row.success is True
    assert row.candidates == 5 and row.returned == 2 and row.processing_ms is not None
    assert row.university_id == world.A["uni"]
    assert {r["opportunity_id"] for r in row.results_json} <= set(catalog.values())
    assert set(row.results_json[0]) == {"opportunity_id", "score", "eligibility", "category"}


def test_engine_failure_is_logged_and_does_not_leak_internals(world, catalog, monkeypatch):
    from ai_engine import RecommendationEngine

    def boom(self, *a, **k):
        raise RuntimeError("secret internal detail /srv/app/db.py")
    monkeypatch.setattr(RecommendationEngine, "recommend", boom)
    r = get(world.student)
    assert r.status_code == 503 and r.json["error"]["code"] == "recommendation_unavailable"
    assert "secret" not in r.get_data(as_text=True) and "/srv" not in r.get_data(as_text=True)
    row = RecommendationLog.query.one()
    assert row.success is False and row.error == "RuntimeError" and "secret" not in (row.error or "")


# ---- per-opportunity explanation ------------------------------------------------------------------------------
def test_explain_one_returns_status_reasons_and_explanation(world, catalog):
    r = world.student.get(f"{BASE}/{catalog['py']}")
    d = r.json["data"]
    assert r.status_code == 200 and d["opportunity_id"] == catalog["py"] and d["eligibility_status"] == "Eligible"
    assert d["explanation"] and d["matching_skills"]
    r = world.student.get(f"{BASE}/{catalog['elite']}")
    assert r.json["data"]["eligibility_status"] == "Not Eligible" and r.json["data"]["eligibility_reasons"]


def test_explain_one_hides_non_public_opportunities(world, catalog):
    draft = add_opp("Secret draft", status="draft").id
    assert world.student.get(f"{BASE}/{draft}").status_code == 404
    assert world.student.get(f"{BASE}/999999").status_code == 404


# ---- feedback ---------------------------------------------------------------------------------------------------
def test_feedback_is_stored_once_per_student_and_opportunity(world, catalog):
    url = f"{BASE}/{catalog['py']}/feedback"
    assert world.student.post(url, json={"useful": True, "comment": "  great fit  "}).status_code == 200
    r = world.student.post(url, json={"useful": False})
    assert r.status_code == 200 and r.json["data"] == {"opportunity_id": catalog["py"], "useful": False, "comment": None}
    assert RecommendationFeedback.query.count() == 1
    assert RecommendationFeedback.query.one().useful is False
    mine = world.student.get(BASE + "/feedback").json["data"]
    assert [m["opportunity_id"] for m in mine] == [catalog["py"]]


def test_feedback_validation_and_visibility(world, catalog):
    url = f"{BASE}/{catalog['py']}/feedback"
    for bad in ({}, {"useful": "yes please"}, {"useful": True, "comment": "x" * 501}, {"useful": True, "extra": 1}):
        assert world.student.post(url, json=bad).status_code == 422, bad
    draft = add_opp("Secret draft", status="draft").id
    assert world.student.post(f"{BASE}/{draft}/feedback", json={"useful": True}).status_code == 404
    assert RecommendationFeedback.query.count() == 0


def test_students_cannot_see_each_others_feedback(world, catalog, app):
    world.student.post(f"{BASE}/{catalog['py']}/feedback", json={"useful": True})
    other = app.test_client()
    assert other.post("/api/v1/auth/register",
                      json=student_payload(world.A, email="other@example.com")).status_code == 201
    assert other.get(BASE + "/feedback").json["data"] == []
    other.post(f"{BASE}/{catalog['py']}/feedback", json={"useful": False})
    assert RecommendationFeedback.query.count() == 2
    assert [m["useful"] for m in world.student.get(BASE + "/feedback").json["data"]] == [True]


def test_feedback_is_audited(world, catalog):
    from app.models import AuditLog
    world.student.post(f"{BASE}/{catalog['py']}/feedback", json={"useful": True})
    row = AuditLog.query.filter_by(action="recommendation.feedback").one()
    assert row.entity_id == catalog["py"] and row.detail == {"useful": True}


# ---- performance evidence ---------------------------------------------------------------------------------------
def _count_queries(fn):
    n = {"q": 0}

    def hook(*a, **k):
        n["q"] += 1
    engine = db.engine
    event.listen(engine, "before_cursor_execute", hook)
    try:
        fn()
    finally:
        event.remove(engine, "before_cursor_execute", hook)
    return n["q"]


def test_candidate_pool_query_count_does_not_grow_with_pool_size(world):
    def build_inputs():
        db.session.expire_all()
        rows, flags = svc.candidate_pool()
        return svc._engine_inputs(rows, flags), len(rows)

    for i in range(5):
        add_opp(f"Pool item {i:02d}", "internship", provider_name=f"P{i}", req=["Python", "SQL"], depts=[world.A["cs"]],
                levels=["bachelors"], sems=[5])
    small = _count_queries(build_inputs)
    for i in range(5, 45):
        add_opp(f"Pool item {i:02d}", "internship", provider_name=f"P{i}", req=["Python", "SQL"], depts=[world.A["cs"]],
                levels=["bachelors"], sems=[5])
    large = _count_queries(build_inputs)
    inputs, n = build_inputs()
    assert n == 45 and len(inputs) == 45
    assert large == small, f"query count grew with pool size: 5 items -> {small}, 45 items -> {large}"
    assert large <= 12


def test_bulk_skill_flags_match_the_per_opportunity_lookup(world):
    o = add_opp("Flag check", "internship", req=["Python"], pref=["SQL"])
    rows, flags = svc.candidate_pool()
    got = next(r for r in rows if r.id == o.id)
    assert got.to_engine_input(flags.get(got.id, {}))["required_skills"] == ["Python"]
    assert got.to_engine_input(flags.get(got.id, {}))["preferred_skills"] == ["SQL"]
    assert got.to_engine_input() == got.to_engine_input(flags.get(got.id, {})), "adapter output must not change"


# ---- rate limiting (disabled globally in tests, so enable it explicitly) ---------------------------------------
@pytest.fixture()
def limited():
    """Enable the limiter *before* the app is built (Flask-Limiter creates no storage when disabled).

    Auth endpoints get generous limits so the ``world`` fixture's many logins are not throttled; only
    ``RATELIMIT_RECOMMEND`` is tight. Must be listed before ``world`` in a test's arguments.
    """
    from app.config import TestingConfig as T
    saved = {k: getattr(T, k) for k in ("RATELIMIT_ENABLED", "RATELIMIT_LOGIN", "RATELIMIT_REGISTER",
                                        "RATELIMIT_PASSWORD_RESET", "RATELIMIT_RECOMMEND")}
    T.RATELIMIT_ENABLED = True
    T.RATELIMIT_LOGIN = T.RATELIMIT_REGISTER = T.RATELIMIT_PASSWORD_RESET = "10000 per minute"
    T.RATELIMIT_RECOMMEND = "3 per minute"
    yield
    for k, v in saved.items():
        setattr(T, k, v)


def test_recommendation_endpoints_are_rate_limited(limited, world, catalog):
    codes = [get(world.student).status_code for _ in range(5)]
    assert codes == [200, 200, 200, 429, 429]
    r = get(world.student)
    assert r.status_code == 429 and "Traceback" not in r.get_data(as_text=True)
    # each endpoint has its own budget: the explanation endpoint is still open, then limited independently
    one = f"{BASE}/{catalog['py']}"
    assert [world.student.get(one).status_code for _ in range(4)] == [200, 200, 200, 429]
    # feedback and the read-only feedback list are separate budgets/unlimited respectively
    assert world.student.get(BASE + "/feedback").status_code == 200


def test_rate_limit_does_not_apply_when_disabled(world, catalog):
    assert [get(world.student).status_code for _ in range(8)] == [200] * 8
