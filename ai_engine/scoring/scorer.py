"""Relevance scorer: weighted sum of component scores (0..1) scaled to 0..100."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Set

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
    coverage: float = 1.0  # share of the scoring weight the student's profile could inform (0..1)
    gaps: Optional[List[str]] = None  # profile items that would improve matching if added


def profile_gaps(student: PreparedStudent) -> List[str]:
    gaps = []
    if not student.skills:
        gaps.append("skills")
    if not student.interests:
        gaps.append("interests")
    if not student.career_goals:
        gaps.append("career_goals")
    if not student.preferred_categories:
        gaps.append("preferred_categories")
    return gaps


_GAP_COMPONENT = {"skills": "skills", "interests": "interests", "career_goals": "career",
                  "preferred_categories": "category"}


def combine(components: Dict[str, float], config: ScoringConfig, active: Optional[Set[str]] = None):
    """Return (final 0..100 score rounded to 2dp, breakdown dict).

    ``active`` (profile-aware mode) lists the components the student's data can inform; the others are dropped, the
    remaining weights re-scaled to sum to 1 and the result discounted by ``min_confidence + (1 - min_confidence) *
    coverage`` so a sparse profile can never look as certain as a complete one.
    """
    total = 0.0
    breakdown: Dict[str, Dict[str, float]] = {}
    scale, confidence = 1.0, 1.0
    if active is not None:
        coverage = sum(getattr(config, n) for n in COMPONENTS if n in active)
        if 0 < coverage < 1:
            scale = 1.0 / coverage
            confidence = config.min_confidence + (1 - config.min_confidence) * coverage
    for name in COMPONENTS:
        value = min(1.0, max(0.0, components.get(name, 0.0)))
        weight = getattr(config, name)
        if active is not None and name not in active:
            breakdown[name] = {"component_score": round(value, 4), "weight": 0.0, "contribution": 0.0}
            continue
        weight = weight * scale * confidence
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
    gaps = profile_gaps(student)
    active = None
    if config.adapt_to_profile:
        active = {n for n in COMPONENTS if n not in {_GAP_COMPONENT[g] for g in gaps}}
    score, breakdown = combine(components, config, active)
    coverage = sum(getattr(config, n) for n in COMPONENTS if active is None or n in active)
    return ScoreResult(score, components, breakdown, sk, interests, career, ac, lv, cat, round(coverage, 4), gaps)
