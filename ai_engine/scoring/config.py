"""Configurable scoring weights."""
from __future__ import annotations

import math
from dataclasses import dataclass, fields
from typing import Dict

from ..exceptions import ConfigError

COMPONENTS = ("skills", "interests", "academic", "level_semester", "category", "career")


@dataclass
class ScoringConfig:
    """Component weights (sum to 1) and matching parameters.

    If the weights do not sum to 1 they are rescaled when ``auto_normalize`` is true,
    otherwise :class:`ConfigError` is raised.
    """

    skills: float = 0.30
    interests: float = 0.25
    academic: float = 0.20
    level_semester: float = 0.10
    category: float = 0.10
    career: float = 0.05
    auto_normalize: bool = True
    # When true, components the student gave no data for (skills, interests, career goals, preferred categories) are
    # left out and the remaining weights are re-scaled, then discounted by ``min_confidence`` .. 1 according to how
    # much of the profile was available. Off by default so scores stay comparable with earlier versions.
    adapt_to_profile: bool = False
    min_confidence: float = 0.6
    required_skill_weight: float = 1.0
    preferred_skill_weight: float = 0.5
    fallback_skill_confidence: float = 0.7  # multiplier when skills are inferred from free text
    interest_saturation: int = 3  # matched interests needed for a full interest score
    career_saturation: int = 3
    fallback_skill_saturation: int = 3

    def __post_init__(self) -> None:
        for name in COMPONENTS:
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                raise ConfigError(f"weight '{name}' must be a finite number")
            if v < 0:
                raise ConfigError(f"weight '{name}' must not be negative")
        total = sum(getattr(self, n) for n in COMPONENTS)
        if total <= 0:
            raise ConfigError("at least one weight must be positive")
        if abs(total - 1.0) > 1e-9:
            if not self.auto_normalize:
                raise ConfigError(f"weights must sum to 1.0 (got {total:.6f})")
            for name in COMPONENTS:
                setattr(self, name, getattr(self, name) / total)
        for name in ("required_skill_weight", "preferred_skill_weight"):
            if getattr(self, name) < 0:
                raise ConfigError(f"{name} must not be negative")
        if self.required_skill_weight + self.preferred_skill_weight <= 0:
            raise ConfigError("skill weights must not both be zero")
        if not 0 < self.min_confidence <= 1:
            raise ConfigError("min_confidence must be within (0, 1]")
        if not 0 <= self.fallback_skill_confidence <= 1:
            raise ConfigError("fallback_skill_confidence must be within 0..1")
        for name in ("interest_saturation", "career_saturation", "fallback_skill_saturation"):
            if int(getattr(self, name)) < 1:
                raise ConfigError(f"{name} must be >= 1")

    @property
    def weights(self) -> Dict[str, float]:
        return {n: getattr(self, n) for n in COMPONENTS}

    @classmethod
    def from_dict(cls, data: Dict) -> "ScoringConfig":
        known = {f.name for f in fields(cls)}
        unknown = set(data) - known
        if unknown:
            raise ConfigError(f"unknown config keys: {sorted(unknown)}")
        return cls(**data)
