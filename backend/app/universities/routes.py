"""/api/v1 academic structure: universities, campuses, faculties, departments, programmes.

Reads are public (needed by the registration form) and only expose active records.
Writes require ``academic.manage``; university admins may only touch their own university.
"""
from flask import Blueprint, request
from flask_login import current_user

from ..extensions import db
from ..models import Campus, DegreeProgramme, Department, Faculty, University
from ..models.base import Status, utcnow
from ..schemas.academic import (CampusIn, DepartmentIn, FacultyIn, GenericPatch, ProgrammeIn,
                                UniversityIn)
from ..utils.api import (audit, can_access_university, fail, ok, parse, permission_required)

bp = Blueprint("academic_api", __name__, url_prefix="/api/v1")


def _active(q, model):
    q = q.filter(model.deleted_at.is_(None))
    if not (current_user.is_authenticated and current_user.has_permission("academic.manage")):
        q = q.filter(model.status == Status.ACTIVE)
    return q


def _deny():
    return fail("You cannot manage another university's records.", 403, "forbidden_university")


# ---------------- universities ----------------
@bp.get("/universities")
def list_universities():
    rows = _active(University.query, University).order_by(University.name).all()
    return ok([u.to_dict() for u in rows])


@bp.get("/universities/<int:uid>")
def get_university(uid):
    u = _active(University.query, University).filter_by(id=uid).first()
    return ok(u.to_dict()) if u else fail("University not found.", 404, "not_found")


@bp.post("/universities")
@permission_required("university.manage")
def create_university():
    data, err = parse(UniversityIn)
    if err:
        return err
    if University.query.filter((University.name == data.name) | (University.short_name == data.short_name)).first():
        return fail("A university with this name or short name already exists.", 409, "duplicate")
    u = University(**data.model_dump())
    db.session.add(u)
    db.session.flush()
    audit("university.create", "university", u.id)
    db.session.commit()
    return ok(u.to_dict(), 201)


_PATCHABLE = {
    University: {"name", "short_name", "country", "city", "website", "email_domain", "description", "status"},
    Campus: {"name", "city", "address", "status"},
    Faculty: {"name", "description", "campus_id", "status"},
    Department: {"name", "discipline", "description", "campus_id", "faculty_id", "status"},
    DegreeProgramme: {"name", "degree_level", "duration_years", "academic_structure", "total_terms", "status"},
}


def _patch(model, obj, label):
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return fail("Request body must be a JSON object.", 400, "invalid_json")
    allowed = _PATCHABLE[model]
    unknown = set(body) - allowed
    if unknown:
        return fail(f"Fields not editable: {sorted(unknown)}", 422, "validation_error")
    if "status" in body and body["status"] not in (Status.ACTIVE, Status.INACTIVE):
        return fail("status must be 'active' or 'inactive'.", 422, "validation_error")
    for k, v in body.items():
        setattr(obj, k, v)
    audit(f"{label}.update", label, obj.id, {"fields": sorted(body)})
    db.session.commit()
    return ok(obj.to_dict())


def _soft_delete(obj, label):
    obj.soft_delete()
    obj.status = Status.INACTIVE
    audit(f"{label}.delete", label, obj.id)
    db.session.commit()
    return ok({"deleted": True})


@bp.patch("/universities/<int:uid>")
@permission_required("academic.manage")
def patch_university(uid):
    u = University.query.filter_by(id=uid, deleted_at=None).first()
    if not u:
        return fail("University not found.", 404, "not_found")
    if not can_access_university(u.id):
        return _deny()
    if current_user.role_name != "super_admin":  # uni admins cannot rename/deactivate the institution itself
        body = request.get_json(silent=True) or {}
        if set(body) & {"name", "short_name", "status"}:
            return fail("Only a super administrator can change these fields.", 403, "forbidden")
    return _patch(University, u, "university")


