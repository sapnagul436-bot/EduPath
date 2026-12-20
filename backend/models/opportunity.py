from datetime import date
from pydantic import BaseModel, Field


class Opportunity(BaseModel):
    opportunity_id: int = Field(..., gt=0)
    title: str = Field(..., min_length=3, max_length=200)
    category: str = Field(..., min_length=2, max_length=100)
    eligible_departments: list[str] = Field(..., min_length=1)
    eligible_degrees: list[str] = Field(..., min_length=1)
    required_semester: int = Field(..., ge=1, le=12)
    required_cgpa: float = Field(..., ge=0, le=4)
    required_skills: list[str] = Field(default_factory=list)
    deadline: date