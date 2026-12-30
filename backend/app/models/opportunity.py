"""Opportunities, categories, organizations and the review workflow."""
from ..extensions import db
from .base import (DateTime6, OpportunityStatus, PublicationStatus, SoftDeleteMixin, Status,
                   TimestampMixin, VerificationStatus, utcnow)


def _csv_list(value):
    return [v.strip() for v in (value or "").split(",") if v.strip()]


def _dedupe_ci(items):
    seen, out = set(), []
    for i in items:
        if i.lower() not in seen:
            seen.add(i.lower())
            out.append(i)
    return out


class OpportunityCategory(db.Model):
    __tablename__ = "opportunity_categories"
    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(60), nullable=False, unique=True)
    name = db.Column(db.String(120), nullable=False)
    name_ur = db.Column(db.String(120))
    description = db.Column(db.String(255))
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    def to_dict(self):
        return {"id": self.id, "slug": self.slug, "name": self.name, "name_ur": self.name_ur,
                "description": self.description, "is_active": self.is_active}


class Organization(db.Model, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "organizations"
    id = db.Column(db.Integer, primary_key=True)
    owner_user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, unique=True)
    name = db.Column(db.String(200), nullable=False, unique=True)
    org_type = db.Column(db.String(60))  # company, ngo, government, university...
    website = db.Column(db.String(255))
    contact_email = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text)
    country = db.Column(db.String(80))
    city = db.Column(db.String(80))
    verification_status = db.Column(db.String(20), nullable=False, default=VerificationStatus.UNVERIFIED, index=True)
    status = db.Column(db.String(20), nullable=False, default=Status.ACTIVE)

    def to_dict(self):
        return {"id": self.id, "name": self.name, "org_type": self.org_type, "website": self.website,
                "contact_email": self.contact_email, "description": self.description,
                "country": self.country, "city": self.city,
                "verification_status": self.verification_status, "status": self.status}


