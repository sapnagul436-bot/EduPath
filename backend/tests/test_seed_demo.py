"""The demo seed builds a coherent, browsable system through the real API."""
import pytest

from app.extensions import db
from app.models import Faculty, OpportunityCategory, Department, DegreeProgramme, Notification, Opportunity, University, User
from app.seed_demo import DEMO_PASSWORD, OPPS, STUDENTS, seed_demo
from app.services.opportunities import is_public


# NOTE: this module-scoped fixture owns the database for the whole file. No test in this file may also use the
# function-scoped ``app`` fixture: on a real server (MySQL) that would be a second app on the same database, and its
# teardown would wait forever on this fixture's open transaction. Tests that need an empty database live in
# test_seed_demo_safety.py.
@pytest.fixture(scope="module")
def seeded():
    from app import create_app
    from app.extensions import db as _db
    app = create_app("testing")
    with app.app_context():
        _db.create_all()
        stats = seed_demo()
        yield app, stats
        _db.session.remove()
        _db.drop_all()


def test_counts_meet_the_specification(seeded):
    app, s = seeded
    assert s["universities"] == 5 and s["students"] == 16 and s["staff"] >= 8
    assert University.query.count() == 5 and Department.query.count() >= 25 and DegreeProgramme.query.count() >= 20
    assert len(OPPS) >= 30 and sum(1 for o in Opportunity.query if is_public(o)) == s["published"] >= 30


def test_every_category_has_a_published_sample_and_faculties_exist(seeded):
    published = {o.category.slug for o in Opportunity.query.filter_by(status="published")}
    assert published == {c.slug for c in OpportunityCategory.query.all()} and len(published) == 20
    assert Faculty.query.count() >= 15 and Department.query.filter(Department.faculty_id.is_(None)).count() == 0
    uetm = University.query.filter_by(short_name="UETM").one()
    assert Faculty.query.filter_by(university_id=uetm.id).count() >= 3


def test_every_workflow_state_is_present_and_published_ones_are_verified(seeded):
    states = {o.status for o in Opportunity.query}
    assert {"draft", "pending_review", "under_review", "verified", "published", "archived"} <= states
    assert all(o.verification_status == "verified" for o in Opportunity.query.filter_by(status="published"))


def test_samples_are_labelled_and_use_reserved_example_links(seeded):
    for o in Opportunity.query:
        assert o.title.startswith("Sample") and "not a real offer" in o.description
        assert o.source_url.startswith("https://example.com/") and o.application_url.startswith("https://example.com/")


def test_every_student_gets_recommendations_across_disciplines(seeded):
    app, _ = seeded
    for row in STUDENTS:
        c = app.test_client()
        assert c.post("/api/v1/auth/login", json={"email": row[1], "password": DEMO_PASSWORD}).status_code == 200
        r = c.get("/api/v1/recommendations?limit=5")
        assert r.status_code == 200 and len(r.json["data"]) >= 1, row[1]


def test_demo_activity_exists_and_is_honest(seeded):
    u = User.query.filter_by(email="ayesha.khan@example.com").one()
    assert Notification.query.filter_by(user_id=u.id).count() >= 1
    from app.models import ApplicationTracker
    assert ApplicationTracker.query.filter_by(user_id=u.id).count() == 1


def test_staff_can_sign_in_and_review_queues_have_work(seeded):
    app, _ = seeded
    rev = app.test_client()
    assert rev.post("/api/v1/auth/login", json={"email": "reviewer.global@example.com", "password": DEMO_PASSWORD}).status_code == 200
    r = rev.get("/api/v1/opportunities/manage?status=pending_review")
    assert r.status_code == 200 and len(r.json["data"]) >= 2


def test_seeding_twice_is_refused_and_changes_nothing(seeded):
    before = Opportunity.query.count()
    with pytest.raises(RuntimeError, match="already exists"):
        seed_demo()
    assert Opportunity.query.count() == before


def _login(app, email):
    c = app.test_client()
    assert c.post("/api/v1/auth/login", json={"email": email, "password": DEMO_PASSWORD}).status_code == 200
    return c


def test_every_university_administrator_scope_is_exercised_by_the_demo(seeded):
    """The scoping rule can only be demonstrated if a university admin has items to manage, and only their own."""
    app, _ = seeded
    sup = _login(app, "superadmin@example.com").get("/api/v1/opportunities/manage?per_page=100").json["data"]
    admin = _login(app, "admin.uetm@example.com")
    mine = admin.get("/api/v1/opportunities/manage?per_page=100").json["data"]
    assert 8 <= len(mine) < len(sup)
    assert {"published", "pending_review", "under_review", "verified", "draft"} <= {o["status"] for o in mine}
    assert all(o["id"] in {x["id"] for x in sup} for o in mine)
    # something owned by another university is invisible (404), never merely forbidden
    other = next(o for o in sup if o["title"] == "Sample NUST Graduate Fellowship")
    nust_unpublished = next(o for o in sup if o["title"].startswith("Sample UOP Draft"))
    assert admin.get(f"/api/v1/opportunities/{nust_unpublished['id']}").status_code == 404
    assert other["id"] not in {x["id"] for x in mine}
    # the UETM-only organization items are manageable by UETM staff, and a global reviewer cannot see university-owned items
    assert any("(UETM only)" in o["title"] for o in mine)
    glob = _login(app, "reviewer.global@example.com").get("/api/v1/opportunities/manage?per_page=100").json["data"]
    assert not any(o["title"] == "Sample UETM Merit Scholarship" for o in glob)


def test_university_staff_can_run_the_whole_workflow_on_their_own_items(seeded):
    app, _ = seeded
    admin = _login(app, "admin.uetm@example.com")
    rows = admin.get("/api/v1/opportunities/manage?per_page=100").json["data"]
    verified = next(o for o in rows if o["status"] == "verified" and "Alumni" in o["title"])
    assert {"approve", "reject"} <= set(verified["allowed_actions"]) and "publish" not in verified["allowed_actions"]
