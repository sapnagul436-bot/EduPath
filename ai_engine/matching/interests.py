"""Interest / career keyword overlap matcher."""
from __future__ import annotations

from typing import List, Sequence, Tuple

from typing import TYPE_CHECKING

from ..preprocessing.prepare import PreparedOpportunity, PreparedStudent, Term

if TYPE_CHECKING:  # avoid a circular import with scoring
    from ..scoring.config import ScoringConfig

TITLE_HIT = 1.0
TEXT_HIT = 0.85
PARTIAL_FACTOR = 0.7  # multiplied by fraction of content tokens present
PARTIAL_MIN = 0.5


def term_score(term: Term, opp: PreparedOpportunity) -> float:
    if term.phrase in opp.title_phrase:
        return TITLE_HIT
    if term.phrase in opp.text_phrase:
        return TEXT_HIT
    if len(term.content) >= 2:
        frac = sum(1 for t in term.content if t in opp.token_set) / len(term.content)
        if frac >= PARTIAL_MIN:
            return PARTIAL_FACTOR * frac
    return 0.0


def term_overlap(terms: Sequence[Term], opp: PreparedOpportunity, saturation: int) -> Tuple[float, List[str]]:
    """Score in 0..1 (sum of per-term scores / min(n_terms, saturation)) and matched terms."""
    if not terms:
        return 0.0, []
    total = 0.0
    matched: List[str] = []
    for t in terms:
        s = term_score(t, opp)
        if s > 0:
            total += s
            matched.append(t.display)
    return min(1.0, total / min(len(terms), saturation)), matched


def match_interests(student: PreparedStudent, opp: PreparedOpportunity, config: ScoringConfig):
    return term_overlap(student.interests, opp, config.interest_saturation)


def match_career(student: PreparedStudent, opp: PreparedOpportunity, config: ScoringConfig):
    return term_overlap(student.career_goals, opp, config.career_saturation)
