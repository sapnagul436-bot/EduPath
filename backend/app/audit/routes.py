"""/api/v1/admin/audit-logs — read-only view of the audit trail.

* super administrators see every entry, including the actor's e-mail and IP address;
* university administrators see only what happened to opportunities their university manages (no IP addresses,
  nothing about students' own activity such as sign-ins or tracker changes);
* everyone else is refused. Entries are never edited or deleted through the API.
"""
from datetime import date, datetime, time, timezone
from typing import Optional

from flask import Blueprint, request
from flask_login import current_user
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from ..extensions import db
from ..models import AuditLog, Opportunity, User
from ..services.opportunities import scope_clause
from ..utils.api import fail, login_required_api, ok, parse, roles_required

bp = Blueprint("audit_api", __name__, url_prefix="/api/v1/admin/audit-logs")


class AuditQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    page: int = Field(default=1, ge=1)
    per_page: int = Field(default=25, ge=1, le=100)
    action: Optional[str] = Field(default=None, max_length=80, description="Exact action or a prefix ending in '.'")
    entity_type: Optional[str] = Field(default=None, max_length=60)
    entity_id: Optional[int] = Field(default=None, ge=1)
    actor_id: Optional[int] = Field(default=None, ge=1)
    date_from: Optional[date] = None
    date_to: Optional[date] = None


def _like(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


@bp.get("")
@login_required_api
@roles_required("super_admin", "university_admin")
def list_logs():
    p, err = parse(AuditQuery, request.args.to_dict())
    if err:
        return err
    if p.date_from and p.date_to and p.date_to < p.date_from:
        return fail("date_to cannot be before date_from.", 422, "validation_error")
    is_super = current_user.role_name == "super_admin"
    q = db.session.query(AuditLog, User.email).outerjoin(User, User.id == AuditLog.actor_id)
    if not is_super:
        scope = scope_clause(current_user)
        ids = select(Opportunity.id).where(scope) if scope is not None else select(Opportunity.id)
        q = q.filter(AuditLog.entity_type == "opportunity", AuditLog.entity_id.in_(ids))
    if p.action:
        q = q.filter(AuditLog.action.like(_like(p.action), escape="\\") if p.action.endswith(".")
                     else AuditLog.action == p.action)
    if p.entity_type:
        q = q.filter(AuditLog.entity_type == p.entity_type)
    if p.entity_id:
        q = q.filter(AuditLog.entity_id == p.entity_id)
    if p.actor_id:
        q = q.filter(AuditLog.actor_id == p.actor_id)
    if p.date_from:
        q = q.filter(AuditLog.created_at >= datetime.combine(p.date_from, time.min))
    if p.date_to:
        q = q.filter(AuditLog.created_at <= datetime.combine(p.date_to, time.max))
    total = q.order_by(None).count()
    rows = q.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).offset((p.page - 1) * p.per_page).limit(p.per_page).all()
    items = []
    for log, email in rows:
        d = log.to_dict()
        if is_super:
            d["actor_email"] = email
        else:
            d.pop("ip_address", None)
        items.append(d)
    actions = sorted({r[0] for r in db.session.query(AuditLog.action).distinct().limit(200)}) if is_super else []
    return ok(items, page=p.page, per_page=p.per_page, total=total, pages=max(1, -(-total // p.per_page)),
              actions=actions)
