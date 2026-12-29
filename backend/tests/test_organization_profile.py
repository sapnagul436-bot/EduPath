"""Organization profile management: own profile, administrator oversight, verification consequences."""
import pytest

from app.extensions import db
from app.models import AuditLog, Organization

from .opp_helpers import mk, world  # noqa: F401  (fixture)


def _patch(c, body, path="/api/v1/organizations/me"):
    return c.patch(path, json=body)


def test_organization_reads_and_edits_its_own_profile(world):
    r = world.org.get("/api/v1/organizations/me")
    assert r.status_code == 200 and r.json["data"]["name"] == "Verified Labs"
    r = _patch(world.org, {"description": "We run internships.", "city": "Peshawar", "country": "Pakistan",
                           "org_type": "company", "contact_email": "Hiring@Example.com"})
    assert r.status_code == 200, r.json
    d = r.json["data"]
    assert d["description"] == "We run internships." and d["org_type"] == "company" and d["contact_email"] == "hiring@example.com"
    assert set(d["changed"]) == {"description", "city", "country", "org_type", "contact_email"} and d["verification_reset"] is False
    assert d["verification_status"] == "verified"                     # non-identity edits keep the verification
    assert AuditLog.query.filter_by(action="organization.profile_updated", entity_id=world.org_id).count() == 1


def test_identity_change_reopens_verification_but_keeps_published_items_up(world):
    c = db.session.get(Organization, world.org_id)
    assert c.verification_status == "verified"
    r = _patch(world.org, {"website": "https://verified-labs.example.com"})
    assert r.status_code == 200 and r.json["data"]["verification_reset"] is True
    assert r.json["data"]["verification_status"] == "unverified"
    # a same-site edit that only changes case/trailing slash is not an identity change
    db.session.get(Organization, world.org_id).verification_status = "verified"
    db.session.commit()
    r = _patch(world.org, {"website": "HTTPS://VERIFIED-LABS.example.com/"})
    assert r.status_code == 200 and r.json["data"]["verification_reset"] is False and r.json["data"]["changed"] in ([], ["website"])
    # ...and a reset organization is blocked from submitting new opportunities until re-verified
    db.session.get(Organization, world.org_id).verification_status = "verified"
    db.session.commit()
    created = mk(world.org)
    assert created.status_code == 201
    assert _patch(world.org, {"name": "Verified Labs International"}).json["data"]["verification_reset"] is True
    sub = world.org.post(f"/api/v1/opportunities/{created.json['data']['id']}/submit", json={})
    assert sub.status_code in (403, 409), sub.json


def test_validation_and_forbidden_fields(world):
    bad = [{"website": "javascript:alert(1)"}, {"website": "ftp://example.com"}, {"contact_email": "not-an-email"},
           {"name": "x"}, {"org_type": "spaceship"}, {"description": "d" * 5001}, {}, {"name": None}]
    for body in bad:
        r = _patch(world.org, body)
        assert r.status_code in (400, 422), (body, r.status_code)
    for body in ({"verification_status": "verified"}, {"owner_user_id": 1}, {"status": "active"}, {"id": 99}, {"deleted_at": None}):
        assert _patch(world.org, body).status_code in (400, 422), body
    assert db.session.get(Organization, world.org_id).verification_status == "verified"


def test_duplicate_name_is_refused_case_insensitively(world):
    r = _patch(world.org, {"name": "unverified labs"})
    assert r.status_code == 409 and r.json["error"]["code"] == "duplicate_name"
    assert db.session.get(Organization, world.org_id).name == "Verified Labs"


def test_only_organizations_use_the_self_service_endpoint(world):
    for c in (world.student, world.admin_a, world.rev_a, world.anon):
        assert _patch(c, {"city": "X"}).status_code in (401, 403)
    assert world.sa.get("/api/v1/organizations/me").status_code in (403, 404)


def test_one_organization_cannot_touch_another(world):
    r = _patch(world.org2, {"city": "Lahore"})
    assert r.status_code == 200
    assert db.session.get(Organization, world.org_id).city is None      # only its own record changed
    assert db.session.get(Organization, world.org2_id).city == "Lahore"
    assert _patch(world.org2, {"city": "x"}, f"/api/v1/organizations/{world.org_id}").status_code == 403


def test_administrator_detail_list_search_and_edit(world):
    mk(world.org)
    r = world.sa.get("/api/v1/organizations?q=labs")
    assert r.status_code == 200 and {o["name"] for o in r.json["data"]} == {"Verified Labs", "Unverified Labs"}
    assert {o["name"]: o["opportunity_count"] for o in r.json["data"]}["Verified Labs"] == 1
    assert [o["name"] for o in world.sa.get("/api/v1/organizations?q=%25").json["data"]] == []   # LIKE wildcards are escaped
    assert len(world.sa.get("/api/v1/organizations?verification_status=unverified").json["data"]) == 1
    d = world.sa.get(f"/api/v1/organizations/{world.org_id}").json["data"]
    assert d["opportunities_by_status"] == {"draft": 1} and d["verifications"]
    r = world.sa.patch(f"/api/v1/organizations/{world.org_id}", json={"name": "Verified Labs Pakistan", "website": "https://v.example.com"})
    assert r.status_code == 200 and r.json["data"]["verification_status"] == "verified"   # the verifier's own edit does not reopen it
    assert world.sa.get("/api/v1/organizations/99999").status_code == 404


def test_suspended_organization_cannot_submit_and_can_be_reactivated(world):
    oid = mk(world.org).json["data"]["id"]
    assert world.sa.patch(f"/api/v1/organizations/{world.org_id}", json={"status": "suspended"}).json["data"]["status"] == "suspended"
    assert world.org.post(f"/api/v1/opportunities/{oid}/submit", json={}).status_code == 403
    assert world.sa.patch(f"/api/v1/organizations/{world.org_id}", json={"status": "active"}).status_code == 200
    assert world.org.post(f"/api/v1/opportunities/{oid}/submit", json={}).status_code == 200
    assert AuditLog.query.filter(AuditLog.action.in_(["organization.suspended", "organization.reactivated"])).count() == 2
    assert world.sa.patch(f"/api/v1/organizations/{world.org_id}", json={"status": "deleted"}).status_code in (400, 422)


@pytest.mark.parametrize("who", ["student", "org", "rev_a", "rev_global", "anon"])
def test_administrator_endpoints_are_closed_to_everyone_else(world, who):
    c = getattr(world, who)
    for method, path, body in (("get", "/api/v1/organizations", None), ("get", f"/api/v1/organizations/{world.org_id}", None),
                               ("patch", f"/api/v1/organizations/{world.org_id}", {"city": "x"})):
        r = c.open(path, method=method.upper(), json=body)
        assert r.status_code in (401, 403), (who, path, r.status_code)
    assert db.session.get(Organization, world.org_id).city is None
