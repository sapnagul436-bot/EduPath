"""Demo data: ``flask --app run seed-demo``.

Builds a complete, browsable EduPath through the application's own HTTP API (so every record passes the same
validation, workflow and audit as real data): 5 universities with their departments and programmes, staff of every
role, verified and unverified organizations, 16 students across disciplines and 38 opportunities in every workflow state.

HONESTY: the opportunities are **samples**. Providers use ``example.com`` links and each description says so; none
is a real offer and none has a real deadline. Deadlines are relative to the day the command runs. Universities are
real institutions, but their department/programme lists here are illustrative and are editable by an administrator.
All accounts share one well-known demo password: never load this data into a production system.
"""
from __future__ import annotations

from datetime import timedelta

from flask import current_app

from .extensions import db, limiter
from .models import Department, DegreeProgramme, Organization, Role, University, User
from .models.academic import Campus, Faculty
from .services.opportunities import today
from .services.rbac import seed_roles_and_permissions

DEMO_PASSWORD = "EduPath@Demo1"
SAMPLE = "Sample opportunity created for demonstration; it is not a real offer. "

# short, name, city, [(department, discipline, [(programme, level, years, terms)])]
CS = ("Computer Science", "Computing", [("BS Computer Science", "bachelors", 4, 8), ("MS Computer Science", "masters", 2, 4)])
UNIS = [
    ("UETM", "UET Mardan", "Mardan", [
        CS, ("Software Engineering", "Computing", [("BS Software Engineering", "bachelors", 4, 8)]),
        ("Electrical Engineering", "Engineering", [("BSc Electrical Engineering", "bachelors", 4, 8)]),
        ("Civil Engineering", "Engineering", [("BSc Civil Engineering", "bachelors", 4, 8)]),
        ("Mechanical Engineering", "Engineering", [("BSc Mechanical Engineering", "bachelors", 4, 8)]),
        ("Business Administration", "Business", [("BBA", "bachelors", 4, 8), ("MBA", "masters", 2, 4)])]),
    ("UOP", "University of Peshawar", "Peshawar", [
        CS, ("Physics", "Sciences", [("BS Physics", "bachelors", 4, 8)]),
        ("Chemistry", "Sciences", [("BS Chemistry", "bachelors", 4, 8)]),
        ("Economics", "Social Sciences", [("BS Economics", "bachelors", 4, 8)]),
        ("English Literature", "Humanities", [("BS English", "bachelors", 4, 8)]),
        ("Law", "Law", [("LLB", "bachelors", 5, 10)])]),
    ("NUST", "National University of Sciences and Technology", "Islamabad", [
        CS, ("Electrical Engineering", "Engineering", [("BE Electrical Engineering", "bachelors", 4, 8)]),
        ("Mechanical Engineering", "Engineering", [("BE Mechanical Engineering", "bachelors", 4, 8)]),
        ("Business Administration", "Business", [("BBA", "bachelors", 4, 8), ("MBA", "masters", 2, 4)]),
        ("Mathematics", "Sciences", [("BS Mathematics", "bachelors", 4, 8)]),
        ("Architecture", "Design", [("B.Arch", "bachelors", 5, 10)])]),
    ("LUMS", "Lahore University of Management Sciences", "Lahore", [
        CS, ("Management", "Business", [("BSc Management Science", "bachelors", 4, 8), ("MBA", "masters", 2, 4)]),
        ("Economics", "Social Sciences", [("BSc Economics", "bachelors", 4, 8)]),
        ("Law", "Law", [("LLB", "bachelors", 5, 10)]),
        ("Social Sciences", "Social Sciences", [("BSc Social Sciences", "bachelors", 4, 8)])]),
    ("AKU", "Aga Khan University", "Karachi", [
        ("Medicine", "Health", [("MBBS", "bachelors", 5, 10)]),
        ("Nursing", "Health", [("BSc Nursing", "bachelors", 4, 8)]),
        ("Biological Sciences", "Sciences", [("BS Biological Sciences", "bachelors", 4, 8)]),
        ("Public Health", "Health", [("MSc Public Health", "masters", 2, 4)])]),
]
# name, email, uni, department, programme, level, semester, cgpa, skills, interests, language
STUDENTS = [
    ("Ayesha Khan", "ayesha.khan@example.com", "UETM", "Computer Science", "BS Computer Science", "bachelors", 5, 3.4, ["Python", "SQL", "Machine Learning"], ["Artificial Intelligence", "Data Science"], "en"),
    ("Bilal Ahmad", "bilal.ahmad@example.com", "UETM", "Electrical Engineering", "BSc Electrical Engineering", "bachelors", 6, 3.1, ["MATLAB", "Circuit Design"], ["Renewable Energy", "Robotics"], "en"),
    ("Hira Noor", "hira.noor@example.com", "UETM", "Business Administration", "BBA", "bachelors", 3, 3.6, ["Excel", "Communication"], ["Marketing", "Entrepreneurship"], "ur"),
    ("Usman Ali", "usman.ali@example.com", "UETM", "Civil Engineering", "BSc Civil Engineering", "bachelors", 7, 2.9, ["AutoCAD", "Surveying"], ["Construction", "Sustainability"], "en"),
    ("Sana Gul", "sana.gul@example.com", "UETM", "Software Engineering", "BS Software Engineering", "bachelors", 4, 3.8, ["JavaScript", "React", "Git"], ["Web Development", "Cloud Computing"], "en"),
    ("Imran Shah", "imran.shah@example.com", "UOP", "Economics", "BS Economics", "bachelors", 6, 3.3, ["Statistics", "Excel"], ["Public Policy", "Development"], "en"),
    ("Mehwish Zafar", "mehwish.zafar@example.com", "UOP", "Computer Science", "BS Computer Science", "bachelors", 2, 3.0, ["Python"], ["Cyber Security"], "ur"),
    ("Farhan Iqbal", "farhan.iqbal@example.com", "UOP", "Law", "LLB", "bachelors", 5, 3.2, ["Legal Writing", "Research"], ["Human Rights", "Policy"], "en"),
    ("Zainab Raza", "zainab.raza@example.com", "NUST", "Computer Science", "MS Computer Science", "masters", 2, 3.7, ["Python", "Deep Learning", "Research"], ["Artificial Intelligence", "Robotics"], "en"),
    ("Hamza Tariq", "hamza.tariq@example.com", "NUST", "Mechanical Engineering", "BE Mechanical Engineering", "bachelors", 5, 3.0, ["SolidWorks", "Thermodynamics"], ["Manufacturing", "Renewable Energy"], "en"),
    ("Rabia Anwar", "rabia.anwar@example.com", "NUST", "Architecture", "B.Arch", "bachelors", 6, 3.5, ["AutoCAD", "Sketching"], ["Sustainability", "Urban Design"], "en"),
    ("Daniyal Malik", "daniyal.malik@example.com", "LUMS", "Management", "MBA", "masters", 3, 3.5, ["Finance", "Excel", "Leadership"], ["Entrepreneurship", "Finance"], "en"),
    ("Maryam Siddiqui", "maryam.siddiqui@example.com", "LUMS", "Computer Science", "BS Computer Science", "bachelors", 7, 3.9, ["Python", "C++", "Algorithms"], ["Artificial Intelligence", "Research"], "en"),
    ("Kamran Yousaf", "kamran.yousaf@example.com", "LUMS", "Social Sciences", "BSc Social Sciences", "bachelors", 4, 3.4, ["Research", "Writing"], ["Development", "Education"], "ur"),
    ("Fatima Baig", "fatima.baig@example.com", "AKU", "Medicine", "MBBS", "bachelors", 6, 3.6, ["Biology", "Patient Care"], ["Public Health", "Research"], "en"),
    ("Ali Raza", "ali.raza@example.com", "AKU", "Nursing", "BSc Nursing", "bachelors", 3, 3.2, ["Patient Care", "First Aid"], ["Community Health"], "en"),
]
STAFF = [  # email, name, role, university short name (None = all)
    ("superadmin@example.com", "Super Administrator", "super_admin", None),
    ("reviewer.global@example.com", "Global Reviewer", "reviewer", None),
] + [(f"admin.{u[0].lower()}@example.com", f"{u[0]} Administrator", "university_admin", u[0]) for u in UNIS] + [
    ("reviewer.uetm@example.com", "UETM Reviewer", "reviewer", "UETM"),
    ("reviewer.nust@example.com", "NUST Reviewer", "reviewer", "NUST"),
]
ORGS = [("org.techbridge@example.com", "TechBridge Sample Ltd", "company", True),
        ("org.hopefund@example.com", "Hope Education Sample Fund", "ngo", True),
        ("org.pending@example.com", "Pending Sample Foundation", "ngo", False)]

