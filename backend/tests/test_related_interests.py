"""``related_interests`` - the one useful modelling idea carried over from the archived FastAPI prototype.

The prototype matched a student's interests against an opportunity's ``related_interests``. Here the field is a
first-class, validated, searchable column that also feeds ``ai_engine`` (through its keyword channel), without
ever making an opportunity *ineligible*: interests affect relevance, never eligibility.
"""
import pytest


from app.extensions import db

from .opp_helpers import add_opp, drive, mk, world  # noqa: F401


def make(world, **over):
    r = mk(world.admin_a, **over)
    assert r.status_code == 201, r.json
    return r.json["data"]["id"]


def published(world, **over):
    oid = make(world, **over)
    drive(world.admin_a, world.rev_a, oid, to="published")
    return oid


# ---- storage, validation, round trip ----------------------------------------------------------------------------
def test_create_and_read_back_related_interests(world):
    oid = make(world, related_interests=["Artificial Intelligence", "Programming"])
    d = world.admin_a.get(f"/api/v1/opportunities/{oid}").json["data"]
    assert d["related_interests"] == ["Artificial Intelligence", "Programming"]


def test_related_interests_default_to_empty_list(world):
    oid = make(world)
    assert world.admin_a.get(f"/api/v1/opportunities/{oid}").json["data"]["related_interests"] == []


def test_related_interests_are_trimmed_and_deduplicated_case_insensitively(world):
    oid = make(world, related_interests=["  AI ", "ai", "Robotics", "", "Robotics"])
    d = world.admin_a.get(f"/api/v1/opportunities/{oid}").json["data"]
    assert d["related_interests"] == ["AI", "Robotics"]


@pytest.mark.parametrize("bad", ["not-a-list", [1, 2], ["x" * 101], [["nested"]], {"a": 1}])
def test_related_interests_validation_rejects_bad_input(world, bad):
    r = mk(world.admin_a, related_interests=bad)
    assert r.status_code == 422, r.json


def test_patch_sets_and_clears_related_interests(world):
    oid = make(world)
    r = world.admin_a.patch(f"/api/v1/opportunities/{oid}", json={"related_interests": ["Robotics"]})
    assert r.status_code == 200 and r.json["data"]["related_interests"] == ["Robotics"]
    r = world.admin_a.patch(f"/api/v1/opportunities/{oid}", json={"related_interests": []})
    assert r.status_code == 200 and r.json["data"]["related_interests"] == []


# ---- workflow: a descriptive field must not knock a verified opportunity back to review -------------------------
def test_editing_related_interests_keeps_a_published_opportunity_published(world):
    oid = published(world)
    r = world.admin_a.patch(f"/api/v1/opportunities/{oid}", json={"related_interests": ["Data Science"]})
    assert r.status_code == 200
    d = r.json["data"]
    assert d["status"] == "published" and d["verification_status"] == "verified"
    assert d["related_interests"] == ["Data Science"]


def test_material_edit_still_reverts_even_alongside_related_interests(world):
    oid = published(world)
    r = world.admin_a.patch(f"/api/v1/opportunities/{oid}",
                            json={"related_interests": ["Data Science"], "min_cgpa": 3.5})
    assert r.status_code == 200
    assert r.json["data"]["status"] == "pending_review", "a material change must never ride in on a non-material one"
    assert r.json["data"]["publication_status"] != "published"


def test_related_interests_respect_university_scoping(world):
    oid = make(world, related_interests=["AI"])
    r = world.admin_b.patch(f"/api/v1/opportunities/{oid}", json={"related_interests": ["hijacked"]})
    assert r.status_code == 404, "another university's draft must not even be visible (no existence leak)"
    assert world.admin_a.get(f"/api/v1/opportunities/{oid}").json["data"]["related_interests"] == ["AI"]


# ---- search -----------------------------------------------------------------------------------------------------
def test_free_text_search_matches_related_interests(world):
    hit = published(world, title="Fictional Lab Placement", related_interests=["Quantum Computing"])
    published(world, title="Fictional Catering Course")
    r = world.anon.get("/api/v1/opportunities?q=quantum")
    assert r.status_code == 200
    assert [i["id"] for i in r.json["data"]] == [hit]


# ---- engine integration -----------------------------------------------------------------------------------------
def test_to_engine_input_merges_related_interests_into_keywords(world):
    o = add_opp("Fictional Keyword Mix", keywords="machine learning, ai", related_interests="AI, Robotics")
    kw = o.to_engine_input()["keywords"]
    assert kw == ["machine learning", "ai", "Robotics"], "merged, de-duplicated case-insensitively, order kept"


def test_to_engine_input_without_related_interests_is_unchanged(world):
    o = add_opp("Fictional Plain", keywords="machine learning, ai")
    assert o.to_engine_input()["keywords"] == ["machine learning", "ai"]


def test_matching_interest_reaches_the_engine_through_the_real_adapters(world):
    """Student.to_engine_input() + Opportunity.to_engine_input() -> ai_engine: the interest must register."""
    from app.models import Opportunity, StudentProfile
    from ai_engine import recommend

    oid = published(world, title="Fictional AI Placement", related_interests=["AI"])
    profile = StudentProfile.query.join(StudentProfile.user).filter_by(email="stud@example.com").one()
    opp = db.session.get(Opportunity, oid)
    res = recommend(profile.to_engine_input(), [opp.to_engine_input()], top_k=None, include_ineligible=True)
    # the engine canonicalises aliases ("AI" -> "artificial intelligence"), which the prototype's exact-string match could not
    assert [m.lower() for m in res["recommendations"][0]["matching_interests"]] == ["artificial intelligence"]


def test_related_interests_never_change_eligibility(world):
    """Interests are a relevance signal only. Same opportunity with and without them -> same eligibility."""
    a = published(world, title="Fictional Without Interests")
    b = published(world, title="Fictional With Interests", related_interests=["AI"])
    ea = world.student.get(f"/api/v1/opportunities/{a}").json["data"]["my_eligibility"]
    eb = world.student.get(f"/api/v1/opportunities/{b}").json["data"]["my_eligibility"]
    assert ea["eligibility_status"] == eb["eligibility_status"]
    assert eb["relevance_score"] > ea["relevance_score"]


def test_unrelated_interest_does_not_exclude_the_opportunity(world):
    oid = published(world, title="Fictional Pottery Class", related_interests=["Pottery"])
    d = world.student.get(f"/api/v1/opportunities/{oid}").json["data"]
    assert d["my_eligibility"]["eligibility_status"] in ("Eligible", "Possibly Eligible")
    assert d["my_eligibility"]["relevance_score"] is not None
