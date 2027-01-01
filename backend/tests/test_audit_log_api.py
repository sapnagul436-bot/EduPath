"""Product-quality phase: /api/v1/admin/audit-logs (read-only, role scoped)."""
import pytest

from app.extensions import db
from app.models import AuditLog

from .opp_helpers import add_opp, world  # noqa: F401

URL = "/api/v1/admin/audit-logs"


@pytest.fixture()
def trail(world):
    mine = add_opp("Alpha Workshop", "workshop", provider_name="P", owner_university_id=world.A["uni"])
    theirs = add_opp("Beta Workshop", "workshop", provider_name="Q", owner_university_id=world.B["uni"])
    db.session.add_all([
        AuditLog(actor_id=None, action="opportunity.verify", entity_type="opportunity", entity_id=mine.id,
                 detail={"x": 1}, ip_address="203.0.113.7"),
        AuditLog(actor_id=None, action="opportunity.verify", entity_type="opportunity", entity_id=theirs.id,
                 ip_address="203.0.113.8"),
        AuditLog(actor_id=None, action="auth.login", entity_type="user", entity_id=1, ip_address="203.0.113.9"),
        AuditLog(actor_id=None, action="category.created", entity_type="opportunity_category", entity_id=1),
    ])
    db.session.commit()
    return {"mine": mine.id, "theirs": theirs.id}


@pytest.mark.parametrize("who", ["anon", "student", "org", "rev_a", "rev_global"])
def test_only_admins_can_read(world, trail, who):
    assert getattr(world, who).get(URL).status_code in (401, 403)


def test_super_admin_sees_everything_including_ip_and_actor(world, trail):
    r = world.sa.get(URL, query_string={"per_page": 100})
    assert r.status_code == 200
    actions = {i["action"] for i in r.json["data"]}
    assert {"opportunity.verify", "auth.login", "category.created"} <= actions
    assert all("ip_address" in i and "actor_email" in i for i in r.json["data"])
    assert "auth.login" in r.json["meta"]["actions"]


def test_university_admin_sees_only_own_university_opportunity_history_without_ips(world, trail):
    r = world.admin_a.get(URL, query_string={"per_page": 100})
    assert r.status_code == 200
    rows = r.json["data"]
    assert rows and all(i["entity_type"] == "opportunity" and i["entity_id"] == trail["mine"] for i in rows)
    assert all("ip_address" not in i and "actor_email" not in i for i in rows)
    assert r.json["meta"]["actions"] == []
    other = world.admin_b.get(URL, query_string={"per_page": 100}).json["data"]
    assert {i["entity_id"] for i in other} == {trail["theirs"]}


def test_university_admin_cannot_widen_the_scope_with_filters(world, trail):
    r = world.admin_a.get(URL, query_string={"entity_type": "user"})
    assert r.status_code == 200 and r.json["data"] == []
    r = world.admin_a.get(URL, query_string={"entity_id": trail["theirs"]})
    assert r.json["data"] == []


def test_filters_and_prefix_matching(world, trail):
    assert {i["action"] for i in world.sa.get(URL, query_string={"action": "opportunity."}).json["data"]} == {"opportunity.verify"}
    assert {i["action"] for i in world.sa.get(URL, query_string={"action": "auth.login"}).json["data"]} == {"auth.login"}
    assert world.sa.get(URL, query_string={"entity_id": trail["theirs"], "entity_type": "opportunity"}).json["meta"]["total"] == 1


def test_wildcards_in_the_filter_are_literal(world, trail):
    assert world.sa.get(URL, query_string={"action": "%."}).json["data"] == []
    assert world.sa.get(URL, query_string={"action": "_pportunity."}).json["data"] == []


def test_pagination_and_validation(world, trail):
    r = world.sa.get(URL, query_string={"per_page": 2})
    assert len(r.json["data"]) == 2 and r.json["meta"]["pages"] >= 2
    for bad in ({"per_page": 101}, {"page": 0}, {"date_from": "nope"}, {"unknown": 1}):
        assert world.sa.get(URL, query_string=bad).status_code == 422
    assert world.sa.get(URL, query_string={"date_from": "2030-02-01", "date_to": "2030-01-01"}).status_code == 422


def test_newest_first_and_read_only(world, trail):
    ids = [i["id"] for i in world.sa.get(URL, query_string={"per_page": 100}).json["data"]]
    assert ids == sorted(ids, reverse=True)
    for method in ("post", "patch", "delete", "put"):
        assert getattr(world.sa, method)(URL).status_code in (404, 405)
