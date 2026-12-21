"""Academic (department/programme), level/semester and category matchers."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from ..preprocessing.prepare import PreparedOpportunity, PreparedStudent

NEUTRAL = 0.5
OPEN_FIELD_BONUS = 0.25  # max uplift over neutral when opportunity text names the student's field
RESTRICTED_FIELD_FACTOR = 0.6
UNKNOWN_RESTRICTED = 0.25
NO_RESTRICTION_FIT = 0.6
UNKNOWN_FIT = 0.4


@dataclass
class AcademicMatch:
    score: float
    department: bool
    programme: bool
    open_to_all: bool
    field_overlap: float
    field_name: Optional[str] = None


def field_overlap(student: PreparedStudent, opp: PreparedOpportunity):
    """Best fraction of the student's department/programme name found in the opportunity text."""
    best, best_name = 0.0, None
    for display, toks, phrase in student.field_names:
        if phrase.strip() and phrase in opp.text_phrase:
            frac = 1.0
        else:
            frac = sum(1 for t in toks if t in opp.token_set) / len(toks)
        if frac > best:
            best, best_name = frac, display
    return best, best_name


def match_academic(student: PreparedStudent, opp: PreparedOpportunity) -> AcademicMatch:
    prog = bool(opp.programme_ids and student.programme_id and student.programme_id in opp.programme_ids)
    dept = bool(opp.department_ids and student.department_id and student.department_id in opp.department_ids)
    overlap, name = field_overlap(student, opp)
    open_all = opp.open_to_all_departments
    if prog:
        score = 1.0
    elif dept:
        score = 0.8
    elif open_all:
        score = min(1.0, NEUTRAL + OPEN_FIELD_BONUS * overlap)
    else:
        base = UNKNOWN_RESTRICTED if (student.department_id is None and student.programme_id is None) else 0.0
        score = max(base, RESTRICTED_FIELD_FACTOR * overlap)
    return AcademicMatch(score, dept, prog, open_all, overlap, name)


def _fit(restricted: bool, known: bool, ok: bool) -> float:
    if not restricted:
        return NO_RESTRICTION_FIT
    if not known:
        return UNKNOWN_FIT
    return 1.0 if ok else 0.0


@dataclass
class LevelMatch:
    score: float
    degree_fit: float
    semester_fit: float


def match_level_semester(student: PreparedStudent, opp: PreparedOpportunity) -> LevelMatch:
    deg = _fit(bool(opp.degree_levels), student.degree_level is not None,
               student.degree_level in opp.degree_levels)
    known_sem = student.semester is not None or student.academic_year is not None
    ok_sem = (student.semester in opp.semesters) or (student.academic_year in opp.semesters)
    sem = _fit(bool(opp.semesters), known_sem, ok_sem)
    return LevelMatch((deg + sem) / 2.0, deg, sem)


@dataclass
class CategoryMatch:
    score: float
    matched: bool


def match_category(student: PreparedStudent, opp: PreparedOpportunity) -> CategoryMatch:
    if not student.preferred_categories:
        return CategoryMatch(0.5, False)
    if opp.category and opp.category in student.preferred_categories:
        return CategoryMatch(1.0, True)
    return CategoryMatch(0.0, False)
