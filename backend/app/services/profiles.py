"""Student profile helpers: skills/interests, academic consistency checks."""
from ..extensions import db
from ..models import DegreeProgramme, Department, Interest, Skill, University
from ..models.academic import Campus


def _get_or_create(model, names):
    out = []
    for n in names:
        n = " ".join(n.split())
        if not n:
            continue
        row = model.query.filter(db.func.lower(model.name) == n.lower()).first()
        if row is None:
            row = model(name=n)
            db.session.add(row)
        out.append(row)
    return out


get_or_create_named = _get_or_create  # public alias, reused by the opportunity service


def set_skills(profile, names):
    profile.skills = _get_or_create(Skill, names)


def set_interests(profile, names):
    profile.interests = _get_or_create(Interest, names)


def validate_academic_chain(university_id, campus_id, department_id, programme_id):
    """Return an error string if the university/campus/department/programme chain is inconsistent."""
    uni = db.session.get(University, university_id)
    if not uni or uni.deleted_at or uni.status != "active":
        return "Unknown or inactive university."
    dept = db.session.get(Department, department_id)
    if not dept or dept.deleted_at or dept.university_id != university_id:
        return "Department does not belong to the selected university."
    prog = db.session.get(DegreeProgramme, programme_id)
    if not prog or prog.deleted_at or prog.department_id != department_id:
        return "Programme does not belong to the selected department."
    if campus_id is not None:
        campus = db.session.get(Campus, campus_id)
        if not campus or campus.deleted_at or campus.university_id != university_id:
            return "Campus does not belong to the selected university."
        if dept.campus_id is not None and dept.campus_id != campus_id:
            return "Department is not offered at the selected campus."
    return None


def csv(values):
    return ", ".join(v.strip() for v in values if v and v.strip()) or None
