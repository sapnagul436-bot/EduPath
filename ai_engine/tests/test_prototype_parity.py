"""Regression: ``ai_engine`` must agree with the archived FastAPI prototype's engine on its own scenarios.

The prototype (``legacy/fastapi_prototype/recommendation_engine.py``, merged to ``main`` before the Flask
architecture was adopted) is loaded **by file path** with the standard library only. It is never imported as a
package, so it cannot shadow or be shadowed by anything in the real application.

What must match: *eligibility decisions and the order of eligible results.*
What is allowed to differ (deliberately, and documented in docs/INTEGRATION_AUDIT.md): the numeric scores, because
the prototype hard-codes 40/35/25 weights over three signals while ``ai_engine`` has configurable weights over six;
and visibility of excluded items, because the prototype silently drops them while ``ai_engine`` reports why.
"""
import importlib.util
import pathlib

import pytest

from ai_engine import recommend

ROOT = pathlib.Path(__file__).resolve().parents[2]
LEGACY_ENGINE = ROOT / "legacy" / "fastapi_prototype" / "recommendation_engine.py"
TODAY = "2026-12-23"
FAR = "2099-12-31"  # the prototype reads the real clock, so use a deadline that cannot expire


@pytest.fixture(scope="module")
def legacy():
    spec = importlib.util.spec_from_file_location("edupath_legacy_engine", LEGACY_ENGINE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ---- builders: the same scenario expressed in each engine's own contract --------------------------------------
DEPT_IDS = {"Computer Science": "cs", "Business Administration": "bus"}


def legacy_opp(**over):
    d = dict(opportunity_id="X", title="Thing", category="courses", required_skills=[], related_interests=[],
             eligible_universities=[], eligible_departments=[], eligible_programmes=[], eligible_degree_levels=[],
             eligible_semesters=[], minimum_cgpa=None, deadline=FAR, verified=True, published=True, archived=False)
    d.update(over)
    return d


def engine_opp(l):
    """Translate a prototype opportunity into ``ai_engine``'s contract (names -> ids, strings -> ints)."""
    return {
        "opportunity_id": l["opportunity_id"], "title": l["title"], "category": l["category"],
        "required_skills": l["required_skills"], "keywords": l["related_interests"],
        "eligible_department_ids": [DEPT_IDS[d] for d in l["eligible_departments"]],
        "eligible_degree_levels": l["eligible_degree_levels"],
        "eligible_semesters": [int(s) for s in l["eligible_semesters"]],
        "min_cgpa": l["minimum_cgpa"], "deadline": l["deadline"],
        "publication_status": "published" if l["published"] else "unpublished",
        "verification_status": "verified" if l["verified"] else "unverified",
        "status": "archived" if l["archived"] else "published",
    }


def legacy_student(**over):
    d = {"student_id": "STU001", "university": "UET Mardan", "department": "Computer Science",
         "programme": "BS Computer Science", "degree_level": "Bachelor's", "semester": "1", "cgpa": 3.2,
         "skills": ["Python", "HTML", "Communication"], "interests": ["Artificial Intelligence", "Programming"],
         "preferred_categories": ["internships", "competitions"]}
    d.update(over)
    return d


def engine_student(l):
    return {"student_id": l["student_id"], "department_id": DEPT_IDS.get(l["department"]),
            "programme_name": l["programme"], "degree_level": l["degree_level"], "semester": int(l["semester"]),
            "cgpa": l["cgpa"], "skills": l["skills"], "interests": l["interests"],
            "preferred_categories": l["preferred_categories"]}


def legacy_outcome(legacy, student, opp):
    r = legacy.recommend_opportunities(student, [opp])
    if r["recommendations"]:
        return "eligible"
    return "needs_review" if r["needs_review"] else "dropped"


def engine_outcome(student, opp):
    """Map ``ai_engine`` results onto the prototype's three outcomes."""
    all_ = recommend(student, [opp], top_k=None, include_ineligible=True, today=TODAY)["recommendations"]
    kept = recommend(student, [opp], top_k=None, today=TODAY)["recommendations"]
    if not kept:
        return "dropped"
    status = all_[0]["eligibility_status"]
    return {"Eligible": "eligible", "Possibly Eligible": "needs_review"}[status]


# ---- main's own demo scenario ----------------------------------------------------------------------------------
def demo_opportunities():
    return [
        legacy_opp(opportunity_id="OP001", title="AI Internship", category="internships",
                   required_skills=["Python", "Machine Learning"],
                   related_interests=["Artificial Intelligence", "Programming"],
                   eligible_departments=["Computer Science"], eligible_degree_levels=["Bachelor's"],
                   eligible_semesters=["1", "2", "3", "4"], minimum_cgpa=2.5),
        legacy_opp(opportunity_id="OP002", title="Business Internship", category="internships",
                   required_skills=["Marketing", "Communication"], related_interests=["Business", "Marketing"],
                   eligible_departments=["Business Administration"], eligible_degree_levels=["Bachelor's"],
                   eligible_semesters=["1", "2", "3", "4"], minimum_cgpa=2.0),
        legacy_opp(opportunity_id="OP003", title="Python Online Course", category="courses",
                   required_skills=["Python"], related_interests=["Programming"]),
    ]


def test_demo_scenario_same_eligible_ids_in_same_order(legacy):
    s, opps = legacy_student(), demo_opportunities()
    old = legacy.recommend_opportunities(s, opps)
    new = recommend(engine_student(s), [engine_opp(o) for o in opps], top_k=None, today=TODAY)
    assert [r["opportunity_id"] for r in old["recommendations"]] == ["OP001", "OP003"]
    assert [r["opportunity_id"] for r in new["recommendations"]] == ["OP001", "OP003"]
    assert [r["rank"] for r in new["recommendations"]] == [1, 2]


def test_demo_scenario_business_internship_not_eligible_and_now_explained(legacy):
    s, opps = legacy_student(), demo_opportunities()
    # prototype: silently gone (neither recommended nor flagged for review)
    old = legacy.recommend_opportunities(s, opps)
    assert "OP002" not in {r["opportunity_id"] for r in old["recommendations"] + old["needs_review"]}
    # ai_engine: excluded by default, but accounted for, and shown with its status on request
    default = recommend(engine_student(s), [engine_opp(o) for o in opps], top_k=None, today=TODAY)
    assert default["excluded_reasons"] == {"not_eligible": 1}
    everything = recommend(engine_student(s), [engine_opp(o) for o in opps], top_k=None,
                           include_ineligible=True, today=TODAY)
    status = {r["opportunity_id"]: r["eligibility_status"] for r in everything["recommendations"]}
    assert status == {"OP001": "Eligible", "OP003": "Eligible", "OP002": "Not Eligible"}


def test_demo_scenario_ai_internship_matches_on_the_same_signals(legacy):
    s, opps = legacy_student(), demo_opportunities()
    old = legacy.recommend_opportunities(s, opps)["recommendations"][0]
    new = recommend(engine_student(s), [engine_opp(o) for o in opps], top_k=None, today=TODAY)["recommendations"][0]
    assert new["opportunity_id"] == old["opportunity_id"] == "OP001"
    assert "python" in {x.lower() for x in new["matching_skills"]}
    assert "python" in {x.lower() for x in old["matching_skills"]}
    assert new["matching_interests"], "keywords (carrying related interests) must register as interest matches"


# ---- edge cases: same decision from both engines ----------------------------------------------------------------
EDGE_CASES = {
    # name: (opportunity overrides, student overrides, expected shared outcome)
    "cgpa_below_minimum": ({"minimum_cgpa": 3.5}, {}, "dropped"),
    "cgpa_meets_minimum": ({"minimum_cgpa": 3.0}, {}, "eligible"),
    "cgpa_missing_is_not_ineligible": ({"minimum_cgpa": 3.0}, {"cgpa": None}, "needs_review"),
    "unrestricted_is_eligible": ({}, {}, "eligible"),
    "expired_deadline": ({"deadline": "2020-01-01"}, {}, "dropped"),
    "unverified": ({"verified": False}, {}, "dropped"),
    "unpublished": ({"published": False}, {}, "dropped"),
    "archived": ({"archived": True}, {}, "dropped"),
    "department_mismatch": ({"eligible_departments": ["Business Administration"]}, {}, "dropped"),
    "department_match": ({"eligible_departments": ["Computer Science"]}, {}, "eligible"),
    "semester_mismatch": ({"eligible_semesters": ["5", "6"]}, {}, "dropped"),
    "semester_match": ({"eligible_semesters": ["1", "2"]}, {}, "eligible"),
}


@pytest.mark.parametrize("name", sorted(EDGE_CASES))
def test_edge_case_same_eligibility_decision(legacy, name):
    opp_over, stu_over, expected = EDGE_CASES[name]
    lo, ls = legacy_opp(**opp_over), legacy_student(**stu_over)
    assert legacy_outcome(legacy, ls, lo) == expected, "prototype baseline changed - was the archive edited?"
    assert engine_outcome(engine_student(ls), engine_opp(lo)) == expected


def test_missing_information_is_flagged_not_hidden():
    """The prototype said only 'CGPA information is missing'; ai_engine must keep naming the missing field."""
    s = engine_student(legacy_student(cgpa=None))
    o = engine_opp(legacy_opp(minimum_cgpa=3.0))
    r = recommend(s, [o], top_k=None, today=TODAY)["recommendations"][0]
    assert r["eligibility_status"] == "Possibly Eligible"
    assert "cgpa" in r["missing_info"]


def test_known_prototype_defects_are_fixed_in_ai_engine(legacy):
    """Documented in docs/INTEGRATION_AUDIT.md. Each is a bug in the prototype that ai_engine must not share."""
    # 1. a datetime.date deadline crashes the prototype (it only accepts ISO strings)
    from datetime import date
    with pytest.raises(TypeError):
        legacy.recommend_opportunities(legacy_student(), [legacy_opp(deadline=date(2099, 1, 1))])
    ok = recommend(engine_student(legacy_student()), [engine_opp(legacy_opp(deadline=date(2099, 1, 1)))],
                   top_k=None, today=TODAY)
    assert len(ok["recommendations"]) == 1

    # 2. duplicate opportunity ids: prototype recommends the same thing twice; ai_engine de-duplicates
    dup = [legacy_opp(opportunity_id="D1"), legacy_opp(opportunity_id="D1")]
    assert len(legacy.recommend_opportunities(legacy_student(), dup)["recommendations"]) == 2
    new = recommend(engine_student(legacy_student()), [engine_opp(o) for o in dup], top_k=None, today=TODAY)
    assert [r["opportunity_id"] for r in new["recommendations"]].count("D1") == 1
