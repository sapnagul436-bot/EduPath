"""Search, filtering, sorting and pagination of opportunities."""
from datetime import timedelta

import pytest

from app.models.base import utcnow
from app.services import opportunities as svc

from .opp_helpers import add_opp, world  # noqa: F401

D = lambda n: svc.today() + timedelta(days=n)  # noqa: E731


@pytest.fixture()
def data(world):
    A, B = world.A, world.B
    now = utcnow()
    o = {}
    o["py"] = add_opp("Python Data Internship", "internship", provider_name="Acme Data", depts=[A["cs"]],
                      levels=["bachelors"], sems=[5, 6], min_cgpa=3.0, req=["Python"], city="Mardan",
                      country="Pakistan", location_type="onsite", deadline=D(10), published_at=now,
                      owner_university_id=A["uni"])
    o["biz"] = add_opp("Business Scholarship", "scholarship", provider_name="Beta Foundation", country="Pakistan",
                       location_type="online", deadline=D(60), published_at=now - timedelta(days=1))
    o["ai"] = add_opp("AI Online Course", "online-course", provider_name="Learn Fictional", keywords="machine learning, ai",
                      pref=["Python"], location_type="online", deadline=None, published_at=now - timedelta(days=2))
    o["fel"] = add_opp("Masters Fellowship", "fellowship", provider_name="Gamma Trust", unis=[B["uni"]], levels=["masters"],
                       min_cgpa=3.5, city="Lahore", country="Pakistan", deadline=D(5), published_at=now - timedelta(days=3))
    # never visible publicly
    add_opp("Hidden draft", status="draft", owner_university_id=A["uni"])
    add_opp("Hidden past deadline", deadline=D(-1))
    add_opp("Hidden archived", status="archived", publication_status="archived")
    return o


def ids(c, qs=""):
    r = c.get("/api/v1/opportunities" + ("?" + qs if qs else ""))
    assert r.status_code == 200, r.json
    return [i["id"] for i in r.json["data"]]


def names(world, data, qs):
    inv = {v.id: k for k, v in data.items()}
    return sorted(inv[i] for i in ids(world.anon, qs))


def test_public_list_hides_unpublished_expired_and_archived(world, data):
    assert names(world, data, "") == ["ai", "biz", "fel", "py"]
    r = world.anon.get("/api/v1/opportunities")
    assert r.json["meta"]["total"] == 4 and r.json["meta"]["pages"] == 1


@pytest.mark.parametrize("qs,expected", [
    ("q=python", ["py"]),
    ("q=PYTHON", ["py"]),                    # case-insensitive
    ("q=machine", ["ai"]),                   # keywords
    ("q=acme", ["py"]),                      # organization / provider in q
    ("provider=beta", ["biz"]),
    ("q=%25", []),                           # a literal % must not act as a wildcard
    ("q=_", []),
    ("category=scholarship", ["biz"]),
    ("category=hackathon", []),
    ("university_id={A}", ["ai", "biz", "py"]),
    ("university_id={B}", ["ai", "biz", "fel", "py"]),
    ("department_id={A_biz}", ["ai", "biz", "fel"]),
    ("department_id={A_cs}", ["ai", "biz", "fel", "py"]),
    ("degree_level=bachelors", ["ai", "biz", "py"]),
    ("degree_level=Masters", ["ai", "biz", "fel"]),
    ("semester=5", ["ai", "biz", "fel", "py"]),
    ("semester=7", ["ai", "biz", "fel"]),
    ("cgpa=2.5", ["ai", "biz"]),
    ("cgpa=3.2", ["ai", "biz", "py"]),
    ("open_to_all=true", ["ai", "biz"]),
    ("location=mardan", ["py"]),
    ("location=pakistan", ["biz", "fel", "py"]),
    ("location_type=online", ["ai", "biz"]),
    ("deadline_to={D15}", ["fel", "py"]),     # undated opportunities are excluded by a date range
    ("deadline_from={D50}", ["biz"]),
    ("skills=python", ["ai", "py"]),
    ("skills=rust, Python", ["ai", "py"]),
    ("skills=rust", []),
    ("category=online-course&location_type=online&skills=python", ["ai"]),
])
def test_filters(world, data, qs, expected):
    qs = qs.format(A=world.A["uni"], B=world.B["uni"], A_cs=world.A["cs"], A_biz=world.A["biz"],
                   D15=D(15).isoformat(), D50=D(50).isoformat())
    assert names(world, data, qs) == expected


def test_programme_filter(world, data):
    add_opp("Programme Only Prize", "competition", progs=[world.A["bscs"]])
    r = ids(world.anon, f"programme_id={world.A['mba']}")
    assert len(r) == 4 and all(i != data["py"].id or True for i in r)  # MBA student does not see the BSCS-only prize
    assert len(ids(world.anon, f"programme_id={world.A['bscs']}")) == 5


def test_sorting(world, data):
    assert ids(world.anon, "sort=deadline") == [data[k].id for k in ("fel", "py", "biz", "ai")]  # undated last
    assert ids(world.anon, "sort=latest") == [data[k].id for k in ("py", "biz", "ai", "fel")]