# title, category, provider-key, summary, departments (None = any), levels, semesters, min_cgpa, skills, interests, days, location, city, owner, final stage
ALL = None
OPPS = [
    ("Sample AI Research Internship", "research-internship", "T", "Assist a research team with machine-learning experiments.", ["Computer Science", "Software Engineering"], ["bachelors", "masters"], [5, 6, 7, 8], 3.0, ["Python", "Machine Learning"], ["Artificial Intelligence"], 28, "hybrid", "Islamabad", "T", "published"),
    ("Sample Web Development Internship", "internship", "T", "Build features for a sample web product with React and Git.", ["Computer Science", "Software Engineering"], ["bachelors"], [4, 5, 6, 7], 2.8, ["JavaScript", "React"], ["Web Development"], 21, "online", "", "T", "published"),
    ("Sample Data Science Bootcamp", "training", "T", "Eight-week introduction to data analysis with Python and SQL.", ["Computer Science", "Software Engineering", "Economics", "Mathematics"], ["bachelors", "masters"], None, None, ["Python", "SQL"], ["Data Science"], 45, "online", "", "T", "published"),
    ("Sample Cyber Security Workshop", "workshop", "T", "Hands-on workshop on secure software and network basics.", ["Computer Science", "Software Engineering"], ["bachelors"], [3, 4, 5, 6], None, ["Python"], ["Cyber Security"], 12, "onsite", "Lahore", "T", "published"),
    ("Sample Cloud Computing Certification Course", "online-course", "T", "Self-paced course covering cloud fundamentals.", ["Computer Science", "Software Engineering", "Electrical Engineering"], ["bachelors"], None, None, [], ["Cloud Computing"], 60, "online", "", "T", "published"),
    ("Sample National Hackathon", "hackathon", "T", "Weekend hackathon for student teams; prizes are samples.", ["Computer Science", "Software Engineering", "Electrical Engineering"], None, None, None, [], ["Artificial Intelligence", "Robotics"], 18, "onsite", "Islamabad", "T", "published"),
    ("Sample Renewable Energy Internship", "internship", "T", "Support a solar-installation team on site visits and reports.", ["Electrical Engineering", "Mechanical Engineering"], ["bachelors"], [5, 6, 7, 8], 2.8, ["MATLAB"], ["Renewable Energy"], 30, "onsite", "Peshawar", "T", "published"),
    ("Sample Robotics Competition", "competition", "T", "Inter-university robotics challenge; teams of four.", ["Electrical Engineering", "Mechanical Engineering", "Computer Science"], ["bachelors"], None, None, [], ["Robotics"], 40, "onsite", "Karachi", "T", "published"),
    ("Sample Civil Infrastructure Training", "training", "T", "Two-week training on site supervision and quality control.", ["Civil Engineering"], ["bachelors"], [6, 7, 8], None, ["AutoCAD"], ["Construction"], 35, "onsite", "Mardan", "T", "published"),
    ("Sample Sustainable Design Competition", "competition", "H", "Design a low-energy building concept.", ["Architecture", "Civil Engineering"], ["bachelors"], None, None, [], ["Sustainability"], 50, "online", "", "H", "published"),
    ("Sample Merit Scholarship", "scholarship", "H", "Tuition support for high-achieving students.", ALL, ["bachelors"], None, 3.5, [], [], 25, "onsite", "", "H", "published"),
    ("Sample Need-Based Financial Aid", "financial-aid", "H", "Financial aid for students facing hardship; documents required.", ALL, ["bachelors", "masters"], None, None, [], [], 33, "onsite", "", "H", "published"),
    ("Sample Women in STEM Scholarship", "scholarship", "H", "Scholarship for women studying science, technology or engineering.", ["Computer Science", "Software Engineering", "Electrical Engineering", "Mechanical Engineering", "Physics", "Mathematics", "Chemistry"], ["bachelors", "masters"], None, 3.0, [], [], 55, "onsite", "", "H", "published"),
    ("Sample Graduate Research Fellowship", "fellowship", "H", "One-year fellowship for MS students with a research proposal.", ["Computer Science", "Physics", "Chemistry", "Mathematics", "Biological Sciences"], ["masters"], None, 3.5, ["Research"], ["Research"], 70, "hybrid", "", "H", "published"),
    ("Sample Business Case Competition", "competition", "T", "Teams solve a marketing case in 48 hours.", ["Business Administration", "Management"], None, None, None, ["Excel"], ["Marketing", "Entrepreneurship"], 15, "onsite", "Lahore", "T", "published"),
    ("Sample Finance Internship", "internship", "T", "Support a finance team with reporting and analysis.", ["Business Administration", "Management", "Economics"], ["bachelors", "masters"], None, 3.0, ["Excel", "Finance"], ["Finance"], 26, "onsite", "Karachi", "T", "published"),
    ("Sample Startup Incubation Programme", "entrepreneurship", "H", "Three-month programme for student founders.", ALL, None, None, None, [], ["Entrepreneurship"], 80, "hybrid", "Islamabad", "H", "published"),
    ("Sample Marketing Analytics Workshop", "workshop", "T", "Introduction to marketing analytics tools.", ["Business Administration", "Management"], None, None, None, ["Excel"], ["Marketing"], 9, "online", "", "T", "published"),
    ("Sample Public Policy Fellowship", "fellowship", "H", "Placement with a policy research group.", ["Economics", "Social Sciences", "Law"], ["bachelors", "masters"], [5, 6, 7, 8], 3.2, ["Research", "Writing"], ["Public Policy", "Development"], 60, "onsite", "Islamabad", "H", "published"),
    ("Sample Legal Aid Internship", "internship", "H", "Assist a legal-aid clinic with research and drafting.", ["Law"], ["bachelors"], [5, 6, 7, 8, 9, 10], None, ["Legal Writing"], ["Human Rights"], 22, "onsite", "Peshawar", "H", "published"),
    ("Sample Moot Court Competition", "competition", "H", "National moot court for law students.", ["Law"], ["bachelors"], None, None, ["Legal Writing"], ["Human Rights"], 38, "onsite", "Lahore", "H", "published"),
    ("Sample Economics Research Seminar", "seminar", "H", "One-day seminar on development economics.", ["Economics", "Social Sciences"], None, None, None, [], ["Development"], 6, "onsite", "Peshawar", "H", "published"),
    ("Sample Clinical Observership", "internship", "H", "Short observership in a teaching hospital for medical students.", ["Medicine"], ["bachelors"], [6, 7, 8, 9, 10], 3.0, ["Patient Care"], ["Public Health"], 42, "onsite", "Karachi", "H", "published"),
    ("Sample Community Health Fellowship", "fellowship", "H", "Field fellowship in community health outreach.", ["Nursing", "Public Health", "Medicine"], ["bachelors", "masters"], None, None, [], ["Community Health", "Public Health"], 48, "onsite", "", "H", "published"),
    ("Sample Biology Lab Research Opportunity", "research", "H", "Join a laboratory project as a student researcher.", ["Biological Sciences", "Chemistry", "Medicine"], ["bachelors"], [5, 6, 7, 8], 3.2, ["Biology"], ["Research"], 36, "onsite", "Karachi", "H", "published"),
    ("Sample Physics Olympiad Training", "training", "H", "Preparation camp for a national physics contest.", ["Physics", "Mathematics"], ["bachelors"], None, None, [], [], 29, "onsite", "Peshawar", "H", "published"),
    ("Sample Exchange Semester Abroad", "exchange", "H", "Study one semester at a partner university; sample only.", ALL, ["bachelors"], [4, 5, 6], 3.4, [], [], 90, "onsite", "", "H", "published"),
    ("Sample Public Speaking Seminar", "seminar", "T", "Practical seminar on presenting your work.", ALL, None, None, None, ["Communication"], [], 8, "online", "", "T", "published"),
    ("Sample Career Fair Conference", "conference", "T", "Meet employers and attend short talks.", ALL, ["bachelors", "masters"], None, None, [], [], 14, "onsite", "Lahore", "T", "published"),
    ("Sample Government Internship Programme", "government-programme", "H", "Placement in a government department.", ALL, ["bachelors"], [6, 7, 8], 2.8, [], ["Public Policy"], 52, "onsite", "Islamabad", "H", "published"),
    ("Sample Innovation Challenge", "innovation", "T", "Pitch an innovation idea to a panel.", ALL, None, None, None, [], ["Entrepreneurship"], 24, "hybrid", "", "T", "published"),
    ("Sample Graduate Job: Junior Analyst", "job", "T", "Entry-level analyst role for recent graduates.", ["Economics", "Business Administration", "Management", "Computer Science", "Mathematics"], ["bachelors"], [8], 3.0, ["Excel"], ["Data Science", "Finance"], 32, "onsite", "Karachi", "T", "published"),
    ("Sample Professional Certification Preparation", "certification", "T", "Exam-preparation programme for an industry certificate.", ["Computer Science", "Software Engineering", "Electrical Engineering"], ["bachelors"], [6, 7, 8], None, [], ["Cloud Computing"], 47, "online", "", "T", "published"),
    ("Sample HEC Initiative: Indigenous Merit Support", "hec-initiative", "H", "Illustrative national merit-support initiative.", ALL, ["bachelors"], None, 3.0, [], [], 62, "onsite", "Islamabad", "H", "published"),
    ("Sample Archived Scholarship (closed)", "scholarship", "H", "An earlier scholarship round that has been archived.", ALL, ["bachelors"], None, None, [], [], 20, "onsite", "", "H", "archived"),
    # not public: for the reviewer / administrator dashboards
    ("Sample Pending: Mobile App Internship", "internship", "T", "Awaiting review.", ["Computer Science", "Software Engineering"], ["bachelors"], None, None, ["JavaScript"], [], 40, "online", "", "T", "pending_review"),
    ("Sample Pending: Teaching Assistant Programme", "job", "H", "Awaiting review.", ALL, ["masters"], None, None, [], [], 44, "onsite", "", "H", "pending_review"),
    ("Sample In Review: Data Engineering Fellowship", "fellowship", "T", "A reviewer is checking this one.", ["Computer Science"], ["masters"], None, 3.3, ["SQL"], ["Data Science"], 65, "hybrid", "", "T", "under_review"),
    ("Sample Verified: Green Energy Challenge", "competition", "H", "Verified, waiting for approval.", ["Electrical Engineering", "Mechanical Engineering"], None, None, None, [], ["Renewable Energy"], 58, "online", "", "H", "verified"),
    ("Sample Draft: Poetry Workshop", "workshop", "H", "Not submitted yet.", ["English Literature"], None, None, None, [], [], 33, "onsite", "Peshawar", "H", "draft"),
]
# Opportunities a university publishes itself (owner = that university), so each administrator has real work to do.
# short, title, category, summary, departments, levels, semesters, min_cgpa, skills, interests, days, location, city, final stage
UNI_OPPS = [
    ("UETM", "Sample UETM Merit Scholarship", "scholarship", "Tuition waiver for UETM students with strong results.", None, ["bachelors"], None, 3.4, [], [], 28, "onsite", "Mardan", "published"),
    ("UETM", "Sample UETM Final Year Project Showcase", "competition", "Present your final-year project to industry guests.", ["Computer Science", "Software Engineering", "Electrical Engineering"], ["bachelors"], [7, 8], None, [], ["Artificial Intelligence"], 45, "onsite", "Mardan", "published"),
    ("UETM", "Sample UETM Engineering Skills Workshop", "workshop", "Campus workshop on practical lab and CAD skills.", ["Civil Engineering", "Mechanical Engineering", "Electrical Engineering"], ["bachelors"], [3, 4, 5, 6], None, ["AutoCAD"], [], 11, "onsite", "Mardan", "published"),
    ("UETM", "Sample UETM Research Assistantship", "research", "Part-time research assistant posts in the Computer Science department.", ["Computer Science"], ["bachelors", "masters"], [6, 7, 8], 3.2, ["Python", "Research"], ["Machine Learning"], 36, "onsite", "Mardan", "published"),
    ("UETM", "Sample UETM Career Counselling Seminar", "seminar", "Open seminar on choosing a career path after graduation.", None, None, None, None, [], [], 7, "onsite", "Mardan", "published"),
    ("UETM", "Sample UETM Summer Internship Programme", "internship", "Internal placement programme with local companies.", ["Business Administration", "Computer Science", "Software Engineering"], ["bachelors"], [5, 6, 7], 2.7, [], [], 55, "onsite", "Mardan", "pending_review"),
    ("UETM", "Sample UETM Innovation Grant", "innovation", "Small grants for student prototypes.", None, None, None, None, [], ["Entrepreneurship"], 62, "onsite", "Mardan", "under_review"),
    ("UETM", "Sample UETM Alumni Mentoring Programme", "training", "Pairs final-year students with alumni mentors.", None, ["bachelors"], [7, 8], None, [], [], 70, "hybrid", "Mardan", "verified"),
    ("UETM", "Sample UETM Draft: Robotics Club Call", "competition", "Not submitted yet.", ["Electrical Engineering", "Mechanical Engineering"], None, None, None, [], ["Robotics"], 48, "onsite", "Mardan", "draft"),
    ("NUST", "Sample NUST Graduate Fellowship", "fellowship", "Fellowship for NUST master's students.", None, ["masters"], None, 3.5, ["Research"], [], 52, "onsite", "Islamabad", "published"),
    ("NUST", "Sample NUST Open Hackathon", "hackathon", "Campus-hosted hackathon open to students.", ["Computer Science", "Electrical Engineering"], None, None, None, [], ["Artificial Intelligence"], 20, "onsite", "Islamabad", "published"),
    ("UOP", "Sample UOP Draft: Language Exchange Circle", "workshop", "Not submitted yet.", ["English Literature"], None, None, None, [], [], 30, "onsite", "Peshawar", "draft"),
    ("LUMS", "Sample LUMS Draft: Entrepreneurship Lecture", "seminar", "Not submitted yet.", None, None, None, None, [], ["Entrepreneurship"], 26, "onsite", "Lahore", "draft"),
    ("AKU", "Sample AKU Draft: Clinical Skills Day", "workshop", "Not submitted yet.", ["Medicine"], ["bachelors"], None, None, [], [], 34, "onsite", "Karachi", "draft"),
]
# Organization submissions open only to one university: that university's staff can review and publish them.
ORG_UNI_OPPS = [
    ("UETM", "T", "Sample Campus Recruitment Drive (UETM only)", "job", "Recruitment drive open to UETM graduating students.", ["Computer Science", "Software Engineering", "Electrical Engineering"], ["bachelors"], [8], 2.8, [], [], 33, "onsite", "Mardan", "published"),
    ("UETM", "H", "Sample UETM Women in Engineering Mentorship", "training", "Mentorship for UETM women engineering students.", ["Civil Engineering", "Mechanical Engineering", "Electrical Engineering"], ["bachelors"], None, None, [], [], 41, "hybrid", "Mardan", "pending_review"),
    ("UETM", "T", "Sample Industry Visit Programme (UETM only)", "workshop", "Guided visits to partner factories.", ["Mechanical Engineering", "Civil Engineering"], ["bachelors"], [4, 5, 6], None, [], [], 38, "onsite", "Mardan", "under_review"),
]
FACULTY_OF = {"Computing": "Faculty of Computing", "Engineering": "Faculty of Engineering",
              "Business": "Faculty of Management Sciences", "Sciences": "Faculty of Sciences",
              "Social Sciences": "Faculty of Social Sciences and Humanities", "Humanities": "Faculty of Social Sciences and Humanities",
              "Law": "Faculty of Law", "Health": "Faculty of Health Sciences", "Design": "Faculty of Architecture and Design"}
