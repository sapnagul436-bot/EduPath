
from datetime import date

from pydantic import BaseModel, Field


class Opportunity(BaseModel):
    opportunity_id: int = Field(..., gt=0)

    title: str = Field(..., min_length=3, max_length=200)
    category: str = Field(..., min_length=2, max_length=100)

    eligible_universities: list[str] = Field(default_factory=list)
    eligible_departments: list[str] = Field(default_factory=list)
    eligible_programmes: list[str] = Field(default_factory=list)
    eligible_degree_levels: list[str] = Field(default_factory=list)
    eligible_semesters: list[int] = Field(default_factory=list)

    minimum_cgpa: float = Field(default=0, ge=0, le=4)

    required_skills: list[str] = Field(default_factory=list)
    related_interests: list[str] = Field(default_factory=list)

    deadline: date

    verified: bool = False
    published: bool = False
    archived: bool = False
