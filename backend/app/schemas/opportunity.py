"""Pydantic request schemas for the opportunity API."""
from datetime import date
from typing import Optional
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..models.base import DegreeLevel

LOCATION_TYPES = ("online", "onsite", "hybrid")


def _url(v):
    if v is None or v == "":
        return None
    v = v.strip()
    p = urlparse(v)
    if p.scheme not in ("http", "https") or not p.netloc or len(v) > 500:
        raise ValueError("Must be a valid http(s) URL (max 500 characters).")
    return v


def _names(v, limit=50):
    out, seen = [], set()
    for n in v or []:
        n = " ".join(str(n).split())
        if not n:
            continue
        if len(n) > 100:
            raise ValueError("Each item must be at most 100 characters.")
        if n.lower() not in seen:
            seen.add(n.lower())
            out.append(n)
    if len(out) > limit:
        raise ValueError(f"At most {limit} items allowed.")
    return out


class OpportunityBase(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    summary: Optional[str] = Field(default=None, max_length=500)
    description: Optional[str] = Field(default=None, max_length=20000)
    subcategory: Optional[str] = Field(default=None, max_length=100)
    provider_name: Optional[str] = Field(default=None, max_length=200)
    opportunity_type: Optional[str] = Field(default=None, max_length=60)
    source_url: Optional[str] = None
    application_url: Optional[str] = None
    country: Optional[str] = Field(default=None, max_length=80)
    city: Optional[str] = Field(default=None, max_length=80)
    location_type: Optional[str] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    deadline: Optional[date] = None
    min_cgpa: Optional[float] = Field(default=None, ge=0, le=4)
    max_cgpa: Optional[float] = Field(default=None, ge=0, le=4)
    eligibility_criteria: Optional[str] = Field(default=None, max_length=5000)
    required_documents: Optional[str] = Field(default=None, max_length=3000)
    benefits: Optional[str] = Field(default=None, max_length=3000)
    financial_support: Optional[str] = Field(default=None, max_length=255)
    language_requirements: Optional[str] = Field(default=None, max_length=255)
    keywords: Optional[list[str]] = None
    related_interests: Optional[list[str]] = None
    required_skills: Optional[list[str]] = None
    preferred_skills: Optional[list[str]] = None
    # Empty list = open to all. Omitted on PATCH = unchanged.
    eligible_university_ids: Optional[list[int]] = None
    eligible_department_ids: Optional[list[int]] = None
    eligible_programme_ids: Optional[list[int]] = None
    eligible_degree_levels: Optional[list[str]] = None
    eligible_semesters: Optional[list[int]] = None

    _urls = field_validator("source_url", "application_url")(_url)

    @field_validator("keywords", "related_interests", "required_skills", "preferred_skills")
    @classmethod
    def _clean_names(cls, v):
        return None if v is None else _names(v)

    @field_validator("location_type")
    @classmethod
    def _loc(cls, v):
        if v is not None and v not in LOCATION_TYPES:
            raise ValueError(f"location_type must be one of {list(LOCATION_TYPES)}")
        return v

    @field_validator("eligible_degree_levels")
    @classmethod
    def _levels(cls, v):
        if v is None:
            return v
        out = []
        for x in v:
            x = str(x).strip().lower()
            if x not in DegreeLevel.ALL:
                raise ValueError(f"degree level must be one of {list(DegreeLevel.ALL)}")
            if x not in out:
                out.append(x)
        return out

    @field_validator("eligible_semesters")
    @classmethod
    def _sems(cls, v):
        if v is None:
            return v
        if any(s < 1 or s > 16 for s in v):
            raise ValueError("semesters must be between 1 and 16")
        return sorted(set(v))

    @field_validator("eligible_university_ids", "eligible_department_ids", "eligible_programme_ids")
    @classmethod
    def _ids(cls, v):
        if v is None:
            return v
        if any(i < 1 for i in v) or len(v) > 500:
            raise ValueError("ids must be positive (max 500)")
        return sorted(set(v))

    @model_validator(mode="after")
    def _ranges(self):
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date cannot be before start_date.")
        if self.min_cgpa is not None and self.max_cgpa is not None and self.min_cgpa > self.max_cgpa:
            raise ValueError("min_cgpa cannot exceed max_cgpa.")
        return self


class OpportunityCreateIn(OpportunityBase):
    title: str = Field(min_length=3, max_length=250)
    category: str = Field(min_length=2, max_length=60, description="Category slug")
    # Only super administrators may create on behalf of another university.
    owner_university_id: Optional[int] = Field(default=None, ge=1)


class OpportunityPatchIn(OpportunityBase):
    title: Optional[str] = Field(default=None, min_length=3, max_length=250)
    category: Optional[str] = Field(default=None, min_length=2, max_length=60)


class SearchParams(BaseModel):
    """Validated query-string filters for list/search endpoints (unknown params are ignored)."""
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    q: Optional[str] = Field(default=None, max_length=200)
    category: Optional[str] = Field(default=None, max_length=60)
    provider: Optional[str] = Field(default=None, max_length=200)
    university_id: Optional[int] = Field(default=None, ge=1)
    department_id: Optional[int] = Field(default=None, ge=1)
    programme_id: Optional[int] = Field(default=None, ge=1)
    degree_level: Optional[str] = None
    semester: Optional[int] = Field(default=None, ge=1, le=16)
    cgpa: Optional[float] = Field(default=None, ge=0, le=4)
    open_to_all: bool = False
    location: Optional[str] = Field(default=None, max_length=120)
    location_type: Optional[str] = None
    deadline_from: Optional[date] = None
    deadline_to: Optional[date] = None
    closing_within: Optional[int] = Field(default=None, ge=1, le=365, description="Only opportunities whose deadline is within this many days")
    skills: Optional[str] = Field(default=None, max_length=500, description="Comma-separated; matches any")
    sort: str = "latest"
    page: int = Field(default=1, ge=1, le=100000)
    per_page: int = Field(default=12, ge=1, le=100)
    # management list only
    status: Optional[str] = None
    verification_status: Optional[str] = None
    mine: bool = False

    @field_validator("degree_level")
    @classmethod
    def _lvl(cls, v):
        if v is None:
            return v
        v = v.lower()
        if v not in DegreeLevel.ALL:
            raise ValueError(f"degree_level must be one of {list(DegreeLevel.ALL)}")
        return v

    @field_validator("location_type")
    @classmethod
    def _lt(cls, v):
        if v is not None and v not in LOCATION_TYPES:
            raise ValueError(f"location_type must be one of {list(LOCATION_TYPES)}")
        return v

    @field_validator("sort")
    @classmethod
    def _sort(cls, v):
        if v not in ("latest", "deadline", "relevance"):
            raise ValueError("sort must be one of ['latest', 'deadline', 'relevance']")
        return v

    @field_validator("status")
    @classmethod
    def _status(cls, v):
        from ..models.base import OpportunityStatus
        if v is not None and v not in OpportunityStatus.ALL:
            raise ValueError(f"status must be one of {list(OpportunityStatus.ALL)}")
        return v

    @field_validator("verification_status")
    @classmethod
    def _vs(cls, v):
        if v is not None and v not in ("unverified", "verified", "rejected"):
            raise ValueError("verification_status must be unverified, verified or rejected")
        return v

    @model_validator(mode="after")
    def _dates(self):
        if self.deadline_from and self.deadline_to and self.deadline_to < self.deadline_from:
            raise ValueError("deadline_to cannot be before deadline_from.")
        return self


class TransitionIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    note: Optional[str] = Field(default=None, max_length=2000)


class OrganizationDecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    note: Optional[str] = Field(default=None, max_length=2000)