@bp.delete("/universities/<int:uid>")
@permission_required("university.manage")
def delete_university(uid):
    u = University.query.filter_by(id=uid, deleted_at=None).first()
    return _soft_delete(u, "university") if u else fail("University not found.", 404, "not_found")


# ---------------- campuses ----------------
@bp.get("/campuses")
def list_campuses():
    q = _active(Campus.query, Campus)
    if request.args.get("university_id", type=int):
        q = q.filter_by(university_id=request.args.get("university_id", type=int))
    return ok([c.to_dict() for c in q.order_by(Campus.name).all()])


@bp.post("/campuses")
@permission_required("academic.manage")
def create_campus():
    data, err = parse(CampusIn)
    if err:
        return err
    if not can_access_university(data.university_id):
        return _deny()
    if not db.session.get(University, data.university_id):
        return fail("University not found.", 404, "not_found")
    if Campus.query.filter_by(university_id=data.university_id, name=data.name, deleted_at=None).first():
        return fail("Campus already exists for this university.", 409, "duplicate")
    c = Campus(**data.model_dump())
    db.session.add(c)
    db.session.flush()
    audit("campus.create", "campus", c.id)
    db.session.commit()
    return ok(c.to_dict(), 201)


@bp.patch("/campuses/<int:cid>")
@permission_required("academic.manage")
def patch_campus(cid):
    c = Campus.query.filter_by(id=cid, deleted_at=None).first()
    if not c:
        return fail("Campus not found.", 404, "not_found")
    return _deny() if not can_access_university(c.university_id) else _patch(Campus, c, "campus")


@bp.delete("/campuses/<int:cid>")
@permission_required("academic.manage")
def delete_campus(cid):
    c = Campus.query.filter_by(id=cid, deleted_at=None).first()
    if not c:
        return fail("Campus not found.", 404, "not_found")
    return _deny() if not can_access_university(c.university_id) else _soft_delete(c, "campus")


# ---------------- faculties ----------------
@bp.get("/faculties")
def list_faculties():
    q = _active(Faculty.query, Faculty)
    if request.args.get("university_id", type=int):
        q = q.filter_by(university_id=request.args.get("university_id", type=int))
    return ok([f.to_dict() for f in q.order_by(Faculty.name).all()])


@bp.post("/faculties")
@permission_required("academic.manage")
def create_faculty():
    data, err = parse(FacultyIn)
    if err:
        return err
    if not can_access_university(data.university_id):
        return _deny()
    if not db.session.get(University, data.university_id):
        return fail("University not found.", 404, "not_found")
    if Faculty.query.filter_by(university_id=data.university_id, name=data.name, deleted_at=None).first():
        return fail("Faculty already exists for this university.", 409, "duplicate")
    f = Faculty(**data.model_dump())
    db.session.add(f)
    db.session.flush()
    audit("faculty.create", "faculty", f.id)
    db.session.commit()
    return ok(f.to_dict(), 201)


@bp.patch("/faculties/<int:fid>")
@permission_required("academic.manage")
def patch_faculty(fid):
    f = Faculty.query.filter_by(id=fid, deleted_at=None).first()
    if not f:
        return fail("Faculty not found.", 404, "not_found")
    return _deny() if not can_access_university(f.university_id) else _patch(Faculty, f, "faculty")


@bp.delete("/faculties/<int:fid>")
@permission_required("academic.manage")
def delete_faculty(fid):
    f = Faculty.query.filter_by(id=fid, deleted_at=None).first()
    if not f:
        return fail("Faculty not found.", 404, "not_found")
    return _deny() if not can_access_university(f.university_id) else _soft_delete(f, "faculty")


# ---------------- departments ----------------
@bp.get("/departments")
def list_departments():
    q = _active(Department.query, Department)
    for arg in ("university_id", "campus_id", "faculty_id"):
        v = request.args.get(arg, type=int)
        if v:
            q = q.filter(getattr(Department, arg) == v)
    return ok([d.to_dict() for d in q.order_by(Department.name).all()])


