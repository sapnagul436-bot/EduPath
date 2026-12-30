"""The EduPath web application: server-rendered page shells that talk to /api/v1 from the browser.

Role-specific pages are protected on the server as well as in the browser: signed-out visitors are redirected to the
sign-in page and signed-in users of the wrong role get a 403 page. The pages contain no data of their own; everything
shown comes from the API, which enforces its own authorization on every call."""
from flask import Blueprint, redirect, render_template, request, url_for
from flask_login import current_user

bp = Blueprint("web", __name__)

ROLE_HOME = {"student": "/dashboard", "organization": "/organization", "reviewer": "/review",
             "university_admin": "/admin", "super_admin": "/superadmin"}
ALL_ROLES = ("student", "organization", "reviewer", "university_admin", "super_admin")

# path -> (script, roles allowed (None = public), mode, uses staff tools)
PAGES = {
    "/": ("home", None, None, False),
    "/login": ("auth", None, "login", False),
    "/register": ("auth", None, "register", False),
    "/register-organization": ("auth", None, "register-org", False),
    "/opportunities": ("discover", None, None, False),
    "/opportunities/<int:oid>": ("detail", None, None, False),
    "/dashboard": ("dashboard", ("student",), None, False),
    "/profile": ("profile", ("student",), None, False),
    "/recommendations": ("recs", ("student",), None, False),
    "/saved": ("saved", ("student",), None, False),
    "/applications": ("applications", ("student",), None, False),
    "/assistant": ("assistant", ("student",), None, False),
    "/notifications": ("notifications", ALL_ROLES, None, False),
    "/reports": ("reports", ALL_ROLES, None, False),
    "/organization": ("org", ("organization",), None, True),
    "/review": ("review", ("reviewer",), None, True),
    "/admin": ("admin", ("university_admin",), "admin", True),
    "/superadmin": ("admin", ("super_admin",), "super", True),
}


def _make(path, script, roles, mode, staff):
    def view(**_kw):
        if roles is not None:
            if not current_user.is_authenticated:
                return redirect(url_for("web.page_login", next=request.full_path.rstrip("?")))
            if current_user.role_name not in roles:
                return render_template("forbidden.html", home=ROLE_HOME.get(current_user.role_name, "/")), 403
        resp = render_template("page.html", script=script, mode=mode, staff=staff)
        return resp
    view.__name__ = "page_" + (path.strip("/").replace("/", "_").replace("<int:oid>", "detail").replace("-", "_") or "home")
    return view


for _path, (_script, _roles, _mode, _staff) in PAGES.items():
    _v = _make(_path, _script, _roles, _mode, _staff)
    bp.add_url_rule(_path, endpoint=_v.__name__.replace("page_", "page_", 1), view_func=_v)
