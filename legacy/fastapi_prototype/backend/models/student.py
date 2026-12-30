
from pydantic import BaseModel, Field


class StudentProfile(BaseModel):
    student_id: int = Field(..., gt=0)

    university: str = Field(default="UET Mardan", min_length=2, max_length=150)
    department: str = Field(..., min_length=2, max_length=100)
    programme: str = Field(..., min_length=2, max_length=150)
    degree_level: str = Field(default="Undergraduate", min_length=2, max_length=50)

    semester: int = Field(..., ge=1, le=12)
    cgpa: float = Field(..., ge=0, le=4)

    skills: list[str] = Field(default_factory=list)
    interests: list[str] = Field(default_factory=list)
    career_goals: list[str] = Field(default_factory=list)
    preferred_categories: list[str] = Field(default_factory=list)
    preferred_language: str = Field(default="English")
