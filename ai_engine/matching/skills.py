"""Skill matcher."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List

from typing import TYPE_CHECKING

from ..preprocessing.prepare import PreparedOpportunity, PreparedStudent, Term

if TYPE_CHECKING:  # avoid a circular import with scoring
    from ..scoring.config import ScoringConfig


@dataclass
class SkillMatch:
    score: float = 0.0
    matched_required: List[str] = field(default_factory=list)
    matched_preferred: List[str] = field(default_factory=list)
    matched_fallback: List[str] = field(default_factory=list)
    used_fallback: bool = False

    @property
    def matching_skills(self) -> List[str]:
        return self.matched_required + self.matched_preferred + self.matched_fallback


def _same_skill(a: Term, b: Term) -> bool:
    return a.phrase == b.phrase or a.phrase in b.phrase or b.phrase in a.phrase


def _has(student_skills, term: Term) -> bool:
    for s in student_skills:
        if _same_skill(s, term):
            return True
    return False


def match_skills(student: PreparedStudent, opp: PreparedOpportunity, config: ScoringConfig) -> SkillMatch:
    res = SkillMatch()
    if not student.skills:
        return res
    if opp.required_skills or opp.preferred_skills:
        mr = [t.display for t in opp.required_skills if _has(student.skills, t)]
        mp = [t.display for t in opp.preferred_skills if _has(student.skills, t)]
        wr, wp = config.required_skill_weight, config.preferred_skill_weight
        denom = wr * len(opp.required_skills) + wp * len(opp.preferred_skills)
        if denom > 0:
            res.score = min(1.0, (wr * len(mr) + wp * len(mp)) / denom)
        res.matched_required, res.matched_preferred = mr, mp
        return res
    # No skills listed: keyword overlap with title/description at lower confidence.
    hits = [s.display for s in student.skills if s.phrase in opp.text_phrase]
    res.used_fallback = True
    if hits:
        denom = min(len(student.skills), config.fallback_skill_saturation)
        res.score = min(1.0, len(hits) / denom) * config.fallback_skill_confidence
        res.matched_fallback = hits
    return res
