import pytest

from app import create_app
from app.cli import seed_categories
from app.extensions import db
from app.models import (Campus, DegreeProgramme, Department, Role, University, User)
from app.services.rbac import seed_roles_and_permissions


@pytest.fixture()
def app():
    app = create_app("testing")

    @app.teardown_request
    def _forget_login_user(exc):
        # The fixture keeps one app context open, so ``g`` outlives requests and Flask-Login's cached
        # user would leak between test clients. In production each request has its own ``g``.
        from flask import g
        g.pop("_login_user", None)

    with app.app_context():
        db.create_all()
        seed_roles_and_permissions()
        seed_categories()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def make_user(email, role, password="Passw0rdX", university_id=None, name="Test User"):
    u = User(email=email, full_name=name, role_id=Role.query.filter_by(name=role).one().id,
             university_id=university_id)
    u.set_password(password)
    db.session.add(u)
    db.session.commit()
    return u


def login(client, email, password="Passw0rdX"):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


@pytest.fixture()
def academic(app):
    """Two universities, each with a campus, departments and programmes (different structures)."""
    out = {}
    for key, name, short in (("a", "Alpha University", "AU"), ("b", "Beta Institute", "BI")):
        uni = University(name=name, short_name=short, country="Pakistan", city="Mardan")
        db.session.add(uni)
        db.session.flush()
        campus = Campus(university_id=uni.id, name=f"{short} Main Campus")
        db.session.add(campus)
        db.session.flush()
        cs = Department(university_id=uni.id, campus_id=campus.id, name="Computer Science", discipline="Computing")
        biz = Department(university_id=uni.id, name="Business Administration", discipline="Business")
        db.session.add_all([cs, biz])
        db.session.flush()
        bscs = DegreeProgramme(department_id=cs.id, name="BS Computer Science", degree_level="bachelors",
                               duration_years=4, academic_structure="semester", total_terms=8)
        mba = DegreeProgramme(department_id=biz.id, name="MBA", degree_level="masters",
                              duration_years=2, academic_structure="year", total_terms=2)
        db.session.add_all([bscs, mba])
        db.session.flush()
        out[key] = dict(uni=uni.id, campus=campus.id, cs=cs.id, biz=biz.id, bscs=bscs.id, mba=mba.id)
    db.session.commit()
    return out


def student_payload(ids, **over):
    p = dict(full_name="Ayesha Khan", email="ayesha@example.com", password="Passw0rdX",
             university_id=ids["uni"], campus_id=ids["campus"], department_id=ids["cs"],
             programme_id=ids["bscs"], degree_level="bachelors", semester=5,
             skills=["Python"], interests=["AI"])
    p.update(over)
    return p