STAGES = ["draft", "pending_review", "under_review", "verified", "approved", "published", "archived"]


class _Client:
    """A test client whose every request runs in a fresh application context.

    Flask-Login caches the signed-in user on ``g``, and ``g`` is shared by all requests made inside one application
    context, so without this the second client would silently act as the first one's user."""

    def __init__(self):
        self._c = current_app.test_client()

    def _call(self, method, *a, **kw):
        with current_app.app_context():
            return getattr(self._c, method)(*a, **kw)

    def get(self, *a, **kw):
        return self._call("get", *a, **kw)

    def post(self, *a, **kw):
        return self._call("post", *a, **kw)

    def patch(self, *a, **kw):
        return self._call("patch", *a, **kw)


def _client():
    return _Client()


def _login(email):
    c = _client()
    r = c.post("/api/v1/auth/login", json={"email": email, "password": DEMO_PASSWORD})
    assert r.status_code == 200, (email, r.json)
    return c


def _ok(r, what):
    if r.status_code not in (200, 201):
        raise RuntimeError(f"seed step failed: {what}: {r.status_code} {r.get_json()}")
    return r.get_json()["data"]


def seed_demo() -> dict:
    """Create the demo data. Returns counts. Raises RuntimeError if demo data already exists."""
    if University.query.filter_by(short_name="UETM").first():
        raise RuntimeError("Demo data already exists (UET Mardan found); nothing was changed.")
    if University.query.count() or User.query.count():
        # never mix sample records into a database that already holds real data
        raise RuntimeError("The database is not empty; demo data is only loaded into an empty database. Nothing was changed.")
    from .cli import seed_categories
    current_app.config["WTF_CSRF_ENABLED"] = False
    limiter.enabled = False
    seed_roles_and_permissions()
    seed_categories()

    # ---- academic structure
    uni, dept, prog = {}, {}, {}
    for short, name, city, depts in UNIS:
        u = University(name=name, short_name=short, country="Pakistan", city=city)
        db.session.add(u)
        db.session.flush()
        c = Campus(university_id=u.id, name=f"{short} Main Campus", city=city)
        db.session.add(c)
        db.session.flush()
        uni[short] = (u, c)
        faculties = {}
        for dname, discipline, programmes in depts:
            fname = FACULTY_OF.get(discipline, "Faculty of Sciences")
            if fname not in faculties:
                faculties[fname] = Faculty(university_id=u.id, campus_id=c.id, name=fname)
                db.session.add(faculties[fname])
                db.session.flush()
            d = Department(university_id=u.id, campus_id=c.id, faculty_id=faculties[fname].id, name=dname, discipline=discipline)
            db.session.add(d)
            db.session.flush()
            dept[(short, dname)] = d
            for pname, level, years, terms in programmes:
                p = DegreeProgramme(department_id=d.id, name=pname, degree_level=level, duration_years=years,
                                    total_terms=terms)
                db.session.add(p)
                db.session.flush()
                prog[(short, pname)] = p

    # ---- staff
    roles = {r.name: r.id for r in Role.query.all()}
    for email, name, role, short in STAFF:
        u = User(email=email, full_name=name, role_id=roles[role], university_id=uni[short][0].id if short else None)
        u.set_password(DEMO_PASSWORD)
        db.session.add(u)
    db.session.commit()

    # ---- organizations (through the public registration API), then verified by direct update for the two good ones
    org_clients = {}
    for email, name, kind, verified in ORGS:
        c = _client()
        d = _ok(c.post("/api/v1/auth/register-organization", json=dict(
            contact_name=name.split()[0] + " Contact", email=email, password=DEMO_PASSWORD, organization_name=name,
            evidence_url="https://example.com/about")), f"register {email}")
        db.session.rollback()  # end this session's snapshot: the API call above committed in another session (MySQL REPEATABLE READ)
        o = db.session.get(Organization, d["organization"]["id"])
        o.org_type = kind
        if verified:
            o.verification_status = "verified"
        db.session.commit()
        org_clients[email] = c

    # ---- students (through the registration API)
    students = {}
    for name, email, short, dname, pname, level, sem, cgpa, skills, interests, lang in STUDENTS:
        c = _client()
        u, camp = uni[short]
        _ok(c.post("/api/v1/auth/register", json=dict(
            full_name=name, email=email, password=DEMO_PASSWORD, university_id=u.id, campus_id=camp.id,
            department_id=dept[(short, dname)].id, programme_id=prog[(short, pname)].id, degree_level=level,
            semester=sem, cgpa=cgpa, skills=skills, interests=interests)), f"register {email}")
        if lang != "en":
            db.session.rollback()  # see above: make the user the API just registered visible
            User.query.filter_by(email=email).one().preferred_language = lang
            db.session.commit()
        students[email] = c

    # ---- opportunities through the real workflow
    sa, rev = _login("superadmin@example.com"), _login("reviewer.global@example.com")
    t_client, h_client = org_clients[ORGS[0][0]], org_clients[ORGS[1][0]]
    admin_clients = {short: _login(f"admin.{short.lower()}@example.com") for short, *_ in UNIS}
    depts_by_name: dict[str, list[int]] = {}
    for (_, dname), d in dept.items():
        depts_by_name.setdefault(dname, []).append(d.id)
    day0 = today()
    published = 0
    for i, (title, cat, prov, summary, dnames, levels, sems, min_cgpa, skills, interests, days, loc, city, owner, stage) in enumerate(OPPS):
        provider = {"T": ORGS[0][1], "H": ORGS[1][1]}[prov]
        creator = t_client if owner == "T" else h_client
        body = dict(title=title, category=cat, provider_name=provider, summary=summary,
                    description=SAMPLE + summary, source_url=f"https://example.com/sample/{i + 1}",
                    application_url=f"https://example.com/sample/{i + 1}/apply", location_type=loc,
                    deadline=(day0 + timedelta(days=days)).isoformat(), required_skills=skills,
                    related_interests=interests, country="Pakistan")
        if city:
            body["city"] = city
        if dnames:
            body["eligible_department_ids"] = [x for n in dnames for x in depts_by_name.get(n, [])]
        if levels:
            body["eligible_degree_levels"] = levels
        if sems:
            body["eligible_semesters"] = sems
        if min_cgpa is not None:
            body["min_cgpa"] = min_cgpa
        oid = _ok(creator.post("/api/v1/opportunities", json=body), f"create {title}")["id"]
        steps = {"draft": 0, "pending_review": 1, "under_review": 2, "verified": 3, "approved": 4, "published": 5, "archived": 6}[stage]
        plan = [(creator, "submit"), (rev, "start_review"), (rev, "verify"), (sa, "approve"), (sa, "publish"), (sa, "archive")]
        for who, action in plan[:steps]:
            _ok(who.post(f"/api/v1/opportunities/{oid}/{action}", json={}), f"{action} {title}")
        published += stage == "published"

    # ---- university-owned opportunities and org items restricted to one university
    reviewers = {"UETM": _login("reviewer.uetm@example.com"), "NUST": _login("reviewer.nust@example.com")}

    def _dept_ids(short, names):
        return [dept[(short, n)].id for n in (names or []) if (short, n) in dept]

    def _drive(creator, short, body, stage, label):
        oid = _ok(creator.post("/api/v1/opportunities", json=body), f"create {label}")["id"]
        steps = {"draft": 0, "pending_review": 1, "under_review": 2, "verified": 3, "approved": 4, "published": 5}[stage]
        plan = [(creator, "submit"), (reviewers.get(short), "start_review"), (reviewers.get(short), "verify"),
                (admin_clients[short], "approve"), (admin_clients[short], "publish")]
        for who, action in plan[:steps]:
            _ok(who.post(f"/api/v1/opportunities/{oid}/{action}", json={}), f"{action} {label}")
        return stage == "published"

    for j, (short, title, cat, summary, dnames, levels, sems, min_cgpa, skills, interests, days, loc, city, stage) in enumerate(UNI_OPPS):
        uname = next(u[1] for u in UNIS if u[0] == short)
        body = dict(title=title, category=cat, provider_name=uname, summary=summary, description=SAMPLE + summary,
                    source_url=f"https://example.com/sample/u{j + 1}", application_url=f"https://example.com/sample/u{j + 1}/apply",
                    location_type=loc, deadline=(day0 + timedelta(days=days)).isoformat(), required_skills=skills,
                    related_interests=interests, country="Pakistan", city=city)
        if dnames:
            body["eligible_department_ids"] = _dept_ids(short, dnames)
        if levels:
            body["eligible_degree_levels"] = levels
        if sems:
            body["eligible_semesters"] = sems
        if min_cgpa is not None:
            body["min_cgpa"] = min_cgpa
        published += _drive(admin_clients[short], short, body, stage, title)
    for k, (short, prov, title, cat, summary, dnames, levels, sems, min_cgpa, skills, interests, days, loc, city, stage) in enumerate(ORG_UNI_OPPS):
        provider = {"T": ORGS[0][1], "H": ORGS[1][1]}[prov]
        body = dict(title=title, category=cat, provider_name=provider, summary=summary, description=SAMPLE + summary,
                    source_url=f"https://example.com/sample/o{k + 1}", application_url=f"https://example.com/sample/o{k + 1}/apply",
                    location_type=loc, deadline=(day0 + timedelta(days=days)).isoformat(), required_skills=skills,
                    related_interests=interests, country="Pakistan", city=city,
                    eligible_university_ids=[University.query.filter_by(short_name=short).one().id])
        if dnames:
            body["eligible_department_ids"] = _dept_ids(short, dnames)
        if levels:
            body["eligible_degree_levels"] = levels
        if sems:
            body["eligible_semesters"] = sems
        if min_cgpa is not None:
            body["min_cgpa"] = min_cgpa
        published += _drive(t_client if prov == "T" else h_client, short, body, stage, title)

    # ---- a little student activity so the dashboards and notification centre are not empty
    ayesha = students["ayesha.khan@example.com"]
    recs = _ok(ayesha.get("/api/v1/recommendations?limit=6"), "recommendations")
    for item in recs[:3]:
        _ok(ayesha.post("/api/v1/saved", json={"opportunity_id": item["opportunity_id"]}), "save")
    if recs:
        tid = _ok(ayesha.post("/api/v1/applications", json={"opportunity_id": recs[0]["opportunity_id"],
                                                             "status": "planning_to_apply"}), "track")["id"]
        _ok(ayesha.patch(f"/api/v1/applications/{tid}", json={"status": "applied", "note": "Sent my CV on the sample page."}), "applied")
    from .services.notifications import send_deadline_reminders
    db.session.rollback()  # fresh snapshot: the rows above were written by API sessions
    send_deadline_reminders()
    db.session.commit()
    return {"universities": len(UNIS), "departments": len(dept), "programmes": len(prog),
            "staff": len(STAFF), "organizations": len(ORGS), "students": len(STUDENTS),
            "opportunities": len(OPPS) + len(UNI_OPPS) + len(ORG_UNI_OPPS), "published": published, "password": DEMO_PASSWORD}
