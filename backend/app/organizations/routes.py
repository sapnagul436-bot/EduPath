"""/api/v1/organizations — organization verification (gate for submitting opportunities)."""
import re
from flask import Blueprint, request
from flask_login import current_user
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models import Organization, OrganizationVerification
from ..models.base import VerificationStatus, utcnow
from ..schemas.opportunity import OrganizationDecisionIn
from ..services import notifications as notif
from ..services.opportunities import org_for
from ..utils.api import audit, fail, ok, parse, permission_required, roles_required
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from typing import Literal, Optional
from ..models import Opportunity
from ..schemas.opportunity import _url

bp = Blueprint("organizations_api", __name__, url_prefix="/api/v1/organizations")


class VerificationIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    evidence_url: Optional[str] = Field(default=None, max_length=500)
    evidence_note: Optional[str] = Field(default=None, max_length=2000)


ORG_TYPES = ("company", "ngo", "government", "university", "foundation", "other")
IDENTITY_FIELDS = ("name", "website")  # who the organization claims to be: changing them voids a verification


class OrgProfileIn(BaseModel):
    """Editable profile fields. Verification status, owner and deletion are never settable from here."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    org_type: Optional[Literal[ORG_TYPES]] = None
    website: Optional[str] = None
    contact_email: Optional[EmailStr] = None
    description: Optional[str] = Field(default=None, max_length=5000)
    country: Optional[str] = Field(default=None, max_length=80)
    city: Optional[str] = Field(default=None, max_length=80)

    @field_validator("website")
    @classmethod
    def _site(cls, v):
        v = _url(v)
        if v and len(v) > 255:
            raise ValueError("Website must be at most 255 characters.")
        return v

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        return None if v is None else " ".join(v.split())


class OrgAdminIn(OrgProfileIn):
    status: Optional[Literal["active", "suspended"]] = None


def _norm(v):
    return (v or "").strip().lower().rstrip("/")


def _apply_profile(org, data, *, reset_on_identity_change):
    """Apply the provided fields. Returns (changed field names, whether verification was reset) or raises ValueError."""
    given = data.model_dump(exclude_unset=True)
    if "name" in given and given["name"] is None:
        raise ValueError("name cannot be empty")
    if "contact_email" in given and given["contact_email"] is None:
        raise ValueError("contact_email cannot be empty")
    if "name" in given:
        clash = Organization.query.filter(func.lower(Organization.name) == given["name"].lower(), Organization.id != org.id,
                                          Organization.deleted_at.is_(None)).first()
        if clash:
            raise KeyError("An organization with this name already exists.")
    changed, identity = [], False
    for field, value in given.items():
        if field == "status":
            continue
        old = getattr(org, field)
        if field == "contact_email":
            value = str(value).lower()
        if _norm(old) != _norm(value) or (old or None) != (value or None):
            if field in IDENTITY_FIELDS and _norm(old) != _norm(value):
                identity = True
            setattr(org, field, value or None if field != "name" else value)
            changed.append(field)
    reset = bool(identity and reset_on_identity_change and org.verification_status == VerificationStatus.VERIFIED)
    if reset:
        org.verification_status = VerificationStatus.UNVERIFIED
        db.session.add(OrganizationVerification(
            organization_id=org.id, status=VerificationStatus.UNVERIFIED,
            evidence_note="Automatically reopened: the organization changed its name or website after being verified."))
    return changed, reset


def _verification_dict(v):
    return {"id": v.id, "status": v.status, "evidence_url": v.evidence_url, "evidence_note": v.evidence_note,
            "review_note": v.review_note, "submitted_at": v.submitted_at.isoformat(),
            "reviewed_at": v.reviewed_at.isoformat() if v.reviewed_at else None}


@bp.get("/me")
@roles_required("organization")
def mine():
    org = org_for(current_user)
    if not org:
        return fail("Organization not found.", 404, "not_found")
    vs = OrganizationVerification.query.filter_by(organization_id=org.id).order_by(OrganizationVerification.id.desc()).all()
    return ok({**org.to_dict(), "verifications": [_verification_dict(v) for v in vs]})


@bp.patch("/me")
@roles_required("organization")
def update_mine():
    """Edit the signed-in organization's own profile. Changing the name or website of a verified organization reopens
    its verification (existing published opportunities stay up; new submissions wait for re-verification)."""
    org = org_for(current_user)
    if not org:
        return fail("Organization not found.", 404, "not_found")
    data, err = parse(OrgProfileIn)
    if err:
        return err
    if not data.model_dump(exclude_unset=True):
        return fail("Provide at least one field to change.", 422, "validation_error")
    try:
        changed, reset = _apply_profile(org, data, reset_on_identity_change=True)
        if changed:
            audit("organization.profile_updated", "organization", org.id, {"fields": changed, "verification_reset": reset})
        db.session.commit()
    except KeyError as e:
        db.session.rollback()
        return fail(str(e.args[0]), 409, "duplicate_name")
    except ValueError as e:
        db.session.rollback()
        return fail(str(e), 422, "validation_error")
    except IntegrityError:
        db.session.rollback()
        return fail("An organization with this name already exists.", 409, "duplicate_name")
    return ok({**org.to_dict(), "changed": changed, "verification_reset": reset})


@bp.post("/me/verification")
@roles_required("organization")
def submit_verification():
    org = org_for(current_user)
    if not org:
        return fail("Organization not found.", 404, "not_found")
    data, err = parse(VerificationIn)
    if err:
        return err
    if not (data.evidence_url or data.evidence_note):
        return fail("Provide evidence_url or evidence_note.", 422, "validation_error")
    if org.verification_status == VerificationStatus.VERIFIED:
        return fail("Organization is already verified.", 409, "already_verified")
    org.verification_status = VerificationStatus.UNVERIFIED
    v = OrganizationVerification(organization_id=org.id, evidence_url=data.evidence_url, evidence_note=data.evidence_note)
    db.session.add(v)
    db.session.flush()
    audit("organization.verification_submitted", "organization", org.id)
    db.session.commit()
    return ok(_verification_dict(v), 201)


@bp.get("")
@permission_required("organization.manage")
def list_orgs():
    q = Organization.query.filter(Organization.deleted_at.is_(None))
    if request.args.get("verification_status"):
        q = q.filter_by(verification_status=request.args["verification_status"])
    if request.args.get("status"):
        q = q.filter_by(status=request.args["status"])
    term = (request.args.get("q") or "").strip()
    if term:
        like = "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        q = q.filter(Organization.name.like(like, escape="\\") | Organization.contact_email.like(like, escape="\\"))
    orgs = q.order_by(Organization.name).all()
    counts = dict(db.session.query(Opportunity.organization_id, func.count()).filter(
        Opportunity.organization_id.in_([o.id for o in orgs] or [0]), Opportunity.deleted_at.is_(None))
        .group_by(Opportunity.organization_id).all())
    return ok([{**o.to_dict(), "opportunity_count": counts.get(o.id, 0)} for o in orgs])


@bp.get("/<int:oid>")
@permission_required("organization.manage")
def detail(oid):
    org = Organization.query.filter_by(id=oid, deleted_at=None).first()
    if not org:
        return fail("Organization not found.", 404, "not_found")
    vs = OrganizationVerification.query.filter_by(organization_id=org.id).order_by(OrganizationVerification.id.desc()).all()
    by_status = dict(db.session.query(Opportunity.status, func.count()).filter(
        Opportunity.organization_id == org.id, Opportunity.deleted_at.is_(None)).group_by(Opportunity.status).all())
    return ok({**org.to_dict(), "verifications": [_verification_dict(v) for v in vs], "opportunities_by_status": by_status})


@bp.patch("/<int:oid>")
@permission_required("organization.manage")
def admin_update(oid):
    """Administrator edit: profile fields plus suspend/activate. Does not reopen verification (the admin is the verifier)."""
    org = Organization.query.filter_by(id=oid, deleted_at=None).first()
    if not org:
        return fail("Organization not found.", 404, "not_found")
    data, err = parse(OrgAdminIn)
    if err:
        return err
    given = data.model_dump(exclude_unset=True)
    if not given:
        return fail("Provide at least one field to change.", 422, "validation_error")
    try:
        changed, _ = _apply_profile(org, data, reset_on_identity_change=False)
        if "status" in given and given["status"] != org.status:
            audit("organization." + ("suspended" if given["status"] == "suspended" else "reactivated"), "organization", org.id)
            org.status = given["status"]
            changed.append("status")
        if changed:
            audit("organization.profile_updated", "organization", org.id, {"fields": changed, "by_admin": True})
        db.session.commit()
    except KeyError as e:
        db.session.rollback()
        return fail(str(e.args[0]), 409, "duplicate_name")
    except ValueError as e:
        db.session.rollback()
        return fail(str(e), 422, "validation_error")
    except IntegrityError:
        db.session.rollback()
        return fail("An organization with this name already exists.", 409, "duplicate_name")
    return ok({**org.to_dict(), "changed": changed})


def _decide(oid, verdict):
    org = Organization.query.filter_by(id=oid, deleted_at=None).first()
    if not org:
        return fail("Organization not found.", 404, "not_found")
    data, err = parse(OrganizationDecisionIn, request.get_json(silent=True) or {})
    if err:
        return err
    if verdict == VerificationStatus.REJECTED and len((data.note or "").strip()) < 3:
        return fail("A rejection note is required.", 422, "validation_error")
    v = OrganizationVerification.query.filter_by(organization_id=org.id).order_by(OrganizationVerification.id.desc()).first()
    if v is None:
        v = OrganizationVerification(organization_id=org.id)
        db.session.add(v)
    v.status, v.reviewed_by, v.review_note, v.reviewed_at = verdict, current_user.id, data.note, utcnow()
    org.verification_status = verdict
    audit(f"organization.{verdict}", "organization", org.id, {"note": data.note})
    if org.owner_user_id:
        db.session.flush()
        ok_ = verdict == VerificationStatus.VERIFIED
        notif.notify(org.owner_user_id, "organization_verified" if ok_ else "organization_rejected",
                     {"note": data.note or ""}, dedupe_key=f"org-{org.id}-{verdict}-{v.id}-{int(utcnow().timestamp())}")
    db.session.commit()
    return ok(org.to_dict())


@bp.post("/<int:oid>/verify")
@permission_required("organization.manage")
def verify(oid):
    return _decide(oid, VerificationStatus.VERIFIED)


@bp.post("/<int:oid>/reject")
@permission_required("organization.manage")
def reject(oid):
    return _decide(oid, VerificationStatus.REJECTED)
