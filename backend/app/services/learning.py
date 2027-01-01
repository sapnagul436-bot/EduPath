"""What EduPath learns from a student's own behaviour, kept deliberately simple and explainable.

Signals (all the student's own actions): opportunities they marked *useful*, saved, or started tracking.
* Categories that appear for at least ``MIN_SIGNALS`` different opportunities are treated as extra preferred
  categories (at most ``MAX_LEARNED``), so the engine's normal "category you prefer" logic and explanation apply.
* Opportunities the student marked *not useful* are left out of their recommendation lists. They stay searchable.
Nothing here decides eligibility, and nothing is learned from other students.
"""
from __future__ import annotations

from typing import Dict, Set, Tuple

from ..extensions import db
from ..models import ApplicationTracker, Opportunity, RecommendationFeedback, SavedOpportunity

MIN_SIGNALS = 2
MAX_LEARNED = 3


def dismissed_ids(user_id: int) -> Set[int]:
    return {r[0] for r in db.session.execute(
        db.select(RecommendationFeedback.opportunity_id)
        .where(RecommendationFeedback.user_id == user_id, RecommendationFeedback.useful.is_(False)))}


def learned_categories(user_id: int) -> list[str]:
    liked = {r[0] for r in db.session.execute(
        db.select(RecommendationFeedback.opportunity_id)
        .where(RecommendationFeedback.user_id == user_id, RecommendationFeedback.useful.is_(True)))}
    liked |= {r[0] for r in db.session.execute(
        db.select(SavedOpportunity.opportunity_id).where(SavedOpportunity.user_id == user_id))}
    liked |= {r[0] for r in db.session.execute(
        db.select(ApplicationTracker.opportunity_id).where(ApplicationTracker.user_id == user_id))}
    liked -= dismissed_ids(user_id)
    if not liked:
        return []
    from ..models import OpportunityCategory
    rows = db.session.execute(
        db.select(OpportunityCategory.slug, db.func.count(Opportunity.id))
        .join(Opportunity, Opportunity.category_id == OpportunityCategory.id)
        .where(Opportunity.id.in_(liked)).group_by(OpportunityCategory.slug)).all()
    counts: Dict[str, int] = {slug: n for slug, n in rows}
    ranked = sorted((s for s, n in counts.items() if n >= MIN_SIGNALS), key=lambda s: (-counts[s], s))
    return ranked[:MAX_LEARNED]


def student_engine_input(profile) -> Tuple[dict, list[str]]:
    """The engine's student dict with learned categories merged in, plus the learned slugs (for transparency)."""
    data = profile.to_engine_input()
    learned = [c for c in learned_categories(profile.user_id)
               if c not in {str(x).strip().lower() for x in data.get("preferred_categories") or []}]
    if learned:
        data["preferred_categories"] = list(data.get("preferred_categories") or []) + learned
    return data, learned
