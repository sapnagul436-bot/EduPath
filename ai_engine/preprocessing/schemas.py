"""Pydantic input models (unknown keys are ignored)."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _opt_str(v: Any) -> Optional[str]:
    if v is None:
        return None
    if isinstance(v, bool):
        raise ValueError("must be a string or number")
    if isinstance(v, (str, int)):
        s = str(v).strip()
        return s or None
    raise ValueError("must be a string or number")


def _as_list(v: Any) -> List[Any]:
    if v is None:
        return []
    if isinstance(v, (str, int)):
        return [v]
    if isinstance(v, (list, tuple, set, frozenset)):
        return list(v)
    raise ValueError("must be a list")


def _str_list(v: Any) -> List[str]:
    out = []
    for item in _as_list(v):
        if item is None:
            continue
        if isinstance(item, (dict, list, tuple, set)):
            raise ValueError("list items must be strings")
        s = str(item).strip()
        if s:
            out.append(s)
    return out


def _opt_number(v: Any) -> Any:
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    return v


def _parse_date(v: Any) -> Optional[date]:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, str):
        s = v.strip()
        if not s:
            return None
        try:
            return date.fromisoformat(s[:10])
        except ValueError:
            raise ValueError("must be a date or ISO date string (YYYY-MM-DD)")
    raise ValueError("must be a date or ISO date string (YYYY-MM-DD)")


class StudentInput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    student_id: str
    university_id: Optional[str] = None
    campus_id: Optional[str] = None
    department_id: Optional[str] = None
    programme_id: Optional[str] = None
    department_name: Optional[str] = None
    programme_name: Optional[str] = None
    degree_level: Optional[str] = None
    semester: Optional[int] = Field(default=None, ge=1, le=20)
    academic_year: Optional[int] = Field(default=None, ge=1)
    skills: List[str] = Field(default_factory=list)
    interests: List[str] = Field(default_factory=list)
    academic_preferences: List[str] = Field(default_factory=list)
    cgpa: Optional[float] = Field(default=None, ge=0, le=4)
    career_goals: List[str] = Field(default_factory=list)
    preferred_categories: List[str] = Field(default_factory=list)
    preferred_location: Optional[str] = None
    preferred_language: str = "en"

    @field_validator("student_id", mode="before")
    @classmethod
    def _sid(cls, v):
        s = _opt_str(v)
        if not s:
            raise ValueError("student_id is required")
        return s

    @field_validator("university_id", "campus_id", "department_id", "programme_id", "department_name",
                     "programme_name", "degree_level", "preferred_location", mode="before")
    @classmethod
    def _ostr(cls, v):
        return _opt_str(v)

    @field_validator("semester", "academic_year", "cgpa", mode="before")
    @classmethod
    def _onum(cls, v):
        return _opt_number(v)

    @field_validator("skills", "interests", "academic_preferences", "career_goals",
                     "preferred_categories", mode="before")
    @classmethod
    def _lists(cls, v):
        return _str_list(v)

    @field_validator("preferred_language", mode="before")
    @classmethod
    def _lang(cls, v):
        s = (_opt_str(v) or "en").lower()
        return s if s in ("en", "ur") else "en"


class OpportunityInput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    opportunity_id: str
    title: str
    description: Optional[str] = None
    summary: Optional[str] = None
    category: Optional[str] = None
    provider: Optional[str] = None
    required_skills: List[str] = Field(default_factory=list)
    preferred_skills: List[str] = Field(default_factory=list)
    eligible_university_ids: List[str] = Field(default_factory=list)
    eligible_campus_ids: List[str] = Field(default_factory=list)
    eligible_department_ids: List[str] = Field(default_factory=list)
    eligible_programme_ids: List[str] = Field(default_factory=list)
    eligible_degree_levels: List[str] = Field(default_factory=list)
    eligible_semesters: List[int] = Field(default_factory=list)
    min_cgpa: Optional[float] = Field(default=None, ge=0, le=4)
    max_cgpa: Optional[float] = Field(default=None, ge=0, le=4)
    eligibility_criteria: Optional[str] = None
    location: Optional[str] = None
    location_type: Optional[str] = None
    deadline: Optional[date] = None
    start_date: Optional[date] = None
    published_at: Optional[date] = None
    created_at: Optional[date] = None
    publication_status: Optional[str] = None
    verification_status: Optional[str] = None
    status: Optional[str] = None
    lifecycle_status: Optional[str] = None
    keywords: List[str] = Field(default_factory=list)

    @field_validator("opportunity_id", mode="before")
    @classmethod
    def _oid(cls, v):
        s = _opt_str(v)
        if not s:
            raise ValueError("opportunity_id is required")
        return s

    @field_validator("title", mode="before")
    @classmethod
    def _title(cls, v):
        s = _opt_str(v)
        if not s:
            raise ValueError("title is required")
        return s

    @field_validator("description", "summary", "category", "provider", "eligibility_criteria", "location",
                     "location_type", "publication_status", "verification_status", "status",
                     "lifecycle_status", mode="before")
    @classmethod
    def _ostr(cls, v):
        return _opt_str(v)

    @field_validator("required_skills", "preferred_skills", "eligible_university_ids", "eligible_campus_ids",
                     "eligible_department_ids", "eligible_programme_ids", "eligible_degree_levels",
                     "keywords", mode="before")
    @classmethod
    def _lists(cls, v):
        return _str_list(v)

    @field_validator("eligible_semesters", mode="before")
    @classmethod
    def _sems(cls, v):
        out = []
        for item in _as_list(v):
            if item is None or (isinstance(item, str) and not item.strip()):
                continue
            try:
                out.append(int(item))
            except (TypeError, ValueError):
                raise ValueError(f"semester values must be integers, got {item!r}")
        return out

    @field_validator("min_cgpa", "max_cgpa", mode="before")
    @classmethod
    def _cg(cls, v):
        return _opt_number(v)

    @field_validator("deadline", "start_date", "published_at", "created_at", mode="before")
    @classmethod
    def _dates(cls, v):
        return _parse_date(v)

    @model_validator(mode="after")
    def _range(self):
        if self.min_cgpa is not None and self.max_cgpa is not None and self.min_cgpa > self.max_cgpa:
            raise ValueError("min_cgpa must not be greater than max_cgpa")
        return self
