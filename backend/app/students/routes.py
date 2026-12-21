"""/api/v1/students — a student's own profile. Ownership is implicit: always ``current_user``."""
from flask import Blueprint
from flask_login import current_user

from ..extensions import db
from ..models import StudentProfile
from ..schemas.auth import NameListIn, ProfileUpdateIn
from ..services import profiles
from ..utils.api import audit, fail, ok, parse, roles_required

bp = Blueprint("students_api", __name__, url_prefix="/api/v1/students")


def profile_dict(p: StudentProfile) -> dict:
    return {
        "id": p.id, "full_name": p.user.full_name, "email": p.user.email, "phone": p.user.phone,
        "university_id": p.university_id, "campus_id": p.campus_id, "department_id": p.department_id,
        "programme_id": p.programme_id, "degree_level": p.degree_level, "semester": p.semester,
        "academic_year": p.academic_year, "cgpa": p.cgpa, "career_goals": p.career_goals,
        "academic_preferences": p._split(p.academic_preferences),
        "preferred_categories": p._split(p.preferred_categories),
        "preferred_location": p.preferred_location,
        "preferred_language": p.user.preferred_language,
        "skills": [s.name for s in p.skills], "interests": [i.name for i in p.interests],
        "linkedin_url": p.linkedin_url, "github_url": p.github_url, "portfolio_url": p.portfolio_url,
        "profile_public": p.profile_public, "email_notifications": p.user.email_notifications,
        "completion": p.completion(),
    }


def _mine():
    p = current_user.profile
    return p if p else None


@bp.get("/me")
@roles_required("student")
def get_me():
    p = _mine()
    return ok(profile_dict(p)) if p else fail("Profile not found.", 404, "not_found")


@bp.patch("/me")
@roles_required("student")
def update_me():
    p = _mine()
    if not p:
        return fail("Profile not found.", 404, "not_found")
    data, err = parse(ProfileUpdateIn)
    if err:
        return err
    f = data.model_dump(exclude_unset=True)

    dept_id = f.get("department_id", p.department_id)
    prog_id = f.get("programme_id", p.programme_id)
    camp_id = f["campus_id"] if "campus_id" in f else p.campus_id
    chain_err = profiles.validate_academic_chain(p.university_id, camp_id, dept_id, prog_id)
    if chain_err:
        return fail(chain_err, 422, "invalid_academic_chain")

    for k in ("full_name", "phone", "preferred_language", "email_notifications"):
        if k in f and f[k] is not None:
            setattr(current_user, k, f.pop(k))
        else:
            f.pop(k, None)
    for k in ("academic_preferences", "preferred_categories"):
        if k in f:
            f[k] = profiles.csv(f[k] or [])
    for k, v in f.items():
        setattr(p, k, v)
    audit("student.profile_update", "student_profile", p.id)
    db.session.commit()
    return ok(profile_dict(p))


@bp.put("/me/skills")
@roles_required("student")
def put_skills():
    data, err = parse(NameListIn)
    if err:
        return err
    p = _mine()
    profiles.set_skills(p, data.names)
    db.session.commit()
    return ok({"skills": [s.name for s in p.skills], "completion": p.completion()})


@bp.put("/me/interests")
@roles_required("student")
def put_interests():
    data, err = parse(NameListIn)
    if err:
        return err
    p = _mine()
    profiles.set_interests(p, data.names)
    db.session.commit()
    return ok({"interests": [i.name for i in p.interests], "completion": p.completion()})


@bp.get("/me/completion")
@roles_required("student")
def completion():
    p = _mine()
    c = p.completion()
    c["why"] = ("Skills, interests, CGPA and career goals let EduPath score relevance and check CGPA "
                "eligibility; missing items are treated as unknown, never as a failed requirement.")
    return ok(c)
