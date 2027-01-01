"""Opportunity create/edit/workflow/authorization through the HTTP API."""
from datetime import timedelta

import pytest
from .db_checks import check_violation

from app.extensions import db
from app.models import AuditLog, Notification, Opportunity, User
from app.services import opportunities as svc

from .opp_helpers import act, add_opp, drive, mk, opp_payload, world  # noqa: F401


def oid_of(r):
    assert r.status_code == 201, r.json
    return r.json["data"]["id"]


# ------------------------------------------------------------------ creation & validation
def test_create_draft_scopes_to_admins_university(world):
    r = mk(world.admin_a)
    assert r.status_code == 201
    d = r.json["data"]
    assert d["status"] == "draft" and d["verification_status"] == "unverified" and d["publication_status"] == "unpublished"
    assert d["owner_university_id"] == world.A["uni"]
    hist = world.admin_a.get(f"/api/v1/opportunities/{d['id']}/history").json["data"]
    assert [h["action"] for h in hist] == ["create"]


def test_scoped_admin_cannot_create_for_other_university(world):
    r = mk(world.admin_a, owner_university_id=world.B["uni"])
    assert r.status_code == 403 and r.json["error"]["code"] == "forbidden_university"
    assert mk(world.sa, title="Super made", owner_university_id=world.B["uni"]).status_code == 201


@pytest.mark.parametrize("override", [
    {"title": "ab"},
    {"category": "no-such-category"},
    {"source_url": "javascript:alert(1)"},
    {"application_url": "ftp://example.com/x"},
    {"location_type": "moon"},
    {"min_cgpa": 3.5, "max_cgpa": 2.0},
    {"min_cgpa": 4.5},
    {"start_date": "2030-05-02", "end_date": "2030-05-01"},
    {"deadline": "not-a-date"},
    {"eligible_semesters": [99]},
    {"eligible_degree_levels": ["wizard"]},
    {"eligible_university_ids": [-1]},
    {"status": "published"},                     # mass assignment must be rejected
    {"verification_status": "verified"},
    {"publication_status": "published"},
    {"created_by": 1},
    {"keywords": ["x" * 101]},
])
def test_create_rejects_invalid_input(world, override):
    r = mk(world.admin_a, **override)
    assert r.status_code == 422, r.json
    assert r.json["success"] is False


def test_create_requires_authentication_and_permission(world):
    assert mk(world.anon).status_code == 401
    assert mk(world.student).status_code == 403
    assert world.admin_a.post("/api/v1/opportunities", data="not json", content_type="application/json").status_code in (400, 422)


def test_duplicate_title_and_provider_rejected(world):
    assert mk(world.admin_a).status_code == 201
    assert mk(world.admin_a).status_code == 409
    assert mk(world.admin_a, provider_name="Another Corp").status_code == 201


def test_eligibility_reference_validation(world):
    A, B = world.A, world.B
    assert mk(world.sa, title="Reference check 1", eligible_university_ids=[A["uni"]], eligible_department_ids=[B["cs"]]).status_code == 422
    assert mk(world.sa, title="Reference check 2", eligible_department_ids=[999999]).status_code == 422
    assert mk(world.admin_a, title="Reference check 3", eligible_department_ids=[B["cs"]]).status_code == 403
    assert mk(world.admin_a, title="Reference check 4", eligible_university_ids=[B["uni"]]).status_code == 403
    assert mk(world.admin_a, title="Reference check 5", eligible_programme_ids=[B["bscs"]]).status_code == 403
    r = mk(world.admin_a, title="Reference check 6", eligible_department_ids=[A["cs"]], eligible_programme_ids=[A["mba"]])
    assert r.status_code == 422  # programme is not in the listed department
    r = mk(world.admin_a, title="Valid eligibility set", eligible_university_ids=[A["uni"]], eligible_department_ids=[A["cs"]],
           eligible_programme_ids=[A["bscs"]], eligible_degree_levels=["Bachelors"], eligible_semesters=[6, 5, 5])
    assert r.status_code == 201, r.json
    d = r.json["data"]
    assert d["eligible_department_ids"] == [A["cs"]] and d["eligible_semesters"] == [5, 6]
    assert d["eligible_degree_levels"] == ["bachelors"]


