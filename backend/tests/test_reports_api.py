"""Report exports: scoping per role, formats, date ranges, formula-injection safety, audit and rate limiting."""
import csv
import io
import zipfile

import pytest

from app.extensions import db
from app.models import AuditLog

from .opp_helpers import act, add_opp, drive, mk, world  # noqa: F401

R = "/api/v1/reports"


def _rows(resp):
    assert resp.status_code == 200, resp.get_data(as_text=True)[:300]
    text = resp.get_data(as_text=True).lstrip("\ufeff")
    return list(csv.reader(io.StringIO(text)))


def _json(c, key, qs=""):
    r = c.get(f"{R}/{key}?format=json{qs}")
    assert r.status_code == 200, r.json
    d = r.json["data"]
    return d["columns"], [dict(zip(d["columns"], row)) for row in d["rows"]], d


def _setup(world):
    own = mk(world.admin_a, title="Alpha scholarship", category="scholarship").json["data"]["id"]
    drive(world.admin_a, world.rev_a, own, "published")
    other = mk(world.admin_b, title="Beta workshop", category="workshop").json["data"]["id"]
    drive(world.admin_b, world.sa, other, "published")
    org_o = mk(world.org, title="Org internship").json["data"]["id"]
    act(world.org, org_o, "submit")
    return own, other, org_o


def test_catalogue_lists_only_reports_for_the_role(world):
    def keys(c): return {r["key"] for r in c.get(R).json["data"]}
    assert keys(world.student) == {"my-applications", "my-saved"}
    assert keys(world.org) == {"opportunities"}
    assert keys(world.rev_a) == {"opportunities", "review-history", "reviewer-workload"}
    assert keys(world.admin_a) == {"opportunities", "review-history", "reviewer-workload", "student-engagement"}
    assert keys(world.sa) == {"opportunities", "review-history", "reviewer-workload", "student-engagement", "organizations", "platform-summary"}
    assert world.anon.get(R).status_code == 401


def test_csv_download_headers_and_content(world):
    _setup(world)
    r = world.sa.get(f"{R}/opportunities")
    assert r.headers["Content-Type"].startswith("text/csv") and r.headers["Cache-Control"] == "no-store"
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["Content-Disposition"].startswith('attachment; filename="edupath-opportunities-') and r.headers["Content-Disposition"].endswith('.csv"')
    assert r.get_data().startswith(b"\xef\xbb\xbf")                       # BOM for Excel
    rows = _rows(r)
    assert rows[0][:5] == ["id", "title", "category", "provider", "status"] and len(rows) == 4
    assert r.headers["X-Report-Rows"] == "3"


def test_excel_download_is_a_real_workbook(world):
    _setup(world)
    r = world.sa.get(f"{R}/opportunities?format=xlsx")
    assert r.status_code == 200 and "spreadsheetml" in r.headers["Content-Type"] and r.headers["Content-Disposition"].endswith('.xlsx"')
    assert zipfile.ZipFile(io.BytesIO(r.get_data())).testzip() is None
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(r.get_data())).active
    values = [[c.value for c in row] for row in ws.iter_rows()]
    assert values[0][1] == "title" and {v[1] for v in values[1:]} == {"Alpha scholarship", "Beta workshop", "Org internship"}


def test_university_admin_sees_only_their_university(world):
    own, other, _ = _setup(world)
    _, rows, _ = _json(world.admin_a, "opportunities")
    assert {r["title"] for r in rows} == {"Alpha scholarship"}
    _, rows, _ = _json(world.admin_b, "opportunities")
    assert {r["title"] for r in rows} == {"Beta workshop"}
    _, rows, _ = _json(world.admin_a, "review-history")
    assert rows and {r["title"] for r in rows} == {"Alpha scholarship"}
    assert all("Beta" not in str(r) for r in rows)


def test_organization_sees_only_its_own_and_only_aggregates(world):
    own, other, org_o = _setup(world)
    world.student.post("/api/v1/saved", json={"opportunity_id": own})
    pub = add_opp("Org published", organization_id=world.org_id)
    world.student.post("/api/v1/saved", json={"opportunity_id": pub.id})
    world.student.post("/api/v1/applications", json={"opportunity_id": pub.id})
    cols, rows, _ = _json(world.org, "opportunities")
    assert {r["title"] for r in rows} == {"Org internship", "Org published"}
    mine = next(r for r in rows if r["title"] == "Org published")
    assert (mine["saved_by_students"], mine["tracked_by_students"]) == (1, 1)
    assert not any(c in cols for c in ("user", "student", "email", "full_name", "user_id"))
    assert "stud@example.com" not in world.org.get(f"{R}/opportunities").get_data(as_text=True)
    assert {r["title"] for r in _json(world.org2, "opportunities")[1]} == set()


