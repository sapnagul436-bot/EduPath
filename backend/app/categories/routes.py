"""/api/v1/admin/categories — opportunity category management.

Categories are platform-wide, so the rules protect every university at once:
  * university administrators (``category.manage``) may create categories and edit their names/description;
  * only a super administrator may activate/deactivate (a platform-wide switch);
  * the slug is permanent once created, and categories are never deleted, so existing opportunities, recommendations,
    saved items and links keep working. An inactive category stays on the opportunities that already use it; it simply
    cannot be chosen for new opportunities or for a submission until it is active again.
"""
import re
from typing import Optional

from flask import Blueprint, request
from flask_login import current_user
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models import Opportunity, OpportunityCategory
from ..utils.api import audit, fail, ok, parse, permission_required

bp = Blueprint("categories_api", __name__, url_prefix="/api/v1/admin/categories")
SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60]


class CategoryIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=2, max_length=120)
    name_ur: Optional[str] = Field(default=None, max_length=120)
    description: Optional[str] = Field(default=None, max_length=255)
    slug: Optional[str] = Field(default=None, max_length=60)

    @field_validator("name", "name_ur", "description")
    @classmethod
    def _tidy(cls, v):
        return None if v is None else (" ".join(v.split()) or None)

    @field_validator("slug")
    @classmethod
    def _slug(cls, v):
        if v is not None and not SLUG.match(v):
            raise ValueError("Use lowercase letters, digits and single hyphens (e.g. research-grant).")
        return v


class CategoryPatch(BaseModel):
    """Everything optional; ``slug`` is not accepted (permanent) and ``is_active`` needs a super administrator."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    name_ur: Optional[str] = Field(default=None, max_length=120)
    description: Optional[str] = Field(default=None, max_length=255)
    is_active: Optional[bool] = None

    @field_validator("name", "name_ur", "description")
    @classmethod
    def _tidy(cls, v):
        return None if v is None else (" ".join(v.split()) or None)


def _row(c, counts=None):
    d = c.to_dict()
    if counts is not None:
        total, published = counts.get(c.id, (0, 0))
        d["opportunity_count"], d["published_count"] = total, published
    return d


def _counts():
    rows = db.session.query(Opportunity.category_id, func.count(),
                            func.sum(db.case((Opportunity.status == "published", 1), else_=0))) \
        .filter(Opportunity.deleted_at.is_(None)).group_by(Opportunity.category_id).all()
    return {cid: (int(n), int(p or 0)) for cid, n, p in rows}


def _name_taken(name, exclude_id=None):
    q = OpportunityCategory.query.filter(func.lower(OpportunityCategory.name) == name.lower())
    if exclude_id:
        q = q.filter(OpportunityCategory.id != exclude_id)
    return q.first() is not None


@bp.get("")
@permission_required("category.manage")
def list_all():
    """All categories including inactive ones, with how many opportunities use each."""
    counts = _counts()
    rows = OpportunityCategory.query.order_by(OpportunityCategory.name).all()
    return ok([_row(c, counts) for c in rows])


@bp.post("")
@permission_required("category.manage")
def create():
    data, err = parse(CategoryIn)
    if err:
        return err
    slug = data.slug or slugify(data.name)
    if not slug or not SLUG.match(slug):
        return fail("Could not derive a slug from that name; provide one.", 422, "validation_error")
    if _name_taken(data.name):
        return fail("A category with this name already exists.", 409, "duplicate_name")
    if OpportunityCategory.query.filter_by(slug=slug).first():
        return fail("A category with this slug already exists.", 409, "duplicate_slug")
    c = OpportunityCategory(slug=slug, name=data.name, name_ur=data.name_ur, description=data.description, is_active=True)
    db.session.add(c)
    try:
        db.session.flush()
        audit("category.created", "opportunity_category", c.id, {"slug": slug, "name": c.name})
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return fail("A category with this name or slug already exists.", 409, "duplicate_name")
    return ok(_row(c, {}), 201)


@bp.patch("/<int:cid>")
@permission_required("category.manage")
def update(cid):
    c = db.session.get(OpportunityCategory, cid)
    if not c:
        return fail("Category not found.", 404, "not_found")
    data, err = parse(CategoryPatch)
    if err:
        return err
    given = data.model_dump(exclude_unset=True)
    if not given:
        return fail("Provide at least one field to change.", 422, "validation_error")
    if "is_active" in given and current_user.role_name != "super_admin":
        return fail("Only a super administrator can activate or deactivate a category.", 403, "forbidden")
    if given.get("is_active") is None and "is_active" in given:
        return fail("is_active must be true or false.", 422, "validation_error")
    if "name" in given:
        if given["name"] is None:
            return fail("name cannot be empty.", 422, "validation_error")
        if _name_taken(given["name"], c.id):
            return fail("A category with this name already exists.", 409, "duplicate_name")
    changed = []
    for field, value in given.items():
        if getattr(c, field) != value:
            setattr(c, field, value)
            changed.append(field)
    if "is_active" in changed:
        audit("category.activated" if c.is_active else "category.deactivated", "opportunity_category", c.id, {"slug": c.slug})
    if changed:
        audit("category.updated", "opportunity_category", c.id, {"fields": changed, "slug": c.slug})
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return fail("A category with this name already exists.", 409, "duplicate_name")
    return ok({**_row(c, _counts()), "changed": changed})
