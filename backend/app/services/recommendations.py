"""Recommendation service: the bridge between the database and the standalone ``ai_engine``.

Responsibilities kept here (and *not* in the engine): choosing the candidate pool, loading it efficiently,
converting ids, joining opportunity details, logging, and feedback. The engine decides eligibility and relevance.

Candidate pool = published + verified + not deleted + not past deadline, newest first, capped at
``RELEVANCE_CAP``. Eligibility is *never* decided here: items the student is not eligible for are excluded (or, on
request, returned labelled "Not Eligible") by the engine, and missing information yields "Possibly Eligible".
"""
from __future__ import annotations

import logging
import time
from typing import Optional

from sqlalchemy import or_
from sqlalchemy.orm import joinedload

from ..extensions import db
from ..models import (Opportunity, OpportunityCategory, RecommendationFeedback, RecommendationLog, SavedOpportunity,
                      opportunity_skills)
from ..models.base import OpportunityStatus as S, PublicationStatus, VerificationStatus
from .learning import dismissed_ids, student_engine_input
from .opportunities import RELEVANCE_CAP, is_public, make_engine, today

log = logging.getLogger(__name__)


PERSONAL_MODES = {"personalized", "department", "cross_disciplinary", "saved"}


class RecommendationError(Exception):
    def __init__(self, message, status=400, code="bad_request"):
        super().__init__(message)
        self.message, self.status, self.code = message, status, code


# --------------------------------------------------------------------------- candidate pool
def candidate_pool(category_slug: Optional[str] = None, limit: int = RELEVANCE_CAP):
    """Active public opportunities (newest first). Returns ``(opportunities, skill_flags)``.

    Query budget is constant in the pool size: one query for the rows (category joined), one ``selectin`` each for
    skills and the five eligibility collections, and one for every opportunity's required/preferred skill flags.
    """
    q = (Opportunity.query.options(joinedload(Opportunity.category))
         .filter(Opportunity.deleted_at.is_(None), Opportunity.status == S.PUBLISHED,
                 Opportunity.publication_status == PublicationStatus.PUBLISHED,
                 Opportunity.verification_status == VerificationStatus.VERIFIED,
                 or_(Opportunity.deadline.is_(None), Opportunity.deadline >= today())))
    if category_slug:
        q = q.join(OpportunityCategory, Opportunity.category_id == OpportunityCategory.id) \
             .filter(OpportunityCategory.slug == category_slug)
    rows = q.order_by(Opportunity.published_at.desc(), Opportunity.id.desc()).limit(limit).all()
    return rows, skill_flags_for(rows)


def skill_flags_for(rows) -> dict[int, dict[int, bool]]:
    """{opportunity_id: {skill_id: is_required}} for many opportunities in one query."""
    flags: dict[int, dict[int, bool]] = {}
    if rows:
        ids = [o.id for o in rows]
        for oid, sid, req in db.session.execute(
                db.select(opportunity_skills.c.opportunity_id, opportunity_skills.c.skill_id,
                          opportunity_skills.c.is_required).where(opportunity_skills.c.opportunity_id.in_(ids))):
            flags.setdefault(oid, {})[sid] = req
    return flags


def engine_inputs(rows, flags):
    return [o.to_engine_input(flags.get(o.id, {})) for o in rows]


def _summary(o: Opportunity) -> dict:
    return {"id": o.id, "title": o.title, "summary": o.summary,
            "category": o.category.to_dict() if o.category else None, "provider_name": o.provider_name,
            "location_type": o.location_type, "city": o.city, "country": o.country,
            "deadline": o.deadline.isoformat() if o.deadline else None}


