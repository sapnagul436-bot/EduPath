from typing import Optional

from pydantic import BaseModel, Field, field_validator

from ..models.base import AcademicStructure, DegreeLevel


class UniversityIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    short_name: str = Field(min_length=2, max_length=30)
    country: str = Field(min_length=2, max_length=80)
    city: Optional[str] = Field(default=None, max_length=80)
    website: Optional[str] = Field(default=None, max_length=255)
    email_domain: Optional[str] = Field(default=None, max_length=120)
    description: Optional[str] = None
    status: str = "active"


class UniversityPatch(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    short_name: Optional[str] = Field(default=None, min_length=2, max_length=30)
    country: Optional[str] = None
    city: Optional[str] = None
    website: Optional[str] = None
    email_domain: Optional[str] = None
    description: Optional[str] = None
    status: Optional[str] = None


class CampusIn(BaseModel):
    university_id: int
    name: str = Field(min_length=2, max_length=150)
    city: Optional[str] = None
    address: Optional[str] = Field(default=None, max_length=255)
    status: str = "active"


class FacultyIn(BaseModel):
    university_id: int
    campus_id: Optional[int] = None
    name: str = Field(min_length=2, max_length=150)
    description: Optional[str] = None
    status: str = "active"


class DepartmentIn(BaseModel):
    university_id: int
    campus_id: Optional[int] = None
    faculty_id: Optional[int] = None
    name: str = Field(min_length=2, max_length=150)
    discipline: Optional[str] = Field(default=None, max_length=100)
    description: Optional[str] = None
    status: str = "active"


class ProgrammeIn(BaseModel):
    department_id: int
    name: str = Field(min_length=2, max_length=200)
    degree_level: str
    duration_years: Optional[float] = Field(default=None, gt=0, le=10)
    academic_structure: str = AcademicStructure.SEMESTER
    total_terms: Optional[int] = Field(default=None, ge=1, le=20)
    status: str = "active"

    @field_validator("degree_level")
    @classmethod
    def _lvl(cls, v):
        v = v.strip().lower()
        if v not in DegreeLevel.ALL:
            raise ValueError(f"degree_level must be one of {list(DegreeLevel.ALL)}")
        return v

    @field_validator("academic_structure")
    @classmethod
    def _struct(cls, v):
        if v not in AcademicStructure.ALL:
            raise ValueError(f"academic_structure must be one of {list(AcademicStructure.ALL)}")
        return v


class GenericPatch(BaseModel):
    """Partial update; fields validated per-entity by the route's allow-list."""
    model_config = {"extra": "allow"}
