"""Request validation for /api/v1/recommendations."""
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

MODES = ("personalized", "department", "cross_disciplinary", "saved", "latest", "deadline")


class RecommendationQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    mode: Literal["personalized", "department", "cross_disciplinary", "saved", "latest", "deadline"] = "personalized"
    limit: int = Field(10, ge=1, le=50)
    include_ineligible: bool = False
    min_score: float = Field(0.0, ge=0, le=100)
    category: Optional[str] = Field(None, max_length=80)
    language: Optional[Literal["en", "ur"]] = None
    within_days: int = Field(30, ge=1, le=365)  # used by mode=deadline only

    @field_validator("category", mode="before")
    @classmethod
    def _blank_is_none(cls, v):
        return None if isinstance(v, str) and not v.strip() else v


class FeedbackIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    useful: bool
    comment: Optional[str] = Field(None, max_length=500)

    @field_validator("comment", mode="before")
    @classmethod
    def _blank_is_none(cls, v):
        return None if isinstance(v, str) and not v.strip() else v
