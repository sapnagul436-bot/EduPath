"""The web frontend: page routing/protection, asset integrity and translation coverage."""
import json
import re
import subprocess
from pathlib import Path

import pytest

from app.web import PAGES, ROLE_HOME

from .opp_helpers import world  # noqa: F401

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
JS = sorted((STATIC / "js").glob("*.js")) + sorted((STATIC / "js" / "pages").glob("*.js"))

DYNAMIC = {  # keys built at run time: prefix -> suffixes
    "st_": ["interested", "planning_to_apply", "applied", "under_review", "accepted", "rejected", "draft", "pending_review",
            "verified", "approved", "published", "archived"],
    "lvl_": ["diploma", "associate", "bachelors", "masters", "mphil", "phd", "other"],
    "loc_": ["online", "onsite", "hybrid"], "mode_": ["personalized", "deadline", "department", "cross_disciplinary", "saved", "latest"],
    "av_": ["all", "open", "closed", "unavailable"], "sort_": ["latest", "deadline", "relevance"],
    "act_": ["submit", "withdraw", "start_review", "verify", "approve", "reject", "publish", "archive"],
    "act_done_": ["submit", "withdraw", "start_review", "verify", "approve", "reject", "publish", "archive"],
    "vs_": ["unverified", "verified", "rejected", "pending"],
    "role_": ["student", "organization", "reviewer", "university_admin", "super_admin"],
    "elig_": ["yes", "no", "maybe", "unknown"],
    "rdf_": ["created_on", "action_date", "activity_date", "tracked_on", "saved_on", "registered_on"],
    "ot_": ["company", "ngo", "government", "university", "foundation", "other", "none"],
    "rep_t_": ["my_applications", "my_saved", "opportunities", "review_history", "reviewer_workload", "student_engagement", "organizations", "platform_summary"],
    "rep_d_": ["my_applications", "my_saved", "opportunities", "review_history", "reviewer_workload", "student_engagement", "organizations", "platform_summary"],
}


def _dictionaries():
    src = (STATIC / "js" / "i18n.js").read_text(encoding="utf-8")
    out = subprocess.run(["node", "-e", "global.window={};eval(require('fs').readFileSync(process.argv[1],'utf8'));"
                          "console.log(JSON.stringify(window.EDUPATH_I18N))", str(STATIC / "js" / "i18n.js")],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def test_both_languages_define_the_same_keys():
    d = _dictionaries()
    assert set(d["en"]) == set(d["ur"])
    assert all(v.strip() for v in d["en"].values()) and all(v.strip() for v in d["ur"].values())
    for k in d["en"]:   # placeholders such as {name} must survive translation
        assert sorted(re.findall(r"\{\w+\}", d["en"][k])) == sorted(re.findall(r"\{\w+\}", d["ur"][k])), k


def test_every_translation_key_used_by_the_scripts_exists():
    d = _dictionaries()["en"]
    used = set()
    for f in JS:
        text = f.read_text(encoding="utf-8")
        used |= set(re.findall(r"\bt\(\"([a-z0-9_]+)\"", text))
        used |= set(re.findall(r"\[\"([a-z_]+)\",\s*\"(nav_[a-z_]+)\"\]", text) and [m[1] for m in re.findall(r"\[\"([^\"]+)\",\s*\"(nav_[a-z_]+)\"\]", text)])
        used |= set(re.findall(r"title: \"([a-z_]+)\"", text))
        used |= set(re.findall(r"\[\"[a-z_]+\", \"([a-z_]+)\", \"(?:text|email|password|url)\"\]", text))
        used |= {m for m in re.findall(r"\"(sugg_\d|sort_[a-z]+|pref_[a-z]+)\"", text)}
    used = {k for k in used if not k.endswith("_")}
    for prefix, sufs in DYNAMIC.items():
        used |= {prefix + s for s in sufs}
    missing = sorted(k for k in used if k not in d)
    assert not missing, f"keys used in JS but missing from i18n.js: {missing}"


@pytest.mark.parametrize("path", [p for p, (_, roles, *_r) in PAGES.items() if roles is None])
def test_public_pages_render(world, path):
    path = path.replace("<int:oid>", "1")
    r = world.anon.get(path)
    assert r.status_code == 200 and b'id="app"' in r.data and b"boot.js" in r.data


@pytest.mark.parametrize("path,roles", [(p, r) for p, (_, r, *_x) in PAGES.items() if r is not None])
def test_protected_pages_redirect_anonymous_and_reject_wrong_roles(world, path, roles):
    r = world.anon.get(path)
    assert r.status_code == 302 and r.headers["Location"].startswith("/login?next=")
    clients = {"student": world.student, "organization": world.org, "reviewer": world.rev_a,
               "university_admin": world.admin_a, "super_admin": world.sa}
    for role, c in clients.items():
        resp = c.get(path)
        if role in roles:
            assert resp.status_code == 200, (path, role)
        else:
            assert resp.status_code == 403 and b"not for your account" in resp.data, (path, role)
            assert ROLE_HOME[role].encode() in resp.data


def test_open_redirect_is_not_possible_through_next(world):
    r = world.anon.get("/dashboard")
    assert r.headers["Location"].split("next=")[1].startswith("/")


def test_assets_are_vendored_not_loaded_from_a_cdn(world):
    for path in ("/", "/dashboard"):
        html = world.student.get(path).get_data(as_text=True)
        assert not re.search(r"(?:src|href)=\"https?://", html), "pages must not load third-party assets"
    for f in JS + list((STATIC / "css").glob("*.css")):
        assert not re.search(r"https?://(?!example\.com)(?:cdn|unpkg|fonts\.g)", f.read_text(encoding="utf-8"))
    for name in ("bootstrap.min.css", "bootstrap.rtl.min.css", "bootstrap.bundle.min.js"):
        assert (STATIC / "vendor" / name).stat().st_size > 10_000
    assert world.anon.get("/static/css/app.css").status_code == 200
    assert world.anon.get("/static/vendor/fonts/noto-naskh-arabic-arabic-400-normal.woff2").status_code == 200


def test_page_shells_contain_no_opportunity_content(world):
    """Everything shown comes from the API, never from the page source."""
    from .opp_helpers import add_opp
    add_opp("Distinctive Title Zyx", "internship")
    for path in ("/", "/opportunities", "/opportunities/1"):
        assert b"Distinctive Title Zyx" not in world.anon.get(path).data


def test_scripts_escape_dynamic_text():
    """A cheap guard against string-built HTML that forgets esc(): innerHTML assignments must not splice raw API fields."""
    bad = re.compile(r"\+\s*(?:o|a|s|n|x|c|u|r|p|d|h|m)\.(?:title|summary|description|provider_name|full_name|notes|body|content|name|message)\s*\+")
    for f in JS:
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            assert not bad.search(line), f"{f.name}:{i} splices a field without esc(): {line.strip()[:120]}"
