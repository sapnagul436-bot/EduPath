"""/api/v1/auth — register, login, logout, me, password reset."""
import hashlib
import secrets
from datetime import timedelta

from flask import Blueprint, current_app
from flask_login import current_user, login_user, logout_user
from flask_wtf.csrf import generate_csrf

from sqlalchemy.exc import IntegrityError

from ..extensions import db, limiter
from ..models import (Organization, OrganizationVerification, PasswordResetToken, Role, StudentProfile,
                      User)
from ..models.base import Status, utcnow
from ..schemas.auth import (ChangePasswordIn, LoginIn, OrganizationRegisterIn, PasswordResetConfirmIn,
                            PasswordResetRequestIn, StudentRegisterIn)
from ..services import profiles
from ..services.mailer import send_email
from ..utils.api import audit, fail, login_required_api, ok, parse

bp = Blueprint("auth_api", __name__, url_prefix="/api/v1/auth")

MAX_FAILED = 5
LOCK_MINUTES = 15
_INVALID = "Invalid email or password."


def _limit(key):
    return limiter.limit(lambda: current_app.config[key])


@bp.get("/csrf")
def csrf_token():
    """Token for clients (JS/Streamlit) that send X-CSRFToken on unsafe requests."""
    return ok({"csrf_token": generate_csrf()})


@bp.post("/register")
@_limit("RATELIMIT_REGISTER")
def register_student():
    data, err = parse(StudentRegisterIn)
    if err:
        return err
    email = data.email.lower()
    if User.query.filter(db.func.lower(User.email) == email).first():
        return fail("An account with this email already exists.", 409, "email_taken")
    chain_err = profiles.validate_academic_chain(data.university_id, data.campus_id, data.department_id, data.programme_id)
    if chain_err:
        return fail(chain_err, 422, "invalid_academic_chain")

    role = Role.query.filter_by(name="student").one()
    user = User(email=email, full_name=data.full_name.strip(), phone=data.phone, role_id=role.id,
                university_id=data.university_id, preferred_language=data.preferred_language)
    user.set_password(data.password)
    prof = StudentProfile(
        university_id=data.university_id, campus_id=data.campus_id, department_id=data.department_id,
        programme_id=data.programme_id, degree_level=data.degree_level, semester=data.semester,
        academic_year=data.academic_year, cgpa=data.cgpa, career_goals=data.career_goals,
        academic_preferences=profiles.csv(data.academic_preferences),
        preferred_categories=profiles.csv(data.preferred_categories),
        linkedin_url=data.linkedin_url, github_url=data.github_url, portfolio_url=data.portfolio_url)
    user.profile = prof
    profiles.set_skills(prof, data.skills)
    profiles.set_interests(prof, data.interests)
    db.session.add(user)
    try:
        db.session.flush()
        audit("student.register", "user", user.id, actor_id=user.id)
        db.session.commit()
    except IntegrityError:  # two simultaneous sign-ups with one email: the unique index is the arbiter
        db.session.rollback()
        return fail("An account with this email already exists.", 409, "email_taken")
    login_user(user)
    return ok(user.to_dict(), 201)


@bp.post("/register-organization")
@_limit("RATELIMIT_REGISTER")
def register_organization():
    data, err = parse(OrganizationRegisterIn)
    if err:
        return err
    email = data.email.lower()
    if User.query.filter(db.func.lower(User.email) == email).first():
        return fail("An account with this email already exists.", 409, "email_taken")
    if Organization.query.filter(db.func.lower(Organization.name) == data.organization_name.lower()).first():
        return fail("An organization with this name already exists.", 409, "organization_taken")
    role = Role.query.filter_by(name="organization").one()
    user = User(email=email, full_name=data.contact_name.strip(), role_id=role.id)
    user.set_password(data.password)
    db.session.add(user)
    try:
        db.session.flush()
        org = Organization(owner_user_id=user.id, name=data.organization_name.strip(), org_type=data.org_type,
                           website=data.website, contact_email=email, description=data.description,
                           country=data.country, city=data.city)
        db.session.add(org)
        db.session.flush()
        db.session.add(OrganizationVerification(organization_id=org.id, evidence_url=data.evidence_url,
                                                evidence_note=data.evidence_note))
        audit("organization.register", "organization", org.id, actor_id=user.id)
        db.session.commit()
    except IntegrityError:  # lost a race on the unique email (or organization name)
        db.session.rollback()
        if User.query.filter(db.func.lower(User.email) == email).first():
            return fail("An account with this email already exists.", 409, "email_taken")
        return fail("An organization with this name already exists.", 409, "organization_taken")
    login_user(user)
    return ok({"user": user.to_dict(), "organization": org.to_dict()}, 201)


