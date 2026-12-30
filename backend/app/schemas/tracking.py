"""Request validation for saved opportunities and the application tracker."""
from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..models.base import ApplicationStatus

StatusLiteral = Literal["interested", "planning_to_apply", "applied", "under_review", "accepted", "rejected"]
assert set(StatusLiteral.__args__) == set(ApplicationStatus.ALL)  # keep schema and model enum in lockstep


def _blank_to_none(v):
    return None if isinstance(v, str) and not v.strip() else v


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SaveIn(_Strict):
    opportunity_id: int = Field(ge=1)


class SavedQuery(_Strict):
    page: int = Field(1, ge=1, le=10_000)
    per_page: int = Field(20, ge=1, le=100)
    category: Optional[str] = Field(None, max_length=80)
    availability: Literal["all", "open", "closed", "unavailable"] = "all"
    q: Optional[str] = Field(None, max_length=100)
    sort: Literal["saved_at", "deadline"] = "saved_at"
    order: Optional[Literal["asc", "desc"]] = None

    _b = field_validator("category", "q", mode="before")(lambda cls, v: _blank_to_none(v))


class ApplicationCreate(_Strict):
    opportunity_id: int = Field(ge=1)
    status: StatusLiteral = "interested"
    notes: Optional[str] = Field(None, max_length=2000)
    applied_on: Optional[date] = None
    personal_deadline: Optional[date] = None

    _b = field_validator("notes", mode="before")(lambda cls, v: _blank_to_none(v))


class ApplicationUpdate(_Strict):
    status: Optional[StatusLiteral] = None
    note: Optional[str] = Field(None, max_length=500)   # recorded in the history entry for a status change
    notes: Optional[str] = Field(None, max_length=2000)  # the student's running notes (null/"" clears)
    applied_on: Optional[date] = None
    personal_deadline: Optional[date] = None

    _b = field_validator("note", "notes", mode="before")(lambda cls, v: _blank_to_none(v))

    @model_validator(mode="after")
    def _something_to_change(self):
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        if "status" in self.model_fields_set and self.status is None:
            raise ValueError("status cannot be null.")
        if "note" in self.model_fields_set and "status" not in self.model_fields_set and self.note is not None:
            raise ValueError("note describes a status change; send it together with status (use notes for general notes).")
        return self


class ApplicationQuery(_Strict):
    page: int = Field(1, ge=1, le=10_000)
    per_page: int = Field(20, ge=1, le=100)
    status: Optional[StatusLiteral] = None
    sort: Literal["updated", "created", "deadline"] = "updated"

    _b = field_validator("status", mode="before")(lambda cls, v: _blank_to_none(v))
