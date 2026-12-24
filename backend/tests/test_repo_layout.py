"""Architecture guard: the Flask app is the *only* EduPath application.

History: ``main`` gained a FastAPI prototype (PR #2/#3) whose ``backend/app.py`` collides with this repository's
``backend/app/`` package. Git merged the two without a text conflict, yet ``backend.app`` then resolved to the wrong
thing and the prototype's imports pointed at a package that no longer existed. CI would not have noticed.
These tests make that class of mistake fail loudly. See docs/INTEGRATION_AUDIT.md.
"""
import hashlib
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
LEGACY = ROOT / "legacy" / "fastapi_prototype"

# SHA-256 of the prototype files exactly as they were on origin/main (026c5d0). The archive must stay verbatim.
PINNED = {
    "backend/app.py": "df025aa8095975130bf576680dea643665b1f354ff86f0bd7c7e1cac65031a3d",
    "backend/routes/profile.py": "8869249a73e1d95faf6fa5e4f577268897e1f582f1d2a327934a4ac2b7e571e6",
    "backend/models/student.py": "7cdee4c427d88e7cec104b43ef2043f09cc49dbeaeebb50d02210370c4638cd9",
    "backend/models/opportunity.py": "65ab3ceca59411b93a239bbe0c560dc538c61d2c10145eb516fac2e4185bc80e",
    "recommendation_engine.py": "5225d1dc46dbe3cde96fa51b21d68c33183e6f9cf11c8e0325677b79eea1149c",
}


def active_python_files():
    """Every .py file that is part of the running project (excludes the archive, venvs and caches)."""
    skip = {"legacy", ".git", "__pycache__", "venv", ".venv", "node_modules", "migrations"}
    for p in ROOT.rglob("*.py"):
        rel = p.relative_to(ROOT)
        if not skip.intersection(rel.parts):
            yield p, rel


# ---- one application, one entry point ---------------------------------------------------------------------------
def test_no_module_collides_with_the_app_package():
    assert (ROOT / "backend" / "app" / "__init__.py").is_file()
    assert not (ROOT / "backend" / "app.py").exists(), "backend/app.py would shadow/collide with backend/app/"


def test_prototype_top_level_dirs_do_not_exist_outside_the_archive():
    for rel in ("backend/models", "backend/routes", "recommendation_engine.py"):
        assert not (ROOT / rel).exists(), f"{rel} belongs to the archived prototype and must live under legacy/"


def test_app_imports_resolve_to_the_flask_package():
    import app
    assert pathlib.Path(app.__file__).resolve() == ROOT / "backend" / "app" / "__init__.py"


def test_exactly_one_application_factory():
    found = []
    for p, rel in active_python_files():
        if "/tests/" in p.as_posix():
            continue
        if re.search(r"^def create_app\b", p.read_text(encoding="utf-8"), re.M):
            found.append(str(rel))
    assert found == ["backend/app/__init__.py"], found


def test_no_fastapi_outside_the_archive():
    pat = re.compile(r"^\s*(from|import)\s+(fastapi|uvicorn|starlette)\b", re.M)
    offenders = [str(rel) for p, rel in active_python_files()
                 if "test_repo_layout" not in p.name and pat.search(p.read_text(encoding="utf-8"))]
    assert offenders == []
    for req in ROOT.rglob("requirements*.txt"):
        if "legacy" in req.relative_to(ROOT).parts:
            continue
        text = req.read_text(encoding="utf-8").lower()
        assert "fastapi" not in text and "uvicorn" not in text, f"{req} pulls in the archived prototype's stack"


def test_exactly_one_recommendation_engine_package():
    defs = [str(rel) for p, rel in active_python_files()
            if "/tests/" not in p.as_posix() and re.search(r"^def recommend_opportunities\b", p.read_text("utf-8"), re.M)]
    assert defs == [], f"a second engine appeared outside the archive: {defs}"
    assert (ROOT / "ai_engine" / "engine.py").is_file()


def test_pytest_never_collects_the_archive():
    cfg = (ROOT / "pytest.ini").read_text(encoding="utf-8")
    assert "legacy" not in re.search(r"^testpaths\s*=.*$", cfg, re.M).group(0)
    assert not list(LEGACY.rglob("test_*.py")), "archived code must not carry tests that pytest could import"


def test_archive_has_no_package_markers_that_make_it_importable():
    # no __init__.py anywhere in the archive: it cannot be imported as 'backend' / 'legacy' by accident
    assert not list(LEGACY.rglob("__init__.py"))


# ---- the archive is verbatim and attributed ------------------------------------------------------------------------
@pytest.mark.parametrize("rel", sorted(PINNED))
def test_archived_prototype_file_is_verbatim(rel):
    f = LEGACY / rel
    assert f.is_file(), f"missing archived file {rel}"
    assert hashlib.sha256(f.read_bytes()).hexdigest() == PINNED[rel], (
        f"{rel} differs from origin/main. The archive preserves another developer's work verbatim; "
        "if it genuinely must change, document the reason in docs/INTEGRATION_AUDIT.md and re-pin the hash.")


def test_archive_credits_the_original_authors():
    text = (LEGACY / "README.md").read_text(encoding="utf-8")
    assert "Raheela" in text and "Raheela-786" in text
    assert "#2" in text and "#3" in text
    assert "sapnagul436-bot" in text


# ---- single health contract ---------------------------------------------------------------------------------------
def test_health_alias_matches_versioned_endpoint(client):
    old, new = client.get("/api/health"), client.get("/api/v1/health")
    assert old.status_code == new.status_code == 200
    assert old.get_json() == new.get_json()
    assert old.get_json()["success"] is True