def test_skills_required_vs_preferred_roundtrip(world):
    r = mk(world.admin_a, required_skills=["Python", " python "], preferred_skills=["Docker", "Python"])
    d = r.json["data"]
    assert d["required_skills"] == ["Python"] and d["preferred_skills"] == ["Docker"]
    oid = d["id"]
    d = world.admin_a.patch(f"/api/v1/opportunities/{oid}", json={"preferred_skills": []}).json["data"]
    assert d["required_skills"] == ["Python"] and d["preferred_skills"] == []
    d = world.admin_a.patch(f"/api/v1/opportunities/{oid}", json={"required_skills": ["SQL"]}).json["data"]
    assert d["required_skills"] == ["SQL"]


# ------------------------------------------------------------------ happy path & history
def test_full_workflow_publishes_and_records_history(world):
    oid = oid_of(mk(world.admin_a))
    r = drive(world.admin_a, world.rev_a, oid, "published")
    d = r.json["data"]
    assert d["status"] == "published" and d["verified"] is True and d["publication_status"] == "published"
    hist = world.admin_a.get(f"/api/v1/opportunities/{oid}/history").json["data"]
    assert [h["action"] for h in hist] == ["create", "submit", "start_review", "verify", "approve", "publish"]
    verify_row = next(h for h in hist if h["action"] == "verify")
    assert verify_row["from_status"] == "under_review" and verify_row["to_status"] == "verified"
    assert verify_row["reviewer_id"] == User.query.filter_by(email="rev_a@example.com").one().id
    actions = {a.action for a in AuditLog.query.filter_by(entity_type="opportunity", entity_id=oid)}
    assert {"opportunity.create", "opportunity.submit", "opportunity.verify", "opportunity.publish"} <= actions
    # visible to the public once published
    assert world.anon.get(f"/api/v1/opportunities/{oid}").status_code == 200
    assert oid in [i["id"] for i in world.student.get("/api/v1/opportunities").json["data"]]
    # then archive
    assert act(world.admin_a, oid, "archive").json["data"]["status"] == "archived"
    assert world.anon.get(f"/api/v1/opportunities/{oid}").status_code == 404


def test_detail_reports_allowed_actions_and_student_eligibility(world):
    oid = oid_of(mk(world.admin_a, eligible_department_ids=[world.A["cs"]], required_skills=["Python"]))
    assert set(world.admin_a.get(f"/api/v1/opportunities/{oid}").json["data"]["allowed_actions"]) == {"submit"}
    drive(world.admin_a, world.rev_a, oid, "published")
    assert set(world.admin_a.get(f"/api/v1/opportunities/{oid}").json["data"]["allowed_actions"]) == {"archive"}
    d = world.student.get(f"/api/v1/opportunities/{oid}").json["data"]
    assert d["allowed_actions"] == [] and d["can_edit"] is False
    assert d["my_eligibility"]["eligibility_status"] in ("Eligible", "Possibly Eligible")


# ------------------------------------------------------------------ publication restrictions
@pytest.mark.parametrize("upto", ["draft", "pending_review", "under_review", "verified"])
def test_cannot_publish_before_approval(world, upto):
    oid = oid_of(mk(world.admin_a))
    if upto != "draft":
        drive(world.admin_a, world.rev_a, oid, upto)
    r = act(world.admin_a, oid, "publish")
    assert r.status_code == 409 and r.json["error"]["code"] == "invalid_transition"
    assert world.anon.get(f"/api/v1/opportunities/{oid}").status_code == 404
    assert db.session.get(Opportunity, oid).publication_status != "published"