@bp.post("/login")
@_limit("RATELIMIT_LOGIN")
def login():
    data, err = parse(LoginIn)
    if err:
        return err
    user = User.query.filter(db.func.lower(User.email) == data.email.lower(), User.deleted_at.is_(None)).first()
    now = utcnow()
    if user and user.locked_until and user.locked_until > now:
        return fail("Account temporarily locked due to repeated failed logins. Try again later.", 423, "locked")
    if not user or not user.check_password(data.password):
        if user:
            user.failed_logins += 1
            if user.failed_logins >= MAX_FAILED:
                user.locked_until = now + timedelta(minutes=LOCK_MINUTES)
                user.failed_logins = 0
            db.session.commit()
        return fail(_INVALID, 401, "invalid_credentials")
    if user.status != Status.ACTIVE:
        return fail("This account is suspended.", 403, "suspended")
    user.failed_logins, user.locked_until, user.last_login_at = 0, None, now
    audit("auth.login", "user", user.id, actor_id=user.id)
    db.session.commit()
    login_user(user)
    return ok(user.to_dict())


@bp.post("/logout")
@login_required_api
def logout():
    audit("auth.logout", "user", current_user.id)
    db.session.commit()
    logout_user()
    return ok({"logged_out": True})


@bp.get("/me")
@login_required_api
def me():
    data = current_user.to_dict()
    data["permissions"] = ["*"] if current_user.role_name == "super_admin" else [p.code for p in current_user.role.permissions]
    return ok(data)


@bp.get("/session")
def session_probe():
    """Like ``/me`` but never an error: lets pages ask "am I signed in?" without a 401 in the browser console."""
    if not current_user.is_authenticated:
        return ok({"authenticated": False, "user": None})
    data = current_user.to_dict()
    data["permissions"] = ["*"] if current_user.role_name == "super_admin" else [p.code for p in current_user.role.permissions]
    return ok({"authenticated": True, "user": data})


@bp.post("/password-reset/request")
@_limit("RATELIMIT_PASSWORD_RESET")
def reset_request():
    data, err = parse(PasswordResetRequestIn)
    if err:
        return err
    user = User.query.filter(db.func.lower(User.email) == data.email.lower(), User.deleted_at.is_(None)).first()
    if user and user.status == Status.ACTIVE:
        raw = secrets.token_urlsafe(32)
        db.session.add(PasswordResetToken(
            user_id=user.id, token_hash=hashlib.sha256(raw.encode()).hexdigest(),
            expires_at=utcnow() + timedelta(seconds=current_app.config["PASSWORD_RESET_MAX_AGE_SECONDS"])))
        db.session.commit()
        link = f"{current_app.config['APP_BASE_URL']}/reset-password?token={raw}"
        send_email(user.email, "EduPath password reset",
                   f"Use this link to reset your password (valid 1 hour):\n{link}\nIf you did not ask for this, ignore this email.")
    # identical response whether or not the account exists (no user enumeration)
    return ok({"message": "If that email is registered, a reset link has been sent."})


@bp.post("/password-reset/confirm")
@_limit("RATELIMIT_PASSWORD_RESET")
def reset_confirm():
    data, err = parse(PasswordResetConfirmIn)
    if err:
        return err
    tok = PasswordResetToken.query.filter_by(token_hash=hashlib.sha256(data.token.encode()).hexdigest()).first()
    if not tok or tok.used_at or tok.expires_at < utcnow():
        return fail("Reset link is invalid or has expired.", 400, "invalid_token")
    user = db.session.get(User, tok.user_id)
    user.set_password(data.password)
    user.failed_logins, user.locked_until = 0, None
    tok.used_at = utcnow()
    audit("auth.password_reset", "user", user.id, actor_id=user.id)
    db.session.commit()
    return ok({"message": "Password updated."})


@bp.post("/change-password")
@login_required_api
def change_password():
    data, err = parse(ChangePasswordIn)
    if err:
        return err
    if not current_user.check_password(data.current_password):
        return fail("Current password is incorrect.", 400, "wrong_password")
    current_user.set_password(data.new_password)
    audit("auth.change_password", "user", current_user.id)
    db.session.commit()
    return ok({"message": "Password changed."})
