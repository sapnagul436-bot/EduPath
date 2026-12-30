"""Shared helpers for opportunity tests: a populated 'world' of users plus direct-DB opportunity seeding."""
from datetime import timedelta
from types import SimpleNamespace

import pytest

from app.extensions import db
from app.models import Opportunity, Organization, OpportunityCategory
from app.models.base import utcnow
from app.models.opportunity import (OpportunityEligibleDegreeLevel, OpportunityEligibleDepartment,
                                    OpportunityEligibleProgramme, OpportunityEligibleSemester,
                                    OpportunityEligibleUniversity)
from app.services import opportunities as svc

from .conftest import login, make_user, student_payload

PW = "Passw0rdX"


def client_for(app, email):
    c = app.test_client()
    r = login(c, email)
    assert r.status_code == 200, r.json
    return c


def opp_payload(**over):
    p = dict(title="Fictional Summer Internship", category="internship", provider_name="Example Corp",
             description="A fictional sample internship used only for automated tests.",
             source_url="https://example.com/internship",
             deadline=(svc.today() + timedelta(days=30)).isoformat())
    p.update(over)
    return p


def mk(client, **over):
    """Create via API and return the response."""
    return client.post("/api/v1/opportunities", json=opp_payload(**over))


def act(client, oid, action, note=None):
    return client.post(f"/api/v1/opportunities/{oid}/{action}", json={"note": note} if note else {})


def drive(admin, reviewer, oid, to="published"):
    """Walk an opportunity through the workflow up to ``to``."""
    steps = ["submit", "start_review", "verify", "approve", "publish", "archive"]
    who = {"submit": admin, "start_review": reviewer, "verify": reviewer, "approve": admin,
           "publish": admin, "archive": admin}
    for s in steps:
        r = act(who[s], oid, s)
        assert r.status_code == 200, (s, r.json)
        if r.json["data"]["status"] == to:
            return r
    raise AssertionError(f"never reached {to}")


def add_opp(title, category="internship", status="published", unis=(), depts=(), progs=(), levels=(), sems=(),
            req=(), pref=(), owner_university_id=None, organization_id=None, created_by=None, **kw):
    """Insert directly (bypassing the API) for search/scoping tests."""
    cat = OpportunityCategory.query.filter_by(slug=category).one()
    published = status == "published"
    pub_status = kw.pop("publication_status", None)
    o = Opportunity(
        title=title, category_id=cat.id, status=status, description=kw.pop("description", "A fictional description for tests."),
        source_url=kw.pop("source_url", "https://example.com/x"),
        deadline=kw.pop("deadline", svc.today() + timedelta(days=30)),
        verification_status=kw.pop("verification_status", "verified" if status in ("published", "verified", "approved") else "unverified"),
        publication_status="published" if published else (pub_status or "unpublished"),
        published_at=kw.pop("published_at", utcnow() if published else None),
        verified_at=utcnow() if status in ("published", "verified", "approved") else None,
        owner_university_id=owner_university_id, organization_id=organization_id, created_by=created_by, **kw)
    db.session.add(o)
    db.session.flush()
    o.eligible_universities = [OpportunityEligibleUniversity(university_id=i) for i in unis]
    o.eligible_departments = [OpportunityEligibleDepartment(department_id=i) for i in depts]
    o.eligible_programmes = [OpportunityEligibleProgramme(programme_id=i) for i in progs]
    o.eligible_degree_levels = [OpportunityEligibleDegreeLevel(degree_level=i) for i in levels]
    o.eligible_semesters = [OpportunityEligibleSemester(semester=i) for i in sems]
    if req or pref:
        svc._set_skills(o, list(req), list(pref))
    db.session.commit()
    return o


@pytest.fixture()
def world(app, academic):
    """Users of every role across two universities (A, B) plus a verified and an unverified organization."""
    A, B = academic["a"], academic["b"]
    make_user("sa@example.com", "super_admin")
    make_user("admin_a@example.com", "university_admin", university_id=A["uni"])
    make_user("admin_b@example.com", "university_admin", university_id=B["uni"])
    make_user("rev_global@example.com", "reviewer")
    make_user("rev_a@example.com", "reviewer", university_id=A["uni"])

    cs = app.test_client()
    r = cs.post("/api/v1/auth/register", json=student_payload(A, email="stud@example.com", skills=["Python", "SQL"],
                                                              interests=["AI"], cgpa=3.2))
    assert r.status_code == 201, r.json

    orgs = {}
    for key, name in (("org", "Verified Labs"), ("org2", "Unverified Labs")):
        c = app.test_client()
        r = c.post("/api/v1/auth/register-organization", json=dict(
            contact_name="Org Person", email=f"{key}@example.com", password=PW, organization_name=name,
            evidence_url="https://example.com/about"))
        assert r.status_code == 201, r.json
        orgs[key] = (c, r.json["data"]["organization"]["id"])
    verified = db.session.get(Organization, orgs["org"][1])
    verified.verification_status = "verified"
    db.session.commit()

    return SimpleNamespace(
        A=A, B=B, student=cs,
        sa=client_for(app, "sa@example.com"), admin_a=client_for(app, "admin_a@example.com"),
        admin_b=client_for(app, "admin_b@example.com"), rev_global=client_for(app, "rev_global@example.com"),
        rev_a=client_for(app, "rev_a@example.com"),
        org=orgs["org"][0], org_id=orgs["org"][1], org2=orgs["org2"][0], org2_id=orgs["org2"][1],
        anon=app.test_client())