def test_publish_blocked_when_verification_missing_even_if_status_forced(world):
    o = add_opp("Forced approved", status="approved", verification_status="unverified",
                owner_university_id=world.A["uni"])
    r = act(world.admin_a, o.id, "publish")
    assert r.status_code == 409 and r.json["error"]["code"] == "not_verified"
    assert db.session.get(Opportunity, o.id).publication_status == "unpublished"


def test_database_refuses_published_unverified_row(world):
    o = add_opp("DB guard", owner_university_id=world.A["uni"])
    o.verification_status = "unverified"
    with check_violation():
        db.session.commit()
    db.session.rollback()


def test_publish_blocked_if_deadline_passed(world):
    oid = oid_of(mk(world.admin_a))
    drive(world.admin_a, world.rev_a, oid, "approved")
    db.session.get(Opportunity, oid).deadline = svc.today() - timedelta(days=1)
    db.session.commit()
    r = act(world.admin_a, oid, "publish")
    assert r.status_code == 422 and r.json["error"]["details"][0]["field"] == "deadline"


def test_submit_requires_complete_information(world):
    oid = oid_of(mk(world.admin_a, description="too short"))
    r = act(world.admin_a, oid, "submit")
    assert r.status_code == 422 and r.json["error"]["code"] == "precondition_failed"
    assert r.json["error"]["details"][0]["field"] == "description"
    past = oid_of(mk(world.admin_a, title="Past deadline one", deadline=(svc.today() - timedelta(days=2)).isoformat()))
    r = act(world.admin_a, past, "submit")
    assert r.status_code == 422 and any(d["field"] == "deadline" for d in r.json["error"]["details"])


def test_verify_requires_official_source_and_can_be_fixed_during_review(world):
    oid = oid_of(mk(world.admin_a, source_url=None))
    for s in ("submit", "start_review"):
        assert act(world.admin_a if s == "submit" else world.rev_a, oid, s).status_code == 200
    r = act(world.rev_a, oid, "verify")
    assert r.status_code == 422 and r.json["error"]["details"][0]["field"] == "source_url"
    p = world.admin_a.patch(f"/api/v1/opportunities/{oid}", json={"source_url": "https://example.com/official"})
    assert p.status_code == 200 and p.json["data"]["status"] == "under_review" and p.json["data"]["verification_reset"] is False
    assert act(world.rev_a, oid, "verify").status_code == 200


def test_separate_verifier_setting(world, app):
    app.config["OPPORTUNITY_SEPARATE_VERIFIER"] = True
    oid = oid_of(mk(world.admin_a))
    act(world.admin_a, oid, "submit")
    act(world.admin_a, oid, "start_review")
    r = act(world.admin_a, oid, "verify")
    assert r.status_code == 403 and r.json["error"]["code"] == "separate_verifier"
    assert act(world.rev_a, oid, "verify").status_code == 200


# ------------------------------------------------------------------ reject / resubmit
def test_reject_requires_note_keeps_history_and_allows_resubmission(world):
    oid = oid_of(mk(world.admin_a))
    assert act(world.admin_a, oid, "reject", "no").status_code == 409  # a draft cannot be rejected
    act(world.admin_a, oid, "submit")
    act(world.rev_a, oid, "start_review")
    assert act(world.rev_a, oid, "reject").status_code == 422
    r = act(world.rev_a, oid, "reject", "Source link is broken")
    d = r.json["data"]
    assert d["status"] == "rejected" and d["verification_status"] == "rejected"
    hist = world.admin_a.get(f"/api/v1/opportunities/{oid}/history").json["data"]
    assert hist[-1]["action"] == "reject" and hist[-1]["note"] == "Source link is broken"
    assert world.admin_a.patch(f"/api/v1/opportunities/{oid}", json={"source_url": "https://example.com/fixed"}).status_code == 200
    assert act(world.admin_a, oid, "submit").json["data"]["status"] == "pending_review"
    assert db.session.get(Opportunity, oid).verification_status == "unverified"
    assert len(world.admin_a.get(f"/api/v1/opportunities/{oid}/history").json["data"]) > len(hist)


