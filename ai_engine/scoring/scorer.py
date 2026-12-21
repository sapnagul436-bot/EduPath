"""Relevance scorer: weighted sum of component scores (0..1) scaled to 0..100."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

from ..matching import (
    AcademicMatch, CategoryMatch, LevelMatch, SkillMatch, match_academic, match_career, match_category,
    match_interests, match_level_semester, match_skills,
)
from ..preprocessing.prepare import PreparedOpportunity, PreparedStudent
from .config import COMPONENTS, ScoringConfig


@dataclass
class ScoreResult:
    score: float
    components: Dict[str, float]
    breakdown: Dict[str, Dict[str, float]]
    skills: SkillMatch
    matching_interests: List[str]
    matching_career: List[str]
    academic: AcademicMatch
    level: LevelMatch
    category: CategoryMatch


def combine(components: Dict[str, float], config: ScoringConfig):
    """Return (final 0..100 score rounded to 2dp, breakdown dict)."""
    total = 0.0
    breakdown: Dict[str, Dict[str, float]] = {}
    for name in COMPONENTS:
        value = min(1.0, max(0.0, components.get(name, 0.0)))
        weight = getattr(config, name)
        contribution = weight * value * 100.0
        total += contribution
        breakdown[name] = {"component_score": round(value, 4), "weight": round(weight, 4),
                           "contribution": round(contribution, 2)}
    return round(min(100.0, max(0.0, total)), 2), breakdown


def score_opportunity(student: PreparedStudent, opp: PreparedOpportunity, config: ScoringConfig) -> ScoreResult:
    sk = match_skills(student, opp, config)
    int_score, interests = match_interests(student, opp, config)
    car_score, career = match_career(student, opp, config)
    ac = match_academic(student, opp)
    lv = match_level_semester(student, opp)
    cat = match_category(student, opp)
    components = {
        "skills": sk.score, "interests": int_score, "academic": ac.score,
        "level_semester": lv.score, "category": cat.score, "career": car_score,
    }
    score, breakdown = combine(components, config)
    return ScoreResult(score, components, breakdown, sk, interests, career, ac, lv, cat)