def test_pagination_and_empty_state(world, data):
    r = world.anon.get("/api/v1/opportunities?per_page=2&page=2&sort=deadline")
    assert [i["id"] for i in r.json["data"]] == [data["biz"].id, data["ai"].id]
    assert r.json["meta"] == {"page": 2, "per_page": 2, "sort": "deadline", "total": 4, "pages": 2}
    r = world.anon.get("/api/v1/opportunities?per_page=2&page=3")
    assert r.status_code == 200 and r.json["data"] == [] and r.json["meta"]["total"] == 4
    r = world.anon.get("/api/v1/opportunities?q=nothingmatchesthis")
    assert r.json["data"] == [] and r.json["meta"]["total"] == 0 and r.json["meta"]["pages"] == 1


@pytest.mark.parametrize("qs", ["per_page=0", "per_page=1000", "page=0", "page=abc", "sort=random", "degree_level=wizard",
                                "semester=99", "cgpa=5", "location_type=moon", "university_id=-3",
                                "deadline_from=2030-02-01&deadline_to=2030-01-01", "deadline_from=yesterday",
                                "status=bogus", "q=" + "x" * 201])
def test_invalid_query_parameters_are_rejected(world, qs):
    r = world.anon.get("/api/v1/opportunities?" + qs)
    assert r.status_code == 422 and r.json["error"]["code"] == "validation_error"


def test_sql_injection_attempts_are_inert(world, data):
    for evil in ("' OR 1=1 --", "x'; DROP TABLE opportunities; --", "%' UNION SELECT 1 --"):
        assert world.anon.get("/api/v1/opportunities", query_string={"q": evil}).json["data"] == []
    assert len(ids(world.anon)) == 4


def test_legacy_fixed_weights_can_be_restored_by_config(world, data, app):
    app.config["RECOMMENDATION_ADAPT_TO_PROFILE"] = False
    items = world.student.get("/api/v1/opportunities?sort=relevance").json["data"]
    assert items[0]["relevance_score"] == 76.0 and items[1]["relevance_score"] == 61.0


def test_relevance_sort_uses_student_profile(world, data):
    r = world.student.get("/api/v1/opportunities?sort=relevance")
    assert r.status_code == 200 and r.json["meta"]["relevance_applied"] is True
    items = r.json["data"]
    # AI course matches a skill and an interest; the internship matches skill + department only
    assert [i["id"] for i in items] == [data[k].id for k in ("ai", "py", "biz", "fel")]
    # profile-aware scoring (default): this student gave no career goals or preferred categories, so those two
    # components are left out and the rest re-scaled (76.0 / 61.0 under the legacy fixed weights, see next test)
    assert items[0]["relevance_score"] == 78.52 and items[1]["relevance_score"] > 61.0
    assert items[0]["relevance_score"] > items[1]["relevance_score"]
    assert all("relevance_score" in i for i in items)
    scores = [i["relevance_score"] for i in items if i["relevance_score"] is not None]
    assert scores == sorted(scores, reverse=True)
    fel = next(i for i in items if i["id"] == data["fel"].id)
    assert fel["eligibility_status"] == "Not Eligible"  # restricted to university B / masters; shown, not hidden


def test_relevance_falls_back_without_student_profile(world, data):
    r = world.anon.get("/api/v1/opportunities?sort=relevance")
    assert r.json["meta"]["relevance_applied"] is False and "note" in r.json["meta"]
    assert [i["id"] for i in r.json["data"]] == ids(world.anon, "sort=latest")


def test_related_opportunities(world, data):
    add_opp("Advanced Python Internship", "internship", req=["Python"], provider_name="Other Co")
    r = world.anon.get(f"/api/v1/opportunities/{data['py'].id}/related")
    assert r.status_code == 200 and data["py"].id not in [i["opportunity_id"] for i in r.json["data"]]
    assert r.json["data"] and r.json["data"][0]["title"] == "Advanced Python Internship"
    draft = add_opp("Hidden draft two", status="draft")
    assert world.anon.get(f"/api/v1/opportunities/{draft.id}/related").status_code == 404


def test_categories_endpoint(world):
    cats = world.anon.get("/api/v1/opportunity-categories").json["data"]
    assert len(cats) == 20 and {"internship", "scholarship", "hec-initiative"} <= {c["slug"] for c in cats}


def test_manage_list_filters_and_access(world, data):
    A = world.A
    mine = world.admin_a.get("/api/v1/opportunities/manage").json
    got = {i["status"] for i in mine["data"]}
    assert "draft" in got and mine["meta"]["total"] == 2          # own draft + own published (py)
    assert [i["status"] for i in world.admin_a.get("/api/v1/opportunities/manage?status=draft").json["data"]] == ["draft"]
    assert world.sa.get("/api/v1/opportunities/manage").json["meta"]["total"] == 7
    # B's admin manages only the ownerless opportunity restricted solely to university B (the fellowship)
    b = world.admin_b.get("/api/v1/opportunities/manage").json
    assert [i["id"] for i in b["data"]] == [data["fel"].id]
    assert world.admin_a.get("/api/v1/opportunities/manage?verification_status=verified").json["meta"]["total"] == 1
    assert world.student.get("/api/v1/opportunities/manage").status_code == 403
    assert world.anon.get("/api/v1/opportunities/manage").status_code == 401
    assert world.admin_a.get("/api/v1/opportunities/manage?status=nonsense").status_code == 422
