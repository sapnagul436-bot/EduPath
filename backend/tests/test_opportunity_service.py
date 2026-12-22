"""Service-level tests: scoping consistency, transition table, change detection."""
import pytest

from app.extensions import db
from app.models import Opportunity, OpportunityReviewHistory, User
from app.models.base import OpportunityStatus
from app.schemas.opportunity import OpportunityCreateIn, OpportunityPatchIn
from app.services import opportunities as svc

from .opp_helpers import add_opp, opp_payload, world  # noqa: F401


def user(email):
    return User.query.filter_by(email=email).one()


def test_scope_clause_matches_python_predicate_for_every_role(world):
    A, B = world.A["uni"], world.B["uni"]
    org_id = world.org_id
    add_opp("Owned by A", status="draft", owner_university_id=A)
    add_opp("Owned by B", status="draft", owner_university_id=B)
    add_opp("Org open", status="pending_review", organization_id=org_id)
    add_opp("Org only A", status="pending_review", organization_id=org_id, unis=[A])
    add_opp("Org A and B", status="pending_review", organization_id=org_id, unis=[A, B])
    add_opp("Other org", status="pending_review", organization_id=world.org2_id)
    add_opp("Nobody", status="draft")
    opps = Opportunity.query.all()
    for email in ("sa@example.com", "admin_a@example.com", "admin_b@example.com", "rev_global@example.com",
                  "rev_a@example.com", "org@example.com", "org2@example.com", "stud@example.com"):
        u = user(email)
        clause = svc.scope_clause(u)
        sql_ids = {o.id for o in (Opportunity.query if clause is None else Opportunity.query.filter(clause))}
        if u.role_name == "organization":
            expected = {o.id for o in opps if svc.is_owner(u, o)}
        else:
            expected = {o.id for o in opps if svc.can_manage(u, o)}
        assert sql_ids == expected, email


@pytest.mark.parametrize("action", list(svc.TRANSITIONS))
def test_every_transition_rejects_states_outside_its_source_set(world, action):
    sa = user("sa@example.com")
    for status in OpportunityStatus.ALL:
        if status in svc.TRANSITIONS[action]["frm"]:
            continue
        o = add_opp(f"{action}-{status}", status=status, owner_university_id=world.A["uni"])
        with pytest.raises(svc.WorkflowError) as e:
            svc.transition(sa, o, action, "note text")
        assert e.value.status == 409 and e.value.code == "invalid_transition", (action, status)
        assert o.status == status  # untouched


def test_allowed_actions_by_role_and_state(world):
    o = add_opp("Pending thing", status="pending_review", owner_university_id=world.A["uni"],
                verification_status="unverified", publication_status="unpublished")
    assert set(svc.allowed_actions(user("sa@example.com"), o)) == {"withdraw", "start_review", "reject"}
    assert set(svc.allowed_actions(user("rev_a@example.com"), o)) == {"withdraw", "start_review", "reject"}
    assert svc.allowed_actions(user("admin_b@example.com"), o) == []
    assert svc.allowed_actions(user("stud@example.com"), o) == []
    assert svc.allowed_actions(None, o) == []


def test_only_approved_and_verified_can_publish(world):
    sa = user("sa@example.com")
    ok = add_opp("Ready", status="approved", owner_university_id=world.A["uni"])
    row = svc.transition(sa, ok, "publish")
    assert (ok.status, ok.publication_status, row.to_status) == ("published", "published", "published")
    assert ok.published_at is not None
    db.session.commit()


def test_create_and_noop_update_service(world):
    u = user("admin_a@example.com")
    opp = svc.create(u, OpportunityCreateIn(**opp_payload(required_skills=["Python"], eligible_semesters=[5])))
    db.session.commit()
    assert opp.owner_university_id == world.A["uni"] and opp.status == "draft"
    n = OpportunityReviewHistory.query.filter_by(opportunity_id=opp.id).count()
    _, info = svc.update(u, opp, OpportunityPatchIn(required_skills=["python"], eligible_semesters=[5]))
    assert info == {"changed": [], "reverted": False}
    assert OpportunityReviewHistory.query.filter_by(opportunity_id=opp.id).count() == n
    _, info = svc.update(u, opp, OpportunityPatchIn(eligible_semesters=[5, 6], summary="hi"))
    assert info["changed"] == ["eligible_semesters", "summary"]


def test_workflow_error_carries_http_metadata():
    e = svc.WorkflowError("nope", 409, "invalid_transition", [{"field": "x"}])
    assert (e.status, e.code, e.message, e.details) == (409, "invalid_transition", "nope", [{"field": "x"}])