def test_students_export_only_their_own_tracker_and_bookmarks(world):
    pub = add_opp("Mine", category="scholarship")
    add_opp("Not mine", category="workshop")
    world.student.post("/api/v1/saved", json={"opportunity_id": pub.id})
    t = world.student.post("/api/v1/applications", json={"opportunity_id": pub.id, "status": "applied", "notes": "Sent CV"}).json["data"]
    other = world.app_client = None  # (second student registered below)
    from .conftest import student_payload
    c2 = world.student.application.test_client()
    assert c2.post("/api/v1/auth/register", json=student_payload(world.A, email="second@example.com")).status_code == 201
    c2.post("/api/v1/applications", json={"opportunity_id": add_opp("Second's", category="job").id, "notes": "private note"})
    _, rows, _ = _json(world.student, "my-applications")
    assert [r["title"] for r in rows] == ["Mine"] and rows[0]["notes"] == "Sent CV" and rows[0]["status_self_reported"] == "applied"
    assert "private note" not in world.student.get(f"{R}/my-applications").get_data(as_text=True)
    assert [r["title"] for r in _json(world.student, "my-saved")[1]] == ["Mine"]
    assert [r["title"] for r in _json(c2, "my-applications")[1]] == ["Second's"]


def test_student_engagement_is_aggregate_only_and_scoped(world):
    pub = add_opp("Pop", category="scholarship")
    world.student.post("/api/v1/saved", json={"opportunity_id": pub.id})
    world.student.post("/api/v1/applications", json={"opportunity_id": pub.id, "status": "applied"})
    cols, rows, _ = _json(world.admin_a, "student-engagement")
    assert len(rows) == 1 and rows[0]["students"] == 1 and rows[0]["saved_opportunities"] == 1 and rows[0]["self_reported_applied_or_later"] == 1
    assert not any(k in cols for k in ("email", "full_name", "cgpa", "user_id"))
    assert "stud@example.com" not in world.admin_a.get(f"{R}/student-engagement").get_data(as_text=True)
    assert _json(world.admin_b, "student-engagement")[1] == []                # university B has no students
    assert len(_json(world.sa, "student-engagement")[1]) == 1


def test_reviewer_workload_and_review_history_are_scoped_to_the_viewer(world):
    own, other, _ = _setup(world)
    _, rows, _ = _json(world.rev_a, "reviewer-workload")
    assert len(rows) == 1 and rows[0]["verified"] == 1 and rows[0]["reviews_started"] == 1
    hist = _json(world.rev_a, "review-history")[1]
    assert hist and {h["title"] for h in hist} == {"Alpha scholarship"} and {h["action"] for h in hist} <= {"start_review", "verify", "approve", "reject"}
    # the university admin sees every staff member who acted in the university; the super admin sees everyone
    assert len(_json(world.admin_a, "reviewer-workload")[1]) >= 1
    names = {r["staff_member"] for r in _json(world.sa, "reviewer-workload")[1]}
    assert len(names) >= 2


def test_super_admin_platform_reports(world):
    _setup(world)
    cols, rows, _ = _json(world.sa, "platform-summary")
    metrics = {r["metric"]: r["value"] for r in rows}
    assert cols == ["metric", "value"] and metrics["opportunities_published"] == 2 and metrics["users_student"] == 1
    orgs = {r["name"]: r for r in _json(world.sa, "organizations")[1]}
    assert orgs["Verified Labs"]["verification_status"] == "verified" and orgs["Verified Labs"]["opportunities"] == 1


@pytest.mark.parametrize("who,key", [("student", "opportunities"), ("student", "organizations"), ("org", "review-history"),
                                     ("org", "platform-summary"), ("rev_a", "student-engagement"), ("rev_a", "organizations"),
                                     ("admin_a", "organizations"), ("admin_a", "platform-summary"), ("admin_a", "my-applications"),
                                     ("sa", "my-applications")])
def test_a_role_cannot_run_a_report_it_is_not_offered(world, who, key):
    for fmt in ("csv", "xlsx", "json"):
        r = getattr(world, who).get(f"{R}/{key}?format={fmt}")
        assert r.status_code == 403, (who, key, fmt, r.status_code)
        assert b"edupath" not in r.get_data()[:50].lower() or r.is_json                   # no file leaked
    assert getattr(world, "anon").get(f"{R}/{key}").status_code == 401


