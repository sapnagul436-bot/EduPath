"""Exceptions raised by the EduPath AI engine."""
from __future__ import annotations

from typing import Any, Dict, List, Optional


class EngineError(Exception):
    """Base class for all engine errors."""


class ValidationError(EngineError, ValueError):
    """Raised when a student / opportunity payload is invalid.

    ``errors`` is a list of ``{"field": str, "message": str}`` dicts.
    """

    def __init__(self, errors: Any, entity: str = "input") -> None:
        self.entity = entity
        self.errors: List[Dict[str, str]] = self._coerce(errors)
        details = "; ".join(f"{e['field']}: {e['message']}" for e in self.errors)
        super().__init__(f"Invalid {entity}: {details}")

    @staticmethod
    def _coerce(errors: Any) -> List[Dict[str, str]]:
        if isinstance(errors, str):
            return [{"field": "", "message": errors}]
        if isinstance(errors, dict):
            return [{"field": str(k), "message": str(v)} for k, v in errors.items()]
        out: List[Dict[str, str]] = []
        for e in errors or []:
            if isinstance(e, dict):
                out.append({"field": str(e.get("field", "")), "message": str(e.get("message", ""))})
            else:
                out.append({"field": "", "message": str(e)})
        return out

    @property
    def fields(self) -> List[str]:
        return [e["field"] for e in self.errors]


class ConfigError(EngineError, ValueError):
    """Raised for an invalid :class:`ScoringConfig`."""
