"""Multi-university academic hierarchy.

University -> Campus -> (Faculty) -> Department -> Degree Programme
Faculty is optional: a department may hang directly off a university/campus.
"""
from ..extensions import db
from .base import AcademicStructure, SoftDeleteMixin, Status, TimestampMixin


class University(db.Model, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "universities"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False, unique=True)
    short_name = db.Column(db.String(30), nullable=False, unique=True)
    country = db.Column(db.String(80), nullable=False, index=True)
    city = db.Column(db.String(80))
    website = db.Column(db.String(255))
    email_domain = db.Column(db.String(120))
    description = db.Column(db.Text)
    logo_path = db.Column(db.String(255))
    status = db.Column(db.String(20), nullable=False, default=Status.ACTIVE, index=True)

    campuses = db.relationship("Campus", back_populates="university", lazy="dynamic")
    departments = db.relationship("Department", back_populates="university", lazy="dynamic")

    def to_dict(self):
        return {
            "id": self.id, "name": self.name, "short_name": self.short_name,
            "country": self.country, "city": self.city, "website": self.website,
            "email_domain": self.email_domain, "description": self.description,
            "logo_path": self.logo_path, "status": self.status,
        }


class Campus(db.Model, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "campuses"
    __table_args__ = (db.UniqueConstraint("university_id", "name", name="uq_campus_university_name"),)

    id = db.Column(db.Integer, primary_key=True)
    university_id = db.Column(db.Integer, db.ForeignKey("universities.id", ondelete="CASCADE"), nullable=False, index=True)
    name = db.Column(db.String(150), nullable=False)
    city = db.Column(db.String(80))
    address = db.Column(db.String(255))
    status = db.Column(db.String(20), nullable=False, default=Status.ACTIVE)

    university = db.relationship("University", back_populates="campuses")

    def to_dict(self):
        return {"id": self.id, "university_id": self.university_id, "name": self.name,
                "city": self.city, "address": self.address, "status": self.status}


class Faculty(db.Model, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "faculties"
    __table_args__ = (db.UniqueConstraint("university_id", "name", name="uq_faculty_university_name"),)

    id = db.Column(db.Integer, primary_key=True)
    university_id = db.Column(db.Integer, db.ForeignKey("universities.id", ondelete="CASCADE"), nullable=False, index=True)
    campus_id = db.Column(db.Integer, db.ForeignKey("campuses.id", ondelete="SET NULL"), nullable=True)
    name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text)
    status = db.Column(db.String(20), nullable=False, default=Status.ACTIVE)

    def to_dict(self):
        return {"id": self.id, "university_id": self.university_id, "campus_id": self.campus_id,
                "name": self.name, "description": self.description, "status": self.status}


class Department(db.Model, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "departments"
    __table_args__ = (db.UniqueConstraint("university_id", "campus_id", "name", name="uq_department_scope_name"),)

    id = db.Column(db.Integer, primary_key=True)
    university_id = db.Column(db.Integer, db.ForeignKey("universities.id", ondelete="CASCADE"), nullable=False, index=True)
    campus_id = db.Column(db.Integer, db.ForeignKey("campuses.id", ondelete="SET NULL"), nullable=True, index=True)
    faculty_id = db.Column(db.Integer, db.ForeignKey("faculties.id", ondelete="SET NULL"), nullable=True, index=True)
    name = db.Column(db.String(150), nullable=False)
    discipline = db.Column(db.String(100), index=True)  # e.g. "Engineering", "Business"
    description = db.Column(db.Text)
    status = db.Column(db.String(20), nullable=False, default=Status.ACTIVE)

    university = db.relationship("University", back_populates="departments")
    programmes = db.relationship("DegreeProgramme", back_populates="department", lazy="dynamic")

    def to_dict(self):
        return {"id": self.id, "university_id": self.university_id, "campus_id": self.campus_id,
                "faculty_id": self.faculty_id, "name": self.name, "discipline": self.discipline,
                "description": self.description, "status": self.status}


class DegreeProgramme(db.Model, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "degree_programmes"
    __table_args__ = (db.UniqueConstraint("department_id", "name", "degree_level", name="uq_programme_dept_name_level"),)

    id = db.Column(db.Integer, primary_key=True)
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id", ondelete="CASCADE"), nullable=False, index=True)
    name = db.Column(db.String(200), nullable=False)
    degree_level = db.Column(db.String(20), nullable=False, index=True)
    duration_years = db.Column(db.Float)
    academic_structure = db.Column(db.String(10), nullable=False, default=AcademicStructure.SEMESTER)
    total_terms = db.Column(db.Integer)  # semesters or years depending on structure
    status = db.Column(db.String(20), nullable=False, default=Status.ACTIVE)

    department = db.relationship("Department", back_populates="programmes")

    def to_dict(self):
        return {"id": self.id, "department_id": self.department_id, "name": self.name,
                "degree_level": self.degree_level, "duration_years": self.duration_years,
                "academic_structure": self.academic_structure, "total_terms": self.total_terms,
                "status": self.status}
