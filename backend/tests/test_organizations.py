"""Organization verification gate and organization-side opportunity rules."""
from app.extensions import db
from app.models import Notification, Organization, User

from .opp_helpers import act, mk, world  # noqa: F401


def oid(r):
    assert r.status_code == 201, r.json
    return r.json["data"]["id"]


def test_unverified_organization_can_draft_but_not_submit(world):
    i = oid(mk(world.org2, title="Draft from unverified org"))
    r = act(world.org2, i, "submit")
    assert r.status_code == 403 and r.json["error"]["code"] == "org_not_verified"
    assert world.org2.get(f"/api/v1/opportunities/{i}").json["data"]["status"] == "draft"


def test_verified_organization_workflow_limits(world):
    i = oid(mk(world.org, title="Verified org opportunity"))
    d = world.org.get(f"/api/v1/opportunities/{i}").json["data"]
    assert d["organization_id"] == world.org_id and d["owner_university_id"] is None
    assert act(world.org, i, "submit").json["data"]["status"] == "pending_review"
    for a in ("start_review", "verify", "approve", "publish", "archive"):
        assert act(world.org, i, a).status_code == 403, a
    # may edit while pending, may withdraw, but not while under review
    assert world.org.patch(f"/api/v1/opportunities/{i}", json={"summary": "More detail"}).status_code == 200
    act(world.rev_global, i, "start_review")
    r = world.org.patch(f"/api/v1/opportunities/{i}", json={"summary": "Late change"})
    assert r.status_code == 409 and r.json["error"]["code"] == "not_editable"
    assert act(world.org, i, "withdraw").status_code == 409


def test_organizations_cannot_see_or_touch_each_others_work(world):
    i = oid(mk(world.org, title="Private org draft"))
    assert world.org2.get(f"/api/v1/opportunities/{i}").status_code == 404
    assert world.org2.patch(f"/api/v1/opportunities/{i}", json={"summary": "x"}).status_code == 404
    assert world.org2.delete(f"/api/v1/opportunities/{i}").status_code == 404
    assert act(world.org2, i, "submit").status_code == 404
    mine = world.org2.get("/api/v1/opportunities/manage").json["data"]
    assert i not in [x["id"] for x in mine]
    assert world.org.get("/api/v1/opportunities/manage").json["meta"]["total"] == 1


def test_organization_cannot_set_university_ownership(world):
    r = mk(world.org, title="Ownership grab", owner_university_id=world.A["uni"])
    assert r.status_code == 403


def test_organization_verification_submission_and_decision(world):
    assert world.org2.post("/api/v1/organizations/me/verification", json={}).status_code == 422
    r = world.org2.post("/api/v1/organizations/me/verification", json={"evidence_url": "https://example.com/registry"})
    assert r.status_code == 201
    me = world.org2.get("/api/v1/organizations/me").json["data"]
    assert me["verification_status"] == "unverified" and len(me["verifications"]) == 2
    assert world.org.post("/api/v1/organizations/me/verification", json={"evidence_note": "again"}).status_code == 409

    # only a super administrator decides
    for c in (world.admin_a, world.rev_global, world.student, world.org2, world.anon):
        assert c.post(f"/api/v1/organizations/{world.org2_id}/verify", json={}).status_code in (401, 403)
    pending = world.sa.get("/api/v1/organizations?verification_status=unverified").json["data"]
    assert world.org2_id in [o["id"] for o in pending]
    assert world.sa.post(f"/api/v1/organizations/{world.org2_id}/reject", json={}).status_code == 422
    assert world.sa.post("/api/v1/organizations/9999/verify", json={}).status_code == 404

    assert world.sa.post(f"/api/v1/organizations/{world.org2_id}/reject", json={"note": "Cannot confirm registration"}).status_code == 200
    i = oid(mk(world.org2, title="After rejection"))
    assert act(world.org2, i, "submit").status_code == 403

    assert world.sa.post(f"/api/v1/organizations/{world.org2_id}/verify", json={}).status_code == 200
    assert act(world.org2, i, "submit").status_code == 200

    uid = User.query.filter_by(email="org2@example.com").one().id
    types = [n.type for n in Notification.query.filter_by(user_id=uid).order_by(Notification.id)]
    assert types == ["organization_rejected", "organization_verified"]
    assert db.session.get(Organization, world.org2_id).verification_status == "verified"