# --------------------------------------------------------------------------- generation
def generate(user, *, mode="personalized", limit=10, include_ineligible=False, min_score=0.0, category=None,
             language=None, within_days=30):
    """Run the engine for ``user`` and return ``(items, meta)``; always writes one ``RecommendationLog`` row."""

    profile = user.profile
    if profile is None:
        raise RecommendationError("Complete your student profile first.", 409, "profile_required")
    if category:
        if OpportunityCategory.query.filter_by(slug=category, is_active=True).first() is None:
            raise RecommendationError("Unknown category.", 422, "validation_error")

    started = time.perf_counter()
    log_row = RecommendationLog(user_id=user.id, university_id=profile.university_id,
                                department_id=profile.department_id, mode=mode)
    try:
        rows, flags = candidate_pool(category)
        hidden = set()
        if mode in PERSONAL_MODES:
            hidden = dismissed_ids(user.id)
            rows = [o for o in rows if o.id not in hidden]
        by_id = {str(o.id): o for o in rows}
        inputs = engine_inputs(rows, flags)
        engine = make_engine()
        student, learned = student_engine_input(profile)
        note = None
        kw = dict(top_k=limit, include_ineligible=include_ineligible, min_score=min_score, language=language)

        if mode == "personalized":
            res = engine.recommend(student, inputs, **kw)
        elif mode == "department":
            res = engine.by_department(student, inputs, **kw)
        elif mode == "cross_disciplinary":
            res = engine.cross_disciplinary(student, inputs, **kw)
        elif mode == "saved":
            saved = [s.opportunity_id for s in SavedOpportunity.query.filter_by(user_id=user.id).all()]
            if not saved:
                res = {"recommendations": [], "total_candidates": len(inputs), "total_excluded": 0,
                       "excluded_reasons": {}}
                note = "Save some opportunities first; recommendations are based on what you have saved."
            else:
                res = engine.from_saved(student, saved, inputs, **kw)
        elif mode == "latest":
            res = {"recommendations": engine.latest(inputs, limit=limit), "total_candidates": len(inputs),
                   "total_excluded": 0, "excluded_reasons": {}}
        elif mode == "deadline":
            res = {"recommendations": engine.by_deadline(inputs, within_days=within_days),
                   "total_candidates": len(inputs), "total_excluded": 0, "excluded_reasons": {}}
            res["recommendations"] = res["recommendations"][:limit]
        else:  # pragma: no cover - schema restricts mode
            raise RecommendationError("Unknown mode.", 422, "validation_error")

        items = []
        for r in res["recommendations"]:
            o = by_id.get(str(r["opportunity_id"]))  # the engine normalises ids to strings
            if o is None:
                continue
            # personalised modes carry eligibility; latest/deadline are not personalised, so say so honestly
            personalised = "eligibility_status" in r
            items.append({**r, "opportunity_id": o.id, "personalised": personalised, "opportunity": _summary(o)})
        elapsed = (time.perf_counter() - started) * 1000
        meta = {"mode": mode, "candidates": res.get("total_candidates", len(inputs)), "returned": len(items),
                "excluded": res.get("total_excluded", 0), "excluded_reasons": res.get("excluded_reasons", {}),
                "pool_truncated": len(rows) >= RELEVANCE_CAP, "processing_ms": round(elapsed, 1),
                "dismissed_hidden": len(hidden), "learned_categories": learned}
        if note:
            meta["note"] = note
        log_row.candidates, log_row.returned, log_row.processing_ms = meta["candidates"], len(items), meta["processing_ms"]
        log_row.results_json = [{"opportunity_id": i["opportunity_id"], "score": i.get("relevance_score"),
                                 "eligibility": i.get("eligibility_status"),
                                 "category": (i["opportunity"]["category"] or {}).get("slug")} for i in items]
        db.session.add(log_row)
        db.session.commit()
        return items, meta
    except RecommendationError:
        db.session.rollback()
        raise
    except Exception as exc:  # engine/validation failure: log it, do not leak internals
        db.session.rollback()
        log.exception("recommendation failed for user %s", user.id)
        db.session.add(RecommendationLog(user_id=user.id, university_id=profile.university_id,
                                         department_id=profile.department_id, mode=mode, success=False,
                                         error=type(exc).__name__,
                                         processing_ms=round((time.perf_counter() - started) * 1000, 1)))
        db.session.commit()
        raise RecommendationError("Recommendations are temporarily unavailable.", 503, "recommendation_unavailable")


def explain(user, opp: Opportunity) -> dict:
    """Engine assessment of one visible opportunity for the signed-in student, with the full explanation."""
    profile = user.profile
    if profile is None:
        raise RecommendationError("Complete your student profile first.", 409, "profile_required")
    res = make_engine().recommend(student_engine_input(profile)[0], [opp.to_engine_input()], top_k=None,
                                           include_ineligible=True, language=user.preferred_language or None)
    if not res["recommendations"]:
        return {"opportunity_id": opp.id, "eligibility_status": "Eligibility Unknown", "personalised": True,
                "note": "This opportunity is not currently active.", "opportunity": _summary(opp)}
    r = res["recommendations"][0]
    return {**r, "opportunity_id": opp.id, "personalised": True, "opportunity": _summary(opp)}


# --------------------------------------------------------------------------- feedback
def save_feedback(user, opp: Opportunity, useful: bool, comment: Optional[str]) -> RecommendationFeedback:
    """One feedback row per (student, opportunity); a second submission replaces the first."""
    if not is_public(opp):
        raise RecommendationError("Opportunity not found.", 404, "not_found")
    fb = RecommendationFeedback.query.filter_by(user_id=user.id, opportunity_id=opp.id).first()
    if fb is None:
        fb = RecommendationFeedback(user_id=user.id, opportunity_id=opp.id, useful=useful, comment=comment)
        db.session.add(fb)
    else:
        fb.useful, fb.comment = useful, comment
    db.session.commit()
    return fb
