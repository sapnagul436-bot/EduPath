"""Shared model mixins and constants."""
from datetime import datetime, timezone

from sqlalchemy.dialects import mysql

from ..extensions import db


def utcnow() -> datetime:
    """Naive UTC timestamp (MySQL DATETIME has no tz)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# Every timestamp keeps microseconds on MySQL (DATETIME(6)). Plain DATETIME has whole-second precision there, so rows
# written within one second would tie and "most recently updated" / history ordering would be a guess.
DateTime6 = db.DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql")


class TimestampMixin:
    created_at = db.Column(DateTime6, nullable=False, default=utcnow)
    updated_at = db.Column(DateTime6, nullable=False, default=utcnow, onupdate=utcnow)


class SoftDeleteMixin:
    deleted_at = db.Column(DateTime6, nullable=True, index=True)

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None

    def soft_delete(self) -> None:
        self.deleted_at = utcnow()


# ---- String-valued vocabularies (kept as strings for portable migrations) ----
class Status:
    ACTIVE = "active"
    INACTIVE = "inactive"


class RoleName:
    SUPER_ADMIN = "super_admin"
    UNIVERSITY_ADMIN = "university_admin"
    REVIEWER = "reviewer"
    STUDENT = "student"
    ORGANIZATION = "organization"
    ALL = (SUPER_ADMIN, UNIVERSITY_ADMIN, REVIEWER, STUDENT, ORGANIZATION)


class DegreeLevel:
    DIPLOMA = "diploma"
    ASSOCIATE = "associate"
    BACHELORS = "bachelors"
    MASTERS = "masters"
    MPHIL = "mphil"
    PHD = "phd"
    OTHER = "other"
    ALL = (DIPLOMA, ASSOCIATE, BACHELORS, MASTERS, MPHIL, PHD, OTHER)


class AcademicStructure:
    SEMESTER = "semester"
    YEAR = "year"
    ALL = (SEMESTER, YEAR)


class OpportunityStatus:
    DRAFT = "draft"
    PENDING_REVIEW = "pending_review"
    UNDER_REVIEW = "under_review"
    VERIFIED = "verified"
    APPROVED = "approved"
    PUBLISHED = "published"
    EXPIRED = "expired"
    ARCHIVED = "archived"
    REJECTED = "rejected"
    ALL = (DRAFT, PENDING_REVIEW, UNDER_REVIEW, VERIFIED, APPROVED, PUBLISHED, EXPIRED, ARCHIVED, REJECTED)


class VerificationStatus:
    UNVERIFIED = "unverified"
    VERIFIED = "verified"
    REJECTED = "rejected"


class PublicationStatus:
    UNPUBLISHED = "unpublished"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class ApplicationStatus:
    INTERESTED = "interested"
    PLANNING = "planning_to_apply"
    APPLIED = "applied"
    UNDER_REVIEW = "under_review"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    ALL = (INTERESTED, PLANNING, APPLIED, UNDER_REVIEW, ACCEPTED, REJECTED)