def test_date_range_filters_and_validation(world):
    _setup(world)
    assert len(_json(world.sa, "opportunities", "&from=2000-01-01&to=2100-01-01")[1]) == 3
    assert _json(world.sa, "opportunities", "&from=2000-01-01&to=2000-12-31")[1] == []
    assert _json(world.sa, "opportunities", "&from=2100-01-01")[1] == []
    for qs in ("from=2026-13-01", "to=yesterday", "from=2026-02-01&to=2026-01-01"):
        assert world.sa.get(f"{R}/opportunities?{qs}").status_code == 422, qs
    assert world.sa.get(f"{R}/opportunities?format=pdf").status_code == 422
    assert world.sa.get(f"{R}/nope").status_code == 404


def test_formula_injection_is_neutralised_in_csv_and_excel(world):
    evil = ["=HYPERLINK(\"http://evil.example\",\"x\")", "+1+1", "-2+3", "@SUM(1,1)", "\t=1+1"]
    for i, t in enumerate(evil):
        add_opp(t if len(t) > 3 else t + " title", category="job", provider_name=None)
    rows = _rows(world.sa.get(f"{R}/opportunities"))
    titles = [r[1] for r in rows[1:]]
    assert len(titles) == 5 and all(t.startswith("'") for t in titles), titles
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(world.sa.get(f"{R}/opportunities?format=xlsx").get_data())).active
    for row in list(ws.iter_rows())[1:]:
        assert row[1].data_type == "s", (row[1].value, row[1].data_type)      # stored as text, never as a formula ('f')
    raw = zipfile.ZipFile(io.BytesIO(world.sa.get(f"{R}/opportunities?format=xlsx").get_data()))
    assert b"<f>" not in b"".join(raw.read(n) for n in raw.namelist() if n.startswith("xl/worksheets/"))
    # header cells and values in JSON are left as is (JSON is not opened in a spreadsheet)
    assert any(r["title"].startswith("=") for r in _json(world.sa, "opportunities")[1])


def test_unicode_survives_in_csv_and_excel(world):
    add_opp("اسکالرشپ برائے طلباء", category="scholarship")
    assert "اسکالرشپ برائے طلباء" in world.sa.get(f"{R}/opportunities").get_data().decode("utf-8-sig")
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(world.sa.get(f"{R}/opportunities?format=xlsx").get_data())).active
    assert ws.cell(2, 2).value == "اسکالرشپ برائے طلباء"


def test_every_export_is_audited_without_data(world):
    _setup(world)
    world.sa.get(f"{R}/opportunities?from=2020-01-01")
    log = AuditLog.query.filter_by(action="report.exported").one()
    assert log.detail["report"] == "opportunities" and log.detail["rows"] == 3 and log.detail["from"] == "2020-01-01"
    assert "Alpha" not in str(log.detail)


def test_truncation_is_reported(world, monkeypatch):
    monkeypatch.setattr("app.services.reports.MAX_ROWS", 2)
    _setup(world)
    r = world.sa.get(f"{R}/opportunities")
    assert r.headers["X-Report-Truncated"] == "true" and r.headers["X-Report-Rows"] == "2" and len(_rows(r)) == 3
    assert _json(world.sa, "opportunities")[2]["truncated"] is True


@pytest.fixture()
def export_limited():
    """Enable the limiter *before* the app is built (it creates no storage when disabled). Login and registration
    stay generous so the ``world`` fixture is not throttled; only exports are tight. List this fixture before
    ``world``. (One app per test: a second app on the same MySQL database would deadlock teardown on metadata locks.)"""
    from app.config import TestingConfig as T
    keys = ("RATELIMIT_ENABLED", "RATELIMIT_LOGIN", "RATELIMIT_REGISTER", "RATELIMIT_PASSWORD_RESET",
            "RATELIMIT_EXPORT")
    saved = {k: getattr(T, k) for k in keys}
    T.RATELIMIT_ENABLED = True
    T.RATELIMIT_LOGIN = T.RATELIMIT_REGISTER = T.RATELIMIT_PASSWORD_RESET = "10000 per minute"
    T.RATELIMIT_EXPORT = "3 per hour"
    yield
    for k, v in saved.items():
        setattr(T, k, v)


def test_export_downloads_are_rate_limited(export_limited, world):
    codes = [world.sa.get(f"{R}/platform-summary").status_code for _ in range(5)]
    assert codes == [200, 200, 200, 429, 429], codes
    # the budget is per endpoint family: JSON preview of the catalogue is not an export
    assert world.sa.get(R).status_code == 200
