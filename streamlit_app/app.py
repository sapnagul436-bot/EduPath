"""EduPath analytics (Streamlit). Run:  streamlit run streamlit_app/app.py

Staff-only. Signs in through the EduPath REST API, so what you see is exactly what your role may see in the
web app: a university admin sees their own university, a reviewer sees review work, an organization sees its
own opportunities, and a super admin sees the whole platform. Student application records are shown as
aggregate, self-reported counts only.
"""
from __future__ import annotations

import datetime as dt
import os
import sys

import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analytics as A  # noqa: E402
from edupath_client import ApiError, EduPathClient  # noqa: E402

STAFF = {"super_admin", "university_admin", "reviewer", "organization"}
ROLE_LABEL = {"super_admin": "Super admin", "university_admin": "University admin", "reviewer": "Reviewer",
              "organization": "Organization"}

st.set_page_config(page_title="EduPath analytics", page_icon="📊", layout="wide")


def client() -> EduPathClient:
    if "client" not in st.session_state:
        factory = st.session_state.get("client_factory") or EduPathClient
        st.session_state["client"] = factory()
    return st.session_state["client"]


def sign_in_view():
    st.title("EduPath analytics")
    st.caption("Staff sign-in. Use the same account you use in the EduPath web app.")
    with st.form("login"):
        email = st.text_input("Email", autocomplete="username")
        password = st.text_input("Password", type="password", autocomplete="current-password")
        go = st.form_submit_button("Sign in", type="primary")
    if go:
        try:
            user = client().login(email.strip(), password)
        except ApiError as e:
            st.error(str(e))
            return
        role = (user.get("role") or "")
        if role not in STAFF:
            client().logout()
            st.session_state.pop("client", None)
            st.error("Analytics is for staff accounts. Students can see their own progress in the web app.")
            return
        st.session_state["user"] = user
        st.rerun()


def sign_out():
    try:
        client().logout()
    except ApiError:
        pass
    for k in ("client", "user"):
        st.session_state.pop(k, None)
    st.rerun()


def fail_view(e: ApiError):
    if e.status in (401, 403):
        st.warning("Your session has ended or your role cannot see this. Sign in again.")
        if st.button("Sign in again"):
            sign_out()
    else:
        st.error(str(e))


@st.cache_data(ttl=60, show_spinner=False)
def _overview(_c: EduPathClient, who: str):
    return _c.overview()


def overview_tab():
    try:
        ov = _overview(client(), st.session_state["user"].get("email", ""))
    except ApiError as e:
        return fail_view(e)
    st.caption(f"Data as of {ov.get('generated_on', '')}. Figures are scoped to your role.")
    k = A.kpis(ov)
    for i in range(0, len(k), 4):
        cols = st.columns(4)
        for col, (label, value, hint) in zip(cols, k[i:i + 4]):
            col.metric(label, value, help=hint or None)

    left, right = st.columns(2)
    sf = A.status_frame(ov)
    if not sf.empty:
        left.subheader("Opportunities by status")
        left.bar_chart(sf)
    cf = A.category_frame(ov)
    if not cf.empty:
        right.subheader("Opportunities by category")
        right.bar_chart(cf, horizontal=True)

    df, gf = A.department_frame(ov), A.degree_frame(ov)
    if not df.empty or not gf.empty:
        a, b = st.columns(2)
        if not df.empty:
            a.subheader("Students by department")
            a.bar_chart(df, horizontal=True)
        if not gf.empty:
            b.subheader("Students by degree level")
            b.bar_chart(gf)

    rf, tf, sv = A.recommendations_frame(ov), A.tracker_frame(ov), A.top_saved_frame(ov)
    if not rf.empty or not tf.empty or not sv.empty:
        st.subheader("Engagement")
        c1, c2 = st.columns(2)
        if not rf.empty:
            c1.caption("Recommendation requests, last 14 days")
            c1.line_chart(rf)
        if not tf.empty:
            c2.caption("Tracked applications by self-reported status")
            c2.bar_chart(tf)
        if not sv.empty:
            st.caption("Most saved opportunities")
            st.dataframe(sv, hide_index=True, use_container_width=True)
        st.info(A.tracker_note(ov))
    if not k:
        st.info("There is no analytics for this account yet.")


def reports_tab():
    c = client()
    try:
        cat = c.catalogue()
    except ApiError as e:
        return fail_view(e)
    if not cat:
        return st.info("No reports are available for your role.")
    titles = {r["title"]: r for r in cat}
    pick = st.selectbox("Report", list(titles))
    rep = titles[pick]
    st.caption(rep["description"])
    today = dt.date.today()
    c1, c2, c3 = st.columns([1, 1, 2])
    use_range = c3.checkbox(f"Filter by {rep.get('date_filter', 'date')}", value=False)
    d_from = c1.date_input("From", today - dt.timedelta(days=90), disabled=not use_range)
    d_to = c2.date_input("To", today, disabled=not use_range)
    f, t = (d_from.isoformat(), d_to.isoformat()) if use_range else ("", "")
    if use_range and d_from > d_to:
        return st.error("The start date must be on or before the end date.")
    try:
        data = c.report(rep["key"], f, t)
    except ApiError as e:
        return fail_view(e)
    frame = A.report_frame(data)
    if data.get("truncated"):
        st.warning("This report was cut at the export row limit. Narrow the date range to see everything.")
    if frame.empty:
        return st.info("No rows match this range.")
    q1, q2, q3 = st.columns([2, 1, 1])
    text = q1.text_input("Search in results")
    col = q2.selectbox("Column filter", [""] + list(frame.columns))
    val = q3.selectbox("Value", [""] + (sorted(frame[col].astype(str).unique())[:200] if col else []))
    shown = A.filter_frame(frame, text, col, val)
    st.caption(f"{len(shown)} of {len(frame)} rows")
    st.dataframe(shown, hide_index=True, use_container_width=True)
    st.subheader("Download")
    d1, d2 = st.columns(2)
    for slot, fmt, mime in ((d1, "csv", "text/csv"),
                            (d2, "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")):
        if fmt in rep["formats"]:
            try:
                body, name, _ = c.export(rep["key"], fmt, f, t)
            except ApiError as e:
                slot.error(str(e))
                continue
            slot.download_button(f"Download {fmt.upper()}", body, file_name=name, mime=mime)
    st.caption("Exports are the full server-scoped report for the chosen dates; the search box above only narrows this view.")


def main():
    user = st.session_state.get("user")
    if not user:
        return sign_in_view()
    with st.sidebar:
        st.markdown(f"**{user.get('full_name') or user.get('email')}**")
        st.caption(ROLE_LABEL.get(user.get("role"), user.get("role", "")))
        if st.button("Sign out"):
            sign_out()
        st.divider()
        st.caption("Source: " + client().base_url)
    st.title("EduPath analytics")
    t1, t2 = st.tabs(["Overview", "Reports"])
    with t1:
        overview_tab()
    with t2:
        reports_tab()


main()
