"""/api/v1/reports — role-scoped exports. See services/reports.py for the scoping rules."""
import re
from datetime import date

from flask import Blueprint, Response, current_app, request
from flask_login import current_user

from ..extensions import db, limiter
from ..services import reports as svc
from ..utils.api import audit, fail, login_required_api, ok

bp = Blueprint("reports_api", __name__, url_prefix="/api/v1/reports")
FORMATS = {"csv": "text/csv; charset=utf-8",
           "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


@bp.get("")
@login_required_api
def catalogue():
    """The reports the signed-in user may run."""
    return ok([{"key": r.key, "title": r.title, "description": r.description, "date_filter": r.date_field,
                "formats": ["csv", "xlsx", "json"]} for r in svc.available(current_user)])


@bp.get("/<key>")
@login_required_api
@limiter.limit(lambda: current_app.config.get("RATELIMIT_EXPORT", "30 per hour"))
def run_report(key):
    """Run a report. ``format`` = csv (default), xlsx or json; optional ``from`` / ``to`` dates (YYYY-MM-DD)."""
    fmt = (request.args.get("format") or "csv").lower()
    if fmt not in FORMATS and fmt != "json":
        return fail("format must be csv, xlsx or json.", 422, "validation_error")
    if key not in svc.REPORTS:
        return fail("Report not found.", 404, "not_found")
    try:
        start, end = svc.parse_date(request.args.get("from"), "from"), svc.parse_date(request.args.get("to"), "to")
        rep, cols, rows, truncated = svc.run(current_user, key, start, end)
    except svc.ReportError as e:
        return fail(str(e), 422, "validation_error")
    except PermissionError:
        return fail("You do not have permission to run this report.", 403, "forbidden")
    audit("report.exported", "report", None, {"report": key, "format": fmt, "rows": len(rows),
                                              "from": str(start) if start else None, "to": str(end) if end else None})
    db.session.commit()
    if fmt == "json":
        return ok({"report": key, "title": rep.title, "columns": cols, "rows": [[svc._iso(v) for v in r] for r in rows],
                   "truncated": truncated})
    body = svc.to_csv(cols, rows) if fmt == "csv" else svc.to_xlsx(cols, rows, rep.title)
    name = re.sub(r"[^a-z0-9-]", "", key) + "-" + date.today().isoformat()
    resp = Response(body, mimetype=FORMATS[fmt].split(";")[0])
    resp.headers["Content-Type"] = FORMATS[fmt]
    resp.headers["Content-Disposition"] = f'attachment; filename="edupath-{name}.{fmt}"'
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Report-Rows"] = str(len(rows))
    if truncated:
        resp.headers["X-Report-Truncated"] = "true"
    return resp
