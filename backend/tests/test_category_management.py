"""Opportunity category management: who may do what, duplicates, and what happens to existing opportunities."""
import pytest

from app.extensions import db
from app.models import AuditLog, Opportunity, OpportunityCategory

from .opp_helpers import add_opp, drive, mk, world  # noqa: F401

URL = "/api/v1/admin/categories"


def test_list_includes_inactive_categories_and_usage_counts(world):
    add_opp("In use", category="internship")
    add_opp("Draft only", category="internship", status="draft")
    db.session.get(OpportunityCategory, OpportunityCategory.query.filter_by(slug="workshop").one().id).is_active = False
    db.session.commit()
    rows = {c["slug"]: c for c in world.sa.get(URL).json["data"]}
    assert len(rows) == 20 and rows["workshop"]["is_active"] is False
    assert (rows["internship"]["opportunity_count"], rows["internship"]["published_count"]) == (2, 1)
    public = {c["slug"] for c in world.anon.get("/api/v1/opportunity-categories").json["data"]}
    assert "workshop" not in public and len(public) == 19              # the public list stays active-only


def test_create_derives_a_slug_and_is_audited(world):
    r = world.admin_a.post(URL, json={"name": "  Research   Grants ", "name_ur": "تحقیقی گرانٹس", "description": "Funding for research."})
    assert r.status_code == 201, r.json
    d = r.json["data"]
    assert d["slug"] == "research-grants" and d["name"] == "Research Grants" and d["is_active"] is True and d["name_ur"] == "تحقیقی گرانٹس"
    assert AuditLog.query.filter_by(action="category.created", entity_id=d["id"]).count() == 1
    assert "research-grants" in {c["slug"] for c in world.anon.get("/api/v1/opportunity-categories").json["data"]}
    # and it can immediately be used
    assert mk(world.admin_a, category="research-grants").status_code == 201


@pytest.mark.parametrize("variant,code", [
    (lambda n: n, "duplicate_name"), (lambda n: n.lower(), "duplicate_name"), (lambda n: "  " + n.upper() + " ", "duplicate_name"),
    (None, "duplicate_slug"),
])
def test_duplicates_are_refused(world, variant, code):
    existing = OpportunityCategory.query.filter_by(slug="internship").one()
    body = {"name": variant(existing.name)} if variant else {"name": "Brand New", "slug": "internship"}
    n = OpportunityCategory.query.count()
    r = world.sa.post(URL, json=body)
    assert r.status_code == 409 and r.json["error"]["code"] == code
    assert OpportunityCategory.query.count() == n


@pytest.mark.parametrize("body", [{}, {"name": "x"}, {"name": "n" * 121}, {"name": "Okay", "slug": "Bad Slug"}, {"name": "Okay", "slug": "-x-"},
                                  {"name": "Okay", "description": "d" * 256}, {"name": "Okay", "is_active": False}, {"name": "!!!"},
                                  {"name": "Okay", "id": 5}])
def test_invalid_input_is_rejected(world, body):
    n = OpportunityCategory.query.count()
    assert world.sa.post(URL, json=body).status_code in (400, 422)
    assert OpportunityCategory.query.count() == n


def test_edit_text_but_never_the_slug(world):
    cid = OpportunityCategory.query.filter_by(slug="seminar").one().id
    r = world.admin_a.patch(f"{URL}/{cid}", json={"name": "Seminars and Talks", "name_ur": "سیمینار", "description": "Talks."})
    assert r.status_code == 200 and r.json["data"]["slug"] == "seminar" and set(r.json["data"]["changed"]) == {"name", "name_ur", "description"}
    assert world.admin_a.patch(f"{URL}/{cid}", json={"slug": "talks"}).status_code in (400, 422)
    assert db.session.get(OpportunityCategory, cid).slug == "seminar"
    clash = OpportunityCategory.query.filter_by(slug="workshop").one().name
    assert world.admin_a.patch(f"{URL}/{cid}", json={"name": clash.upper()}).status_code == 409
    assert world.admin_a.patch(f"{URL}/{cid}", json={}).status_code == 422
    assert world.admin_a.patch(f"{URL}/99999", json={"name": "Nope"}).status_code == 404


def test_only_super_admin_can_toggle_activation(world):
    cid = OpportunityCategory.query.filter_by(slug="seminar").one().id
    r = world.admin_a.patch(f"{URL}/{cid}", json={"is_active": False})
    assert r.status_code == 403 and db.session.get(OpportunityCategory, cid).is_active is True
    assert world.sa.patch(f"{URL}/{cid}", json={"is_active": False}).status_code == 200
    assert world.sa.patch(f"{URL}/{cid}", json={"is_active": None}).status_code in (400, 422)
    assert {a.action for a in AuditLog.query.filter_by(entity_id=cid)} >= {"category.deactivated", "category.updated"}
    assert world.sa.patch(f"{URL}/{cid}", json={"is_active": True}).status_code == 200
    assert AuditLog.query.filter_by(action="category.activated", entity_id=cid).count() == 1


def test_deactivating_preserves_existing_opportunities_and_blocks_new_use(world):
    pub = add_opp("Published seminar", category="seminar")
    draft = mk(world.admin_a, category="seminar", title="Draft seminar").json["data"]["id"]
    cid = OpportunityCategory.query.filter_by(slug="seminar").one().id
    assert world.sa.patch(f"{URL}/{cid}", json={"is_active": False}).status_code == 200
    # the published item is still public, still in its category, still found by category filter and editable
    d = world.anon.get(f"/api/v1/opportunities/{pub.id}").json["data"]
    assert d["category"]["slug"] == "seminar" and d["category"]["is_active"] is False
    assert [o["id"] for o in world.anon.get("/api/v1/opportunities?category=seminar").json["data"]] == [pub.id]
    assert world.sa.patch(f"/api/v1/opportunities/{pub.id}", json={"summary": "Updated text only."}).status_code == 200
    # but nobody can create into it or submit a draft that uses it, until it is reactivated
    assert mk(world.admin_a, category="seminar", title="New one").status_code == 422
    assert world.admin_a.post(f"/api/v1/opportunities/{draft}/submit", json={}).status_code == 422
    world.sa.patch(f"{URL}/{cid}", json={"is_active": True})
    assert world.admin_a.post(f"/api/v1/opportunities/{draft}/submit", json={}).status_code == 200
    assert Opportunity.query.filter_by(category_id=cid).count() == 2


def test_renaming_leaves_opportunities_attached(world):
    o = add_opp("Keeps its category", category="seminar")
    cid = o.category_id
    world.sa.patch(f"{URL}/{cid}", json={"name": "Public Talks"})
    assert world.anon.get(f"/api/v1/opportunities/{o.id}").json["data"]["category"]["name"] == "Public Talks"


@pytest.mark.parametrize("who", ["student", "org", "rev_a", "rev_global", "anon"])
def test_other_roles_are_refused_everywhere(world, who):
    c = getattr(world, who)
    cid = OpportunityCategory.query.first().id
    for method, path, body in (("get", URL, None), ("post", URL, {"name": "Sneaky"}), ("patch", f"{URL}/{cid}", {"name": "Sneaky"})):
        assert c.open(path, method=method.upper(), json=body).status_code in (401, 403), (who, method)
    assert OpportunityCategory.query.filter_by(name="Sneaky").count() == 0


def test_there_is_no_delete_route(world):
    cid = OpportunityCategory.query.first().id
    assert world.sa.delete(f"{URL}/{cid}").status_code == 405
