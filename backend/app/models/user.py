"""Users, roles, permissions and student profile data."""
from flask import current_app
from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db, login_manager
from .base import DateTime6, SoftDeleteMixin, Status, TimestampMixin, utcnow

role_permissions = db.Table(
    "role_permissions",
    db.Column("role_id", db.Integer, db.ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
    db.Column("permission_id", db.Integer, db.ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True),
)


class Permission(db.Model):
    __tablename__ = "permissions"
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(80), nullable=False, unique=True)
    description = db.Column(db.String(255))


class Role(db.Model):
    __tablename__ = "roles"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(40), nullable=False, unique=True)
    description = db.Column(db.String(255))
    permissions = db.relationship("Permission", secondary=role_permissions, lazy="selectin")


class User(UserMixin, db.Model, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), nullable=False, unique=True)
    password_hash = db.Column(db.String(255), nullable=False)
    full_name = db.Column(db.String(150), nullable=False)
    phone = db.Column(db.String(30))
    role_id = db.Column(db.Integer, db.ForeignKey("roles.id"), nullable=False, index=True)
    # Scope for university admins/reviewers/students. NULL for super admin / organizations.
    university_id = db.Column(db.Integer, db.ForeignKey("universities.id", ondelete="SET NULL"), nullable=True, index=True)
    status = db.Column(db.String(20), nullable=False, default=Status.ACTIVE, index=True)
    preferred_language = db.Column(db.String(5), nullable=False, default="en")
    email_notifications = db.Column(db.Boolean, nullable=False, default=True)
    last_login_at = db.Column(DateTime6)
    failed_logins = db.Column(db.Integer, nullable=False, default=0)
    locked_until = db.Column(DateTime6)

    role = db.relationship("Role", lazy="joined")
    profile = db.relationship("StudentProfile", back_populates="user", uselist=False, cascade="all, delete-orphan")

    # ---- password handling ----
    def set_password(self, raw: str) -> None:
        method = current_app.config.get("PASSWORD_HASH_METHOD", "pbkdf2:sha256:600000")
        self.password_hash = generate_password_hash(raw, method=method)

    def check_password(self, raw: str) -> bool:
        return check_password_hash(self.password_hash, raw)

    # ---- authorization helpers ----
    @property
    def role_name(self) -> str:
        return self.role.name if self.role else ""

    def has_role(self, *names: str) -> bool:
        return self.role_name in names

    def has_permission(self, code: str) -> bool:
        if self.role_name == "super_admin":
            return True
        return any(p.code == code for p in (self.role.permissions if self.role else []))

    @property
    def is_active(self) -> bool:  # Flask-Login hook
        return self.status == Status.ACTIVE and self.deleted_at is None

    def to_dict(self):
        return {"id": self.id, "email": self.email, "full_name": self.full_name, "role": self.role_name,
                "university_id": self.university_id, "status": self.status,
                "preferred_language": self.preferred_language}


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


class Skill(db.Model):
    __tablename__ = "skills"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, unique=True)


class Interest(db.Model):
    __tablename__ = "interests"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, unique=True)


student_skills = db.Table(
    "student_skills",
    db.Column("student_profile_id", db.Integer, db.ForeignKey("student_profiles.id", ondelete="CASCADE"), primary_key=True),
    db.Column("skill_id", db.Integer, db.ForeignKey("skills.id", ondelete="CASCADE"), primary_key=True),
)
student_interests = db.Table(
    "student_interests",
    db.Column("student_profile_id", db.Integer, db.ForeignKey("student_profiles.id", ondelete="CASCADE"), primary_key=True),
    db.Column("interest_id", db.Integer, db.ForeignKey("interests.id", ondelete="CASCADE"), primary_key=True),
)


class StudentProfile(db.Model, TimestampMixin):
    __tablename__ = "student_profiles"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True)
    university_id = db.Column(db.Integer, db.ForeignKey("universities.id"), nullable=False, index=True)
    campus_id = db.Column(db.Integer, db.ForeignKey("campuses.id"), nullable=True)
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"), nullable=False, index=True)
    programme_id = db.Column(db.Integer, db.ForeignKey("degree_programmes.id"), nullable=False, index=True)
    degree_level = db.Column(db.String(20), nullable=False)
    semester = db.Column(db.Integer)
    academic_year = db.Column(db.Integer)
    cgpa = db.Column(db.Float)
    career_goals = db.Column(db.Text)
    academic_preferences = db.Column(db.Text)  # comma separated
    preferred_categories = db.Column(db.Text)  # comma separated category slugs
    preferred_location = db.Column(db.String(120))
    linkedin_url = db.Column(db.String(255))
    github_url = db.Column(db.String(255))
    portfolio_url = db.Column(db.String(255))
    profile_public = db.Column(db.Boolean, nullable=False, default=False)

    user = db.relationship("User", back_populates="profile")
    university = db.relationship("University")
    campus = db.relationship("Campus")
    department = db.relationship("Department")
    programme = db.relationship("DegreeProgramme")
    skills = db.relationship("Skill", secondary=student_skills, lazy="selectin")
    interests = db.relationship("Interest", secondary=student_interests, lazy="selectin")

    @staticmethod
    def _split(value):
        return [v.strip() for v in (value or "").split(",") if v.strip()]

    def to_engine_input(self) -> dict:
        """Dict in the shape expected by ``ai_engine`` (student contract)."""
        return {
            "student_id": self.id,
            "university_id": self.university_id,
            "campus_id": self.campus_id,
            "department_id": self.department_id,
            "programme_id": self.programme_id,
            "department_name": self.department.name if self.department else None,
            "programme_name": self.programme.name if self.programme else None,
            "degree_level": self.degree_level,
            "semester": self.semester,
            "academic_year": self.academic_year,
            "skills": [s.name for s in self.skills],
            "interests": [i.name for i in self.interests],
            "academic_preferences": self._split(self.academic_preferences),
            "cgpa": self.cgpa,
            "career_goals": self._split(self.career_goals),
            "preferred_categories": self._split(self.preferred_categories),
            "preferred_location": self.preferred_location,
            "preferred_language": self.user.preferred_language if self.user else "en",
        }

    def completion(self) -> dict:
        checks = {
            "skills": bool(self.skills), "interests": bool(self.interests), "cgpa": self.cgpa is not None,
            "career_goals": bool((self.career_goals or "").strip()),
            "preferred_categories": bool((self.preferred_categories or "").strip()),
            "semester": self.semester is not None or self.academic_year is not None,
            "phone": bool(self.user and self.user.phone), "linkedin_url": bool(self.linkedin_url),
        }
        done = sum(checks.values())
        return {"percent": round(100 * done / len(checks)), "missing": [k for k, v in checks.items() if not v]}


class PasswordResetToken(db.Model):
    __tablename__ = "password_reset_tokens"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = db.Column(db.String(64), nullable=False, unique=True)
    expires_at = db.Column(DateTime6, nullable=False)
    used_at = db.Column(DateTime6)
    created_at = db.Column(DateTime6, nullable=False, default=utcnow)
