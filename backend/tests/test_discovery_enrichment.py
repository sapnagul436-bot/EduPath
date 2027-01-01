"""Product-quality phase: discovery shows a signed-in student's own context, plus the closing-soon filter."""
from datetime import timedelta

import pytest

from app.services import opportunities as opp_svc

from .opp_helpers import add_opp, world  # noqa: F401

URL = "/api/v1/opportunities"


def D(days):
    return opp_svc.today() + timedelta(days=days)


@pytest.fixture()
def cat(world):
    A = world.A
    c = {
        "open": add_opp("Open Workshop", "workshop", provider_name="P1", deadline=D(5)),
        "later": add_opp("Later Seminar", "workshop", provider_name="P2", deadline=D(40)),
        "nodl": add_opp("Rolling Programme", "internship", provider_name="P3", deadline=None),
        "elite": add_opp("Honours Fellowship", "fellowship", provider_name="P4", min_cgpa=3.9, deadline=D(15)),
        "cs": add_opp("CS Only Internship", "internship", provider_name="P5", depts=[A["cs"]], deadline=D(8)),
    }
    return {k: v.id for k, v in c.items()}


def by_id(r):
    assert r.status_code == 200, r.json
    return {i["id"]: i for i in r.json["data"]}


def test_students_see_eligibility_saved_and_tracked_state_on_every_sort(world, cat):
    world.student.post("/api/v1/saved", json={"opportunity_id": cat["open"]})
    world.student.post("/api/v1/applications", json={"opportunity_id": cat["cs"], "status": "planning_to_apply"})
    for sort in ("latest", "deadline", "relevance"):
        items = by_id(world.student.get(URL, query_string={"sort": sort, "per_page": 50}))
        assert items[cat["open"]]["saved"] is True and items[cat["open"]]["tracker_status"] is None
        assert items[cat["cs"]]["tracker_status"] == "planning_to_apply" and items[cat["cs"]]["saved"] is False
        assert items[cat["elite"]]["eligibility_status"] == "Not Eligible"
        assert items[cat["open"]]["eligibility_status"] == "Eligible"
        assert items[cat["cs"]]["eligibility_status"] == "Eligible"


def test_state_is_private_to_the_student_who_saved(world, cat, app):
    from .conftest import student_payload
    world.student.post("/api/v1/saved", json={"opportunity_id": cat["open"]})
    other = app.test_client()
    assert other.post("/api/v1/auth/register", json=student_payload(world.A, email="b@example.com")).status_code == 201
    assert by_id(other.get(URL, query_string={"per_page": 50}))[cat["open"]]["saved"] is False


@pytest.mark.parametrize("client", ["anon", "org", "admin_a", "rev_a", "sa"])
def test_other_roles_and_visitors_get_no_student_fields(world, cat, client):
    item = next(iter(by_id(getattr(world, client).get(URL, query_string={"per_page": 50})).values()))
    assert not {"saved", "tracker_status", "eligibility_status"} & set(item)


def test_eligibility_query_cost_does_not_grow_with_page_size(world, cat, app):
    from sqlalchemy import event
    from app.extensions import db
    counts = []
    for per in (2, 5):
        n = []
        cb = lambda *a, **k: n.append(1)  # noqa: E731
        event.listen(db.engine, "before_cursor_execute", cb)
        try:
            assert world.student.get(URL, query_string={"per_page": per}).status_code == 200
        finally:
            event.remove(db.engine, "before_cursor_execute", cb)
        counts.append(len(n))
    assert counts[1] <= counts[0] + 4, counts  # a few more rows, not a query per row


def test_closing_within_keeps_only_deadlines_in_the_window(world, cat):
    got = set(by_id(world.anon.get(URL, query_string={"closing_within": 10, "per_page": 50})))
    assert got == {cat["open"], cat["cs"]}  # day 5 and day 8; not day 15, 40 or no deadline
    got30 = set(by_id(world.anon.get(URL, query_string={"closing_within": 30, "per_page": 50})))
    assert got30 == {cat["open"], cat["cs"], cat["elite"]}


def test_closing_within_day_boundary_is_inclusive(world):
    a = add_opp("Exactly ten days", "workshop", provider_name="X", deadline=D(10))
    b = add_opp("Eleven days", "workshop", provider_name="Y", deadline=D(11))
    got = set(by_id(world.anon.get(URL, query_string={"closing_within": 10, "per_page": 50})))
    assert a.id in got and b.id not in got


@pytest.mark.parametrize("bad", ["0", "-1", "366", "abc"])
def test_closing_within_is_validated(world, bad):
    assert world.anon.get(URL, query_string={"closing_within": bad}).status_code == 422