def test_withdraw_returns_to_draft(world):
    oid = oid_of(mk(world.admin_a))
    act(world.admin_a, oid, "submit")
    assert act(world.admin_a, oid, "withdraw").json["data"]["status"] == "draft"
    assert act(world.admin_a, oid, "withdraw").status_code == 409


# ------------------------------------------------------------------ role permissions
def test_reviewer_cannot_publish_or_archive_and_students_cannot_transition(world):
    oid = oid_of(mk(world.admin_a))
    drive(world.admin_a, world.rev_a, oid, "approved")
    assert act(world.rev_a, oid, "publish").status_code == 403
    assert act(world.admin_a, oid, "publish").status_code == 200
    assert act(world.rev_a, oid, "archive").status_code == 403
    for a in ("submit", "verify", "approve", "archive", "reject"):
        assert act(world.student, oid, a, "note here").status_code == 403, a
    assert act(world.anon, oid, "archive").status_code == 401
    assert act(world.admin_a, oid, "explode").status_code == 404


def test_cross_university_isolation(world):
    oid = oid_of(mk(world.admin_a))
    # a draft is invisible outside its scope
    for c in (world.anon, world.student, world.admin_b, world.rev_global):
        assert c.get(f"/api/v1/opportunities/{oid}").status_code == 404
        assert act(c, oid, "submit").status_code in (401, 404)
        assert c.patch(f"/api/v1/opportunities/{oid}", json={"summary": "x"}).status_code in (401, 403, 404)
    assert world.rev_a.get(f"/api/v1/opportunities/{oid}").status_code == 200
    assert world.sa.get(f"/api/v1/opportunities/{oid}").status_code == 200

    drive(world.admin_a, world.rev_a, oid, "published")
    # once public, another university's admin can read but not manage
    assert world.admin_b.get(f"/api/v1/opportunities/{oid}").status_code == 200
    assert act(world.admin_b, oid, "archive").status_code == 403
    assert act(world.admin_b, oid, "reject", "not yours to reject").status_code == 403
    assert world.admin_b.patch(f"/api/v1/opportunities/{oid}", json={"summary": "x"}).status_code == 403
    assert world.admin_b.delete(f"/api/v1/opportunities/{oid}").status_code == 403
    assert db.session.get(Opportunity, oid).status == "published"

    ids = lambda c: [i["id"] for i in c.get("/api/v1/opportunities/manage").json["data"]]  # noqa: E731
    assert oid in ids(world.admin_a) and oid in ids(world.sa)
    assert oid not in ids(world.admin_b) and oid not in ids(world.rev_global)


def test_organization_submissions_route_to_the_right_reviewers(world):
    A, B = world.A, world.B
    open_id = oid_of(mk(world.org, title="Org open to all"))
    only_a = oid_of(mk(world.org, title="Org only for A", eligible_university_ids=[A["uni"]]))
    a_and_b = oid_of(mk(world.org, title="Org for A and B", eligible_university_ids=[A["uni"], B["uni"]]))
    for i in (open_id, only_a, a_and_b):
        assert act(world.org, i, "submit").status_code == 200
    ids = lambda c: set(x["id"] for x in c.get("/api/v1/opportunities/manage?status=pending_review").json["data"])  # noqa: E731
    assert ids(world.rev_global) == {open_id, only_a, a_and_b}
    assert ids(world.admin_a) == ids(world.rev_a) == {only_a}
    assert ids(world.admin_b) == set()
    assert act(world.admin_b, only_a, "start_review").status_code == 404
    assert act(world.admin_a, only_a, "start_review").status_code == 200
    assert act(world.admin_a, a_and_b, "start_review").status_code == 404

    # open-to-all org submissions can only be published by a super administrator
    for step, who in (("start_review", world.rev_global), ("verify", world.rev_global), ("approve", world.rev_global)):
        assert act(who, open_id, step).status_code == 200, step
    assert act(world.rev_global, open_id, "publish").status_code == 403
    assert act(world.admin_a, open_id, "publish").status_code == 404
    assert act(world.sa, open_id, "publish").status_code == 200


