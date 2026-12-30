"""Opportunity-to-opportunity similarity (text + skills + category)."""
from __future__ import annotations

from ..preprocessing.prepare import PreparedOpportunity

W_TEXT, W_SKILLS, W_CATEGORY = 0.5, 0.3, 0.2


def _jaccard(a, b) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    return inter / (len(a) + len(b) - inter)


def opportunity_similarity(a: PreparedOpportunity, b: PreparedOpportunity) -> float:
    num = den = 0.0
    if a.sim_tokens and b.sim_tokens:
        num += W_TEXT * _jaccard(a.sim_tokens, b.sim_tokens)
        den += W_TEXT
    if a.skill_phrases and b.skill_phrases:
        num += W_SKILLS * _jaccard(a.skill_phrases, b.skill_phrases)
        den += W_SKILLS
    if a.category and b.category:
        num += W_CATEGORY * (1.0 if a.category == b.category else 0.0)
        den += W_CATEGORY
    return num / den if den else 0.0