class OrganizationVerification(db.Model):
    __tablename__ = "organization_verifications"
    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(db.Integer, db.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    evidence_url = db.Column(db.String(500))
    evidence_note = db.Column(db.Text)
    status = db.Column(db.String(20), nullable=False, default=VerificationStatus.UNVERIFIED)
    reviewed_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    review_note = db.Column(db.Text)
    submitted_at = db.Column(DateTime6, nullable=False, default=utcnow)
    reviewed_at = db.Column(DateTime6)


opportunity_skills = db.Table(
    "opportunity_skills",
    db.Column("opportunity_id", db.Integer, db.ForeignKey("opportunities.id", ondelete="CASCADE"), primary_key=True),
    db.Column("skill_id", db.Integer, db.ForeignKey("skills.id", ondelete="CASCADE"), primary_key=True),
    db.Column("is_required", db.Boolean, nullable=False, default=True),
)


class Opportunity(db.Model, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "opportunities"
    __table_args__ = (
        db.Index("ix_opp_status_deadline", "status", "deadline"),
        db.CheckConstraint("min_cgpa IS NULL OR (min_cgpa >= 0 AND min_cgpa <= 4)", name="ck_opp_min_cgpa"),
        db.CheckConstraint("max_cgpa IS NULL OR (max_cgpa >= 0 AND max_cgpa <= 4)", name="ck_opp_max_cgpa"),
        # Defence in depth: the database itself refuses a published-but-unverified row.
        db.CheckConstraint("publication_status <> 'published' OR verification_status = 'verified'",
                           name="ck_opp_published_requires_verified"),
    )

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(250), nullable=False, index=True)
    summary = db.Column(db.String(500))
    description = db.Column(db.Text)
    category_id = db.Column(db.Integer, db.ForeignKey("opportunity_categories.id"), nullable=False, index=True)
    subcategory = db.Column(db.String(100))
    provider_name = db.Column(db.String(200), index=True)
    organization_id = db.Column(db.Integer, db.ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True, index=True)
    owner_university_id = db.Column(db.Integer, db.ForeignKey("universities.id", ondelete="SET NULL"), nullable=True, index=True)
    opportunity_type = db.Column(db.String(60))
    source_url = db.Column(db.String(500))
    application_url = db.Column(db.String(500))
    country = db.Column(db.String(80))
    city = db.Column(db.String(80))
    location_type = db.Column(db.String(10), nullable=False, default="onsite")  # online|onsite|hybrid
    start_date = db.Column(db.Date)
    end_date = db.Column(db.Date)
    deadline = db.Column(db.Date, index=True)
    min_cgpa = db.Column(db.Float)
    max_cgpa = db.Column(db.Float)
    eligibility_criteria = db.Column(db.Text)
    required_documents = db.Column(db.Text)
    benefits = db.Column(db.Text)
    financial_support = db.Column(db.String(255))
    language_requirements = db.Column(db.String(255))
    keywords = db.Column(db.Text)  # comma separated
    related_interests = db.Column(db.Text)  # comma separated; interest tags used for student-interest matching

    status = db.Column(db.String(20), nullable=False, default=OpportunityStatus.DRAFT, index=True)
    verification_status = db.Column(db.String(20), nullable=False, default=VerificationStatus.UNVERIFIED, index=True)
    publication_status = db.Column(db.String(20), nullable=False, default=PublicationStatus.UNPUBLISHED, index=True)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    verified_at = db.Column(DateTime6)
    published_at = db.Column(DateTime6)

    category = db.relationship("OpportunityCategory")
    organization = db.relationship("Organization")
    creator = db.relationship("User", foreign_keys=[created_by])
    skills = db.relationship("Skill", secondary=opportunity_skills, lazy="selectin")

    eligible_universities = db.relationship("OpportunityEligibleUniversity", cascade="all, delete-orphan", lazy="selectin")
    eligible_departments = db.relationship("OpportunityEligibleDepartment", cascade="all, delete-orphan", lazy="selectin")
    eligible_programmes = db.relationship("OpportunityEligibleProgramme", cascade="all, delete-orphan", lazy="selectin")
    eligible_degree_levels = db.relationship("OpportunityEligibleDegreeLevel", cascade="all, delete-orphan", lazy="selectin")
    eligible_semesters = db.relationship("OpportunityEligibleSemester", cascade="all, delete-orphan", lazy="selectin")
    reviews = db.relationship("OpportunityReviewHistory", cascade="all, delete-orphan",
                              order_by=lambda: (OpportunityReviewHistory.created_at, OpportunityReviewHistory.id), lazy="dynamic")  # id breaks same-second ties

    # ---- skill helpers (required flag lives in association table) ----
    def skills_by_flag(self, flags=None):
        """(required, preferred) skill names. ``flags`` ({skill_id: is_required}) may be pre-fetched in bulk
        for many opportunities (see ``services.recommendations``) to avoid one query per opportunity."""
        if flags is None:
            rows = db.session.execute(
                db.select(opportunity_skills.c.skill_id, opportunity_skills.c.is_required)
                .where(opportunity_skills.c.opportunity_id == self.id)).all()
            flags = {r.skill_id: r.is_required for r in rows}
        req = [s.name for s in self.skills if flags.get(s.id, True)]
        pref = [s.name for s in self.skills if not flags.get(s.id, True)]
        return req, pref

    def to_engine_input(self, skill_flags=None) -> dict:
        """Dict in the shape expected by ``ai_engine`` (opportunity contract)."""
        req, pref = self.skills_by_flag(skill_flags)
        return {
            "opportunity_id": self.id,
            "title": self.title,
            "description": self.description or "",
            "summary": self.summary or "",
            "category": self.category.slug if self.category else None,
            "provider": self.provider_name,
            "required_skills": req,
            "preferred_skills": pref,
            "eligible_university_ids": [e.university_id for e in self.eligible_universities],
            "eligible_department_ids": [e.department_id for e in self.eligible_departments],
            "eligible_programme_ids": [e.programme_id for e in self.eligible_programmes],
            "eligible_degree_levels": [e.degree_level for e in self.eligible_degree_levels],
            "eligible_semesters": [e.semester for e in self.eligible_semesters],
            "min_cgpa": self.min_cgpa,
            "max_cgpa": self.max_cgpa,
            "eligibility_criteria": self.eligibility_criteria or "",
            "location": ", ".join(p for p in (self.city, self.country) if p) or None,
            "location_type": self.location_type,
            "deadline": self.deadline.isoformat() if self.deadline else None,
            "start_date": self.start_date.isoformat() if self.start_date else None,
            "publication_status": self.publication_status,
            "verification_status": self.verification_status,
            "status": self.status,
            # related interests feed the engine's interest matching through its keyword channel
            "keywords": _dedupe_ci(_csv_list(self.keywords) + _csv_list(self.related_interests)),
            "published_at": self.published_at.isoformat() if self.published_at else None,
        }

    def to_dict(self, detail=False):
        req, pref = self.skills_by_flag()
        data = {
            "id": self.id, "title": self.title, "summary": self.summary,
            "category": self.category.to_dict() if self.category else None,
            "provider_name": self.provider_name, "location_type": self.location_type,
            "country": self.country, "city": self.city,
            "deadline": self.deadline.isoformat() if self.deadline else None,
            "status": self.status, "verification_status": self.verification_status,
            "publication_status": self.publication_status,
            "required_skills": req, "preferred_skills": pref,
            "verified": self.verification_status == VerificationStatus.VERIFIED,
        }
        if detail:
            data.update({
                "description": self.description, "subcategory": self.subcategory,
                "opportunity_type": self.opportunity_type,
                "source_url": self.source_url, "application_url": self.application_url,
                "start_date": self.start_date.isoformat() if self.start_date else None,
                "end_date": self.end_date.isoformat() if self.end_date else None,
                "min_cgpa": self.min_cgpa, "max_cgpa": self.max_cgpa,
                "eligibility_criteria": self.eligibility_criteria,
                "required_documents": self.required_documents, "benefits": self.benefits,
                "financial_support": self.financial_support,
                "language_requirements": self.language_requirements,
                "keywords": _csv_list(self.keywords), "related_interests": _csv_list(self.related_interests),
                "eligible_university_ids": [e.university_id for e in self.eligible_universities],
                "eligible_department_ids": [e.department_id for e in self.eligible_departments],
                "eligible_programme_ids": [e.programme_id for e in self.eligible_programmes],
                "eligible_degree_levels": [e.degree_level for e in self.eligible_degree_levels],
                "eligible_semesters": [e.semester for e in self.eligible_semesters],
                "created_by": self.created_by, "reviewed_by": self.reviewed_by,
                "created_at": self.created_at.isoformat() if self.created_at else None,
                "updated_at": self.updated_at.isoformat() if self.updated_at else None,
                "verified_at": self.verified_at.isoformat() if self.verified_at else None,
            })
        return data


class OpportunityEligibleUniversity(db.Model):
    __tablename__ = "opportunity_eligible_universities"
    opportunity_id = db.Column(db.Integer, db.ForeignKey("opportunities.id", ondelete="CASCADE"), primary_key=True)
    university_id = db.Column(db.Integer, db.ForeignKey("universities.id", ondelete="CASCADE"), primary_key=True)


class OpportunityEligibleDepartment(db.Model):
    __tablename__ = "opportunity_eligible_departments"
    opportunity_id = db.Column(db.Integer, db.ForeignKey("opportunities.id", ondelete="CASCADE"), primary_key=True)
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id", ondelete="CASCADE"), primary_key=True)


class OpportunityEligibleProgramme(db.Model):
    __tablename__ = "opportunity_eligible_programmes"
    opportunity_id = db.Column(db.Integer, db.ForeignKey("opportunities.id", ondelete="CASCADE"), primary_key=True)
    programme_id = db.Column(db.Integer, db.ForeignKey("degree_programmes.id", ondelete="CASCADE"), primary_key=True)


class OpportunityEligibleDegreeLevel(db.Model):
    __tablename__ = "opportunity_eligible_degree_levels"
    opportunity_id = db.Column(db.Integer, db.ForeignKey("opportunities.id", ondelete="CASCADE"), primary_key=True)
    degree_level = db.Column(db.String(20), primary_key=True)


class OpportunityEligibleSemester(db.Model):
    __tablename__ = "opportunity_eligible_semesters"
    opportunity_id = db.Column(db.Integer, db.ForeignKey("opportunities.id", ondelete="CASCADE"), primary_key=True)
    semester = db.Column(db.Integer, primary_key=True)


class OpportunityReviewHistory(db.Model):
    __tablename__ = "opportunity_review_history"
    id = db.Column(db.Integer, primary_key=True)
    opportunity_id = db.Column(db.Integer, db.ForeignKey("opportunities.id", ondelete="CASCADE"), nullable=False, index=True)
    reviewer_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    action = db.Column(db.String(30), nullable=False)
    from_status = db.Column(db.String(20))
    to_status = db.Column(db.String(20))
    note = db.Column(db.Text)
    created_at = db.Column(DateTime6, nullable=False, default=utcnow)

    def to_dict(self):
        return {"id": self.id, "opportunity_id": self.opportunity_id, "reviewer_id": self.reviewer_id,
                "action": self.action, "from_status": self.from_status, "to_status": self.to_status,
                "note": self.note, "created_at": self.created_at.isoformat()}