@bp.post("/departments")
@permission_required("academic.manage")
def create_department():
    data, err = parse(DepartmentIn)
    if err:
        return err
    if not can_access_university(data.university_id):
        return _deny()
    if not db.session.get(University, data.university_id):
        return fail("University not found.", 404, "not_found")
    if data.campus_id:
        c = db.session.get(Campus, data.campus_id)
        if not c or c.university_id != data.university_id:
            return fail("Campus does not belong to this university.", 422, "invalid_reference")
    if data.faculty_id:
        f = db.session.get(Faculty, data.faculty_id)
        if not f or f.university_id != data.university_id:
            return fail("Faculty does not belong to this university.", 422, "invalid_reference")
    if Department.query.filter_by(university_id=data.university_id, campus_id=data.campus_id,
                                  name=data.name, deleted_at=None).first():
        return fail("Department already exists.", 409, "duplicate")
    d = Department(**data.model_dump())
    db.session.add(d)
    db.session.flush()
    audit("department.create", "department", d.id)
    db.session.commit()
    return ok(d.to_dict(), 201)


@bp.patch("/departments/<int:did>")
@permission_required("academic.manage")
def patch_department(did):
    d = Department.query.filter_by(id=did, deleted_at=None).first()
    if not d:
        return fail("Department not found.", 404, "not_found")
    return _deny() if not can_access_university(d.university_id) else _patch(Department, d, "department")


@bp.delete("/departments/<int:did>")
@permission_required("academic.manage")
def delete_department(did):
    d = Department.query.filter_by(id=did, deleted_at=None).first()
    if not d:
        return fail("Department not found.", 404, "not_found")
    return _deny() if not can_access_university(d.university_id) else _soft_delete(d, "department")


# ---------------- programmes ----------------
@bp.get("/programmes")
def list_programmes():
    q = _active(DegreeProgramme.query, DegreeProgramme)
    if request.args.get("department_id", type=int):
        q = q.filter_by(department_id=request.args.get("department_id", type=int))
    if request.args.get("university_id", type=int):
        q = q.join(Department, Department.id == DegreeProgramme.department_id).filter(
            Department.university_id == request.args.get("university_id", type=int))
    if request.args.get("degree_level"):
        q = q.filter(DegreeProgramme.degree_level == request.args["degree_level"].lower())
    return ok([p.to_dict() for p in q.order_by(DegreeProgramme.name).all()])


@bp.post("/programmes")
@permission_required("academic.manage")
def create_programme():
    data, err = parse(ProgrammeIn)
    if err:
        return err
    dept = Department.query.filter_by(id=data.department_id, deleted_at=None).first()
    if not dept:
        return fail("Department not found.", 404, "not_found")
    if not can_access_university(dept.university_id):
        return _deny()
    if DegreeProgramme.query.filter_by(department_id=data.department_id, name=data.name,
                                       degree_level=data.degree_level, deleted_at=None).first():
        return fail("Programme already exists.", 409, "duplicate")
    p = DegreeProgramme(**data.model_dump())
    db.session.add(p)
    db.session.flush()
    audit("programme.create", "programme", p.id)
    db.session.commit()
    return ok(p.to_dict(), 201)


@bp.patch("/programmes/<int:pid>")
@permission_required("academic.manage")
def patch_programme(pid):
    p = DegreeProgramme.query.filter_by(id=pid, deleted_at=None).first()
    if not p:
        return fail("Programme not found.", 404, "not_found")
    if not can_access_university(p.department.university_id):
        return _deny()
    return _patch(DegreeProgramme, p, "programme")


@bp.delete("/programmes/<int:pid>")
@permission_required("academic.manage")
def delete_programme(pid):
    p = DegreeProgramme.query.filter_by(id=pid, deleted_at=None).first()
    if not p:
        return fail("Programme not found.", 404, "not_found")
    return _deny() if not can_access_university(p.department.university_id) else _soft_delete(p, "programme")
