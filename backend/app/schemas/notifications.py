"""Request validation for /api/v1/notifications."""
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..services.notification_messages import CATEGORIES

Category = Literal["application_updates", "deadline_reminders", "saved_opportunity_updates", "review_updates"]
assert set(Category.__args__) == set(CATEGORIES)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class NotificationQuery(_Strict):
    page: int = Field(1, ge=1, le=10_000)
    per_page: int = Field(20, ge=1, le=100)
    unread: Optional[bool] = None
    category: Optional[Category] = None
    lang: Optional[Literal["en", "ur"]] = None

    @field_validator("category", "lang", "unread", mode="before")
    @classmethod
    def _blank(cls, v):
        return None if isinstance(v, str) and not v.strip() else v


class ReadAllIn(_Strict):
    category: Optional[Category] = None


class PreferencesIn(_Strict):
    application_updates: Optional[bool] = None
    deadline_reminders: Optional[bool] = None
    saved_opportunity_updates: Optional[bool] = None
    review_updates: Optional[bool] = None
    email_notifications: Optional[bool] = None
    reminder_days: Optional[list[int]] = Field(None, min_length=1, max_length=5)

    @field_validator("reminder_days")
    @classmethod
    def _days(cls, v):
        if v is None:
            return v
        if any(not 1 <= d <= 30 for d in v):
            raise ValueError("each reminder day must be between 1 and 30")
        if len(set(v)) != len(v):
            raise ValueError("reminder days must be unique")
        return v

    def changes(self) -> dict:
        """Only what the client sent; explicit null is refused (a switch is on or off, never unset)."""
        sent = {k: getattr(self, k) for k in self.model_fields_set}
        if not sent:
            raise ValueError("Provide at least one preference to change.")
        if any(v is None for v in sent.values()):
            raise ValueError("Preferences cannot be null.")
        return sent