# ------------------------------------------------------------------ editing
def test_edit_after_verification_requires_rereview(world):
    oid = oid_of(mk(world.admin_a))
    drive(world.admin_a, world.rev_a, oid, "published")
    r = world.admin_a.patch(f"/api/v1/opportunities/{oid}", json={"summary": "Nicer blurb"})
    assert r.json["data"]["status"] == "published" and r.json["data"]["verification_reset"] is False
    r = world.admin_a.patch(f"/api/v1/opportunities/{oid}", json={"application_url": "https://example.com/apply"})
    d = r.json["data"]
    assert d["verification_reset"] is True and d["status"] == "pending_review"
    assert d["verification_status"] == "unverified" and d["publication_status"] == "unpublished"
    assert world.anon.get(f"/api/v1/opportunities/{oid}").status_code == 404
    assert [h["action"] for h in world.admin_a.get(f"/api/v1/opportunities/{oid}/history").json["data"]][-1] == "edit_reverted"


def test_noop_patch_changes_nothing_and_writes_no_history(world):
    oid = oid_of(mk(world.admin_a))
    before = len(world.admin_a.get(f"/api/v1/opportunities/{oid}/history").json["data"])
    r = world.admin_a.patch(f"/api/v1/opportunities/{oid}", json={"title": "Fictional Summer Internship", "min_cgpa": None})
    assert r.status_code == 200 and r.json["data"]["changed_fields"] == []
    assert len(world.admin_a.get(f"/api/v1/opportunities/{oid}/history").json["data"]) == before


def test_patch_validates_merged_state_and_rejects_unknown_fields(world):
    oid = oid_of(mk(world.admin_a, max_cgpa=3.0))
    assert world.admin_a.patch(f"/api/v1/opportunities/{oid}", json={"min_cgpa": 3.8}).status_code == 422
    assert world.admin_a.patch(f"/api/v1/opportunities/{oid}", json={"status": "published"}).status_code == 422
    assert world.admin_a.patch(f"/api/v1/opportunities/{oid}", json={"title": None}).status_code == 422


def test_eligibility_lists_can_be_replaced_and_cleared(world):
    oid = oid_of(mk(world.admin_a, eligible_semesters=[5], eligible_degree_levels=["bachelors"]))
    d = world.admin_a.patch(f"/api/v1/opportunities/{oid}", json={"eligible_semesters": [6, 7]}).json["data"]
    assert d["eligible_semesters"] == [6, 7]
    d = world.admin_a.patch(f"/api/v1/opportunities/{oid}", json={"eligible_semesters": [], "eligible_degree_levels": None}).json["data"]
    assert d["eligible_semesters"] == [] and d["eligible_degree_levels"] == []


def test_archived_opportunities_cannot_be_edited(world):
    oid = oid_of(mk(world.admin_a))
    drive(world.admin_a, world.rev_a, oid, "archived")
    r = world.admin_a.patch(f"/api/v1/opportunities/{oid}", json={"summary": "x"})
    assert r.status_code == 409 and r.json["error"]["code"] == "not_editable"


def test_delete_only_drafts_and_rejected(world):
    oid = oid_of(mk(world.admin_a))
    assert world.admin_b.delete(f"/api/v1/opportunities/{oid}").status_code == 404
    assert world.admin_a.delete(f"/api/v1/opportunities/{oid}").status_code == 200
    assert world.admin_a.get(f"/api/v1/opportunities/{oid}").status_code == 404
    assert db.session.get(Opportunity, oid).deleted_at is not None  # soft delete
    pub = oid_of(mk(world.admin_a, title="Published one"))
    drive(world.admin_a, world.rev_a, pub, "published")
    r = world.admin_a.delete(f"/api/v1/opportunities/{pub}")
    assert r.status_code == 409 and r.json["error"]["code"] == "not_deletable"


