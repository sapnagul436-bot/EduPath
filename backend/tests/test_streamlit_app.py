"""Streamlit analytics app: the API client, the pure shaping functions and the UI script itself.

The client is exercised against the real Flask app through an in-process transport, so these tests prove the
Streamlit app only ever sees what the server's own role scoping allows.
"""
import os
import sys

import pytest

from .opp_helpers import add_opp, world  # noqa: F401

SA_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "streamlit_app")
sys.path.insert(0, os.path.abspath(SA_DIR))

import analytics as A  # noqa: E402
from edupath_client import ApiError, EduPathClient  # noqa: E402


def transport_for(app):
    """requests-style transport over a Flask test client (cookies kept, like a browser session)."""
    c = app.test_client()

    def call(method, path, *, json=None, params=None, headers=None):
        r = c.open(path, method=method, json=json, query_string=params, headers=headers or {})
        return r.status_code, r.get_data(), dict(r.headers)
    return call


def signed_in(app, email):
    cl = EduPathClient("http://test", transport=transport_for(app))
    cl.login(email, "Passw0rdX")
    return cl


@pytest.fixture()
def data(world):
    add_opp("Published A", category="internship", unis=[world.A["uni"]])
    add_opp("Published B", category="scholarship", unis=[world.B["uni"]])
    return world


# --- client -------------------------------------------------------------------------------------
def test_login_failures_are_api_errors(app, data):
    cl = EduPathClient("http://test", transport=transport_for(app))
    with pytest.raises(ApiError) as e:
        cl.login("sa@example.com", "wrong-password")
    assert e.value.status == 401
    with pytest.raises(ApiError):
        cl.login("", "")


def test_unreachable_api_is_a_clear_error():
    cl = EduPathClient("http://127.0.0.1:9")  # nothing listens on the discard port
    with pytest.raises(ApiError) as e:
        cl.login("a@b.co", "x")
    assert "Cannot reach" in str(e.value) and e.value.status == 0


def test_students_cannot_read_analytics_or_reports(app, data):
    cl = signed_in(app, "stud@example.com")
    for call in (cl.overview, lambda: cl.report("platform-summary")):
        with pytest.raises(ApiError) as e:
            call()
        assert e.value.status == 403


def test_anonymous_client_gets_401(app, data):
    cl = EduPathClient("http://test", transport=transport_for(app))
    with pytest.raises(ApiError) as e:
        cl.overview()
    assert e.value.status == 401


def test_overview_is_scoped_by_the_server(app, data):
    sa, ad = signed_in(app, "sa@example.com").overview(), signed_in(app, "admin_a@example.com").overview()
    assert sa["role"] == "super_admin" and ad["role"] == "university_admin"
    assert sa["opportunities"]["total"] > ad["opportunities"]["total"]  # admin A never sees university B's item
    assert "users" in sa and "users" not in ad


def test_reports_scoped_and_export_round_trip(app, data):
    cl = signed_in(app, "admin_a@example.com")
    cat = {r["key"] for r in cl.catalogue()}
    assert "opportunities" in cat and "platform-summary" not in cat
    titles = [dict(zip(r and cl.report("opportunities")["columns"], r)).get("title")
              for r in cl.report("opportunities")["rows"]]
    assert "Published A" in titles and "Published B" not in titles
    body, name, truncated = cl.export("opportunities", "csv")
    assert name.startswith("edupath-opportunities-") and name.endswith(".csv") and not truncated
    assert b"Published A" in body and b"Published B" not in body
    xbody, xname, _ = cl.export("opportunities", "xlsx")
    assert xbody[:2] == b"PK" and xname.endswith(".xlsx")
    with pytest.raises(ApiError):
        cl.export("opportunities", "pdf")
    with pytest.raises(ApiError) as e:
        cl.report("platform-summary")
    assert e.value.status == 403


def test_date_range_is_passed_through(app, data):
    cl = signed_in(app, "sa@example.com")
    assert cl.report("opportunities", "2000-01-01", "2000-01-02")["rows"] == []
    assert cl.report("opportunities")["rows"]
    with pytest.raises(ApiError):
        cl.report("opportunities", "2026-12-31", "2026-01-01")


# --- pure shaping -------------------------------------------------------------------------------
def test_shaping_handles_every_role_payload(app, data):
    for email in ("sa@example.com", "admin_a@example.com", "rev_global@example.com", "org@example.com"):
        ov = signed_in(app, email).overview()
        k = A.kpis(ov)
        assert k and all(len(x) == 3 for x in k)
        for fn in (A.status_frame, A.category_frame, A.department_frame, A.degree_frame, A.tracker_frame,
                   A.recommendations_frame, A.top_saved_frame):
            assert fn(ov) is not None
    assert A.kpis({}) == []
    assert "self-reported" in A.tracker_note({})


def test_filter_frame_only_narrows():
    import pandas as pd
    df = pd.DataFrame({"title": ["Alpha", "Beta", "alphabet"], "status": ["published", "draft", "published"]})
    assert len(A.filter_frame(df)) == 3
    assert list(A.filter_frame(df, text="alpha")["title"]) == ["Alpha", "alphabet"]
    assert list(A.filter_frame(df, column="status", value="draft")["title"]) == ["Beta"]
    assert A.filter_frame(df, text="zzz").empty
    assert len(A.filter_frame(df, column="nope", value="x")) == 3  # unknown column cannot widen or break
    assert A.filter_frame(df.iloc[0:0], text="a").empty


# --- the Streamlit script itself ----------------------------------------------------------------
def _run(app, email, password="Passw0rdX"):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(os.path.join(SA_DIR, "app.py"), default_timeout=30)
    at.session_state["client_factory"] = lambda: EduPathClient("http://test", transport=transport_for(app))
    at.run()
    at.text_input[0].set_value(email)
    at.text_input[1].set_value(password)
    at.button[0].click()
    at.run()
    return at


def test_ui_signs_in_staff_and_renders_overview_and_reports(app, data):
    at = _run(app, "sa@example.com")
    assert not at.exception
    labels = [m.label for m in at.metric]
    assert "Published opportunities" in labels and "Students" in labels
    assert [t.label for t in at.tabs] == ["Overview", "Reports"]
    assert any("self-reported" in i.value for i in at.info)
    assert at.selectbox[0].options  # report catalogue loaded from the API
    assert any(b.label == "Sign out" for b in at.sidebar.button)


def test_ui_scope_for_university_admin(app, data):
    at = _run(app, "admin_a@example.com")
    assert not at.exception
    assert "Published opportunities" in [m.label for m in at.metric]
    assert "Platform summary" not in at.selectbox[0].options


def test_ui_refuses_students_and_bad_passwords(app, data):
    at = _run(app, "stud@example.com")
    assert not at.exception
    assert any("staff accounts" in e.value for e in at.error) and not at.metric
    at = _run(app, "sa@example.com", "wrong-password")
    assert at.error and not at.metric
