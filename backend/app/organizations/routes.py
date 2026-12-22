"""/api/v1/organizations — organization verification (gate for submitting opportunities)."""
from flask import Blueprint, request
from flask_login import current_user

from ..extensions import db
from ..models import Organization, OrganizationVerification
from ..models.base import VerificationStatus, utcnow
from ..schemas.opportunity import OrganizationDecisionIn
from ..services.notifications import notify
from ..services.opportunities import org_for
from ..utils.api import audit, fail, ok, parse, permission_required, roles_required
from pydantic import BaseModel, ConfigDict, Field
from typing import Optional

bp = Blueprint("organizations_api", __name__, url_prefix="/api/v1/organizations")


class VerificationIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    evidence_url: Optional[str] = Field(default=None, max_length=500)
    evidence_note: Optional[str] = Field(default=None, max_length=2000)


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
    return ok([o.to_dict() for o in q.order_by(Organization.name).all()])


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
        notify(org.owner_user_id, "organization_verified" if ok_ else "organization_rejected",
               "Organization verified" if ok_ else "Organization verification rejected",
               "You can now submit opportunities for review." if ok_ else f"Reviewer note: {data.note}",
               dedupe_key=f"org-{org.id}-{verdict}-{v.id}-{int(utcnow().timestamp())}")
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