def test_archive_rules(world):
    oid = oid_of(mk(world.admin_a))
    assert act(world.admin_a, oid, "archive").status_code == 409  # draft
    drive(world.admin_a, world.rev_a, oid, "published")
    assert act(world.admin_a, oid, "archive").status_code == 200
    assert db.session.get(Opportunity, oid).publication_status == "archived"
    assert act(world.admin_a, oid, "archive").status_code == 409


# ------------------------------------------------------------------ expiry
def test_expire_overdue_hides_and_records(world, app):
    o = add_opp("Soon over", owner_university_id=world.A["uni"], deadline=svc.today() + timedelta(days=1))
    keep = add_opp("Long way off", owner_university_id=world.A["uni"], deadline=svc.today() + timedelta(days=40))
    assert svc.expire_overdue(on=svc.today()) == []
    assert svc.expire_overdue(on=svc.today() + timedelta(days=2)) == [o.id]
    db.session.commit()
    row = db.session.get(Opportunity, o.id)
    assert row.status == "expired" and row.publication_status == "unpublished"
    assert db.session.get(Opportunity, keep.id).status == "published"
    assert world.anon.get(f"/api/v1/opportunities/{o.id}").status_code == 404
    assert world.admin_a.get(f"/api/v1/opportunities/{o.id}/history").json["data"][-1]["action"] == "expire"
    assert svc.expire_overdue(on=svc.today() + timedelta(days=2)) == []  # idempotent
    assert act(world.admin_a, o.id, "archive").status_code == 200  # expired can be archived
    out = app.test_cli_runner().invoke(args=["expire-opportunities"])
    assert "Expired 0 opportunities" in out.output


# ------------------------------------------------------------------ organizations & notifications
def test_organization_notifications_on_approve_reject_publish(world):
    org_user = User.query.filter_by(email="org@example.com").one()
    ok_id = oid_of(mk(world.org, title="Org one"))
    bad_id = oid_of(mk(world.org, title="Org two"))
    for i in (ok_id, bad_id):
        act(world.org, i, "submit")
        act(world.rev_global, i, "start_review")
    act(world.rev_global, ok_id, "verify")
    act(world.rev_global, ok_id, "approve")
    act(world.sa, ok_id, "publish")
    act(world.rev_global, bad_id, "reject", "Not a real programme")
    notes = Notification.query.filter_by(user_id=org_user.id).all()
    by_type = {n.type: n for n in notes}
    assert set(by_type) == {"opportunity_approved", "opportunity_published", "opportunity_rejected"}
    assert "Not a real programme" in by_type["opportunity_rejected"].body
    assert by_type["opportunity_published"].opportunity_id == ok_id
    assert Notification.query.filter(Notification.user_id != org_user.id).count() == 0  # nobody else notified


def test_history_is_visible_only_to_owner_and_scoped_staff(world):
    oid = oid_of(mk(world.org, title="Org history"))
    act(world.org, oid, "submit")
    url = f"/api/v1/opportunities/{oid}/history"
    for c in (world.org, world.rev_global, world.sa):
        assert c.get(url).status_code == 200
    for c in (world.org2, world.student, world.admin_a, world.anon):
        assert c.get(url).status_code == 404


# ---- duplicate detection ignores case, punctuation, spacing, a leading "the" and years -------------------------------
def test_normalise_title_ignores_noise():
    from app.services.opportunities import normalise_title as n
    assert n("The Python  Internship (2027)!") == n("python internship") == "python internship"
    assert n("Data Science 2026") != n("Data Engineering 2026")
    assert n("") == "" and n("2027") == ""


def test_duplicate_detection_uses_the_normalised_title(world):
    from app.services.opportunities import _find_duplicate
    existing = add_opp("Python Internship", "internship", provider_name="Acme Labs")
    assert _find_duplicate("the PYTHON internship 2027!", "acme labs").id == existing.id
    assert _find_duplicate("Python Internship", "Another Provider") is None
    assert _find_duplicate("Python Internship", "Acme Labs", exclude_id=existing.id) is None
    assert _find_duplicate("Java Internship", "Acme Labs") is None
