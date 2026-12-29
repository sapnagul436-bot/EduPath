"""Pure functions that shape API payloads for display (no Streamlit import, so they are unit-testable)."""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

import pandas as pd

STATUS_ORDER = ["draft", "pending_review", "under_review", "verified", "approved", "published", "rejected",
                "archived", "expired"]
TRACKER_NOTE_DEFAULT = ("Tracked applications are students' own self-reported records; "
                        "EduPath does not submit or verify applications.")


def kpis(ov: Dict[str, Any]) -> List[Tuple[str, Any, str]]:
    """Headline numbers as ``(label, value, help)`` for the signed-in role. Missing sections are skipped."""
    out: List[Tuple[str, Any, str]] = []
    o = ov.get("opportunities") or {}
    if o:
        out += [("Published opportunities", o.get("published", 0), "Live and visible to students."),
                ("Closing in 7 days", o.get("closing_in_7_days", 0), "Published items whose deadline is within a week."),
                ("Total opportunities", o.get("total", 0), "All statuses, excluding deleted.")]
        if o.get("overdue_published"):
            out.append(("Overdue (still published)", o["overdue_published"], "Run `flask expire-opportunities`."))
    s = ov.get("students") or {}
    if s:
        out.append(("Students", s.get("total", 0), "Registered student accounts in your scope."))
    e = ov.get("engagement") or {}
    if e:
        out += [("Saved opportunities", e.get("saved_total", 0), "Bookmarks across students (counts only)."),
                ("Tracked applications", e.get("tracked_total", 0), "Self-reported by students; not verified."),
                ("Assistant conversations", e.get("assistant_conversations", 0), "")]
    q = ov.get("review_queue") or {}
    if q:
        out.append(("Awaiting review", int(q.get("pending_review", 0)) + int(q.get("under_review", 0)),
                    "Pending review plus under review."))
    org = ov.get("organizations") or {}
    if org:
        out.append(("Unverified organizations", org.get("unverified", 0), "Need verification before they can submit."))
    return out


def status_frame(ov: Dict[str, Any]) -> pd.DataFrame:
    by = (ov.get("opportunities") or {}).get("by_status") or {}
    rows = [(k, by[k]) for k in STATUS_ORDER if k in by] + [(k, v) for k, v in by.items() if k not in STATUS_ORDER]
    return pd.DataFrame(rows, columns=["status", "count"]).set_index("status")


def category_frame(ov: Dict[str, Any]) -> pd.DataFrame:
    rows = (ov.get("opportunities") or {}).get("by_category") or []
    df = pd.DataFrame(rows, columns=["name", "count"]) if not rows else pd.DataFrame(rows)[["name", "count"]]
    return df.sort_values("count", ascending=False).set_index("name")


def department_frame(ov: Dict[str, Any]) -> pd.DataFrame:
    rows = (ov.get("students") or {}).get("by_department") or []
    if not rows:
        return pd.DataFrame(columns=["count"]).rename_axis("department")
    return pd.DataFrame(rows).set_index("department")[["count"]].sort_values("count", ascending=False)


def degree_frame(ov: Dict[str, Any]) -> pd.DataFrame:
    by = (ov.get("students") or {}).get("by_degree_level") or {}
    return pd.DataFrame(sorted(by.items()), columns=["degree level", "students"]).set_index("degree level")


def tracker_frame(ov: Dict[str, Any]) -> pd.DataFrame:
    by = (ov.get("engagement") or {}).get("tracked_by_status") or {}
    return pd.DataFrame(sorted(by.items()), columns=["status (self-reported)", "count"]).set_index("status (self-reported)")


def recommendations_frame(ov: Dict[str, Any]) -> pd.DataFrame:
    rows = (ov.get("engagement") or {}).get("recommendation_requests_14d") or []
    if not rows:
        return pd.DataFrame(columns=["requests"]).rename_axis("date")
    df = pd.DataFrame(rows)
    return df.rename(columns={"count": "requests"}).set_index("date")[["requests"]]


def top_saved_frame(ov: Dict[str, Any]) -> pd.DataFrame:
    rows = (ov.get("engagement") or {}).get("top_saved") or []
    if not rows:
        return pd.DataFrame(columns=["title", "saves"])
    return pd.DataFrame(rows)[["title", "saves"]]


def report_frame(report: Dict[str, Any]) -> pd.DataFrame:
    return pd.DataFrame(report.get("rows") or [], columns=report.get("columns") or [])


def filter_frame(df: pd.DataFrame, text: str = "", column: str = "", value: str = "") -> pd.DataFrame:
    """Client-side narrowing of an already-scoped report. Never widens what the server returned."""
    if df.empty:
        return df
    if column and value and column in df.columns:
        df = df[df[column].astype(str) == value]
    if text:
        mask = df.astype(str).apply(lambda col: col.str.contains(text, case=False, regex=False)).any(axis=1)
        df = df[mask]
    return df


def tracker_note(ov: Dict[str, Any]) -> str:
    return (ov.get("engagement") or {}).get("tracker_note") or TRACKER_NOTE_DEFAULT
