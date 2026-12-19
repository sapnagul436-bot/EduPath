from pydantic import BaseModel, Field


class StudentProfile(BaseModel):
    student_id: int = Field(..., gt=0)
    department: str = Field(..., min_length=2, max_length=100)
    degree: str = Field(..., min_length=1, max_length=20)
    semester: int = Field(..., ge=1, le=12)
    cgpa: float = Field(..., ge=0, le=4)
    skills: list[str] = Field(default_factory=list)
    interests: list[str] = Field(default_factory=list)
    career_goals: list[str] = Field(default_factory=list)