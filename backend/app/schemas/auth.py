"""Pydantic request schemas for auth + student profile."""
from typing import Optional

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from ..models.base import DegreeLevel


def _strong(pw: str) -> str:
    if len(pw) < 8:
        raise ValueError("Password must be at least 8 characters.")
    if not any(c.isalpha() for c in pw) or not any(c.isdigit() for c in pw):
        raise ValueError("Password must contain letters and digits.")
    return pw


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class StudentRegisterIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    email: EmailStr
    password: str = Field(max_length=128)
    university_id: int
    campus_id: Optional[int] = None
    department_id: int
    programme_id: int
    degree_level: str
    semester: Optional[int] = Field(default=None, ge=1, le=16)
    academic_year: Optional[int] = Field(default=None, ge=1, le=8)
    phone: Optional[str] = Field(default=None, max_length=30)
    cgpa: Optional[float] = Field(default=None, ge=0, le=4)
    skills: list[str] = Field(default_factory=list, max_length=50)
    interests: list[str] = Field(default_factory=list, max_length=50)
    career_goals: Optional[str] = Field(default=None, max_length=1000)
    academic_preferences: list[str] = Field(default_factory=list, max_length=30)
    preferred_categories: list[str] = Field(default_factory=list, max_length=30)
    preferred_language: str = "en"
    linkedin_url: Optional[str] = Field(default=None, max_length=255)
    github_url: Optional[str] = Field(default=None, max_length=255)
    portfolio_url: Optional[str] = Field(default=None, max_length=255)

    _pw = field_validator("password")(_strong)

    @field_validator("degree_level")
    @classmethod
    def _level(cls, v):
        v = v.strip().lower()
        if v not in DegreeLevel.ALL:
            raise ValueError(f"degree_level must be one of {list(DegreeLevel.ALL)}")
        return v

    @field_validator("preferred_language")
    @classmethod
    def _lang(cls, v):
        if v not in ("en", "ur"):
            raise ValueError("preferred_language must be 'en' or 'ur'")
        return v

    @model_validator(mode="after")
    def _term(self):
        if self.semester is None and self.academic_year is None:
            raise ValueError("Either semester or academic_year is required.")
        return self


class OrganizationRegisterIn(BaseModel):
    contact_name: str = Field(min_length=2, max_length=150)
    email: EmailStr
    password: str = Field(max_length=128)
    organization_name: str = Field(min_length=2, max_length=200)
    org_type: Optional[str] = Field(default=None, max_length=60)
    website: Optional[str] = Field(default=None, max_length=255)
    description: Optional[str] = Field(default=None, max_length=2000)
    country: Optional[str] = None
    city: Optional[str] = None
    evidence_url: Optional[str] = Field(default=None, max_length=500)
    evidence_note: Optional[str] = Field(default=None, max_length=2000)

    _pw = field_validator("password")(_strong)


class PasswordResetRequestIn(BaseModel):
    email: EmailStr


class PasswordResetConfirmIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(max_length=128)
    _pw = field_validator("password")(_strong)


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str = Field(max_length=128)
    _pw = field_validator("new_password")(_strong)


class ProfileUpdateIn(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    phone: Optional[str] = Field(default=None, max_length=30)
    campus_id: Optional[int] = None
    department_id: Optional[int] = None
    programme_id: Optional[int] = None
    degree_level: Optional[str] = None
    semester: Optional[int] = Field(default=None, ge=1, le=16)
    academic_year: Optional[int] = Field(default=None, ge=1, le=8)
    cgpa: Optional[float] = Field(default=None, ge=0, le=4)
    career_goals: Optional[str] = Field(default=None, max_length=1000)
    academic_preferences: Optional[list[str]] = None
    preferred_categories: Optional[list[str]] = None
    preferred_location: Optional[str] = Field(default=None, max_length=120)
    preferred_language: Optional[str] = None
    linkedin_url: Optional[str] = Field(default=None, max_length=255)
    github_url: Optional[str] = Field(default=None, max_length=255)
    portfolio_url: Optional[str] = Field(default=None, max_length=255)
    profile_public: Optional[bool] = None
    email_notifications: Optional[bool] = None

    @field_validator("degree_level")
    @classmethod
    def _level(cls, v):
        if v is not None and v.strip().lower() not in DegreeLevel.ALL:
            raise ValueError(f"degree_level must be one of {list(DegreeLevel.ALL)}")
        return v.strip().lower() if v else v

    @field_validator("preferred_language")
    @classmethod
    def _lang(cls, v):
        if v is not None and v not in ("en", "ur"):
            raise ValueError("preferred_language must be 'en' or 'ur'")
        return v


class NameListIn(BaseModel):
    names: list[str] = Field(max_length=50)

    @field_validator("names")
    @classmethod
    def _clean(cls, v):
        out, seen = [], set()
        for n in v:
            n = " ".join(n.split())
            if not n or len(n) > 100:
                raise ValueError("Each name must be 1-100 characters.")
            if n.lower() not in seen:
                seen.add(n.lower())
                out.append(n)
        return out
