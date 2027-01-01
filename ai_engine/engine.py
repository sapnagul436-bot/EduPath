"""RecommendationEngine: orchestrates validation, eligibility, scoring, ranking and explanation."""
from __future__ import annotations

import copy
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence

from .eligibility import NOT_ELIGIBLE, EligibilityResult, assess
from .exceptions import ValidationError
from .explanations import build_explanation
from .matching import opportunity_similarity
from .preprocessing import PreparedOpportunity, PreparedStudent, prepare_opportunity, prepare_student
from .ranking import rank, sort_key
from .scoring import ScoreResult, ScoringConfig, score_opportunity

VERIFIED_STATUSES = {"verified", "approved"}
INACTIVE_STATUSES = {"expired": "expired", "archived": "archived"}
SAVED_BLEND = 0.5  # weight of saved-similarity in from_saved()


@dataclass
class _Candidate:
    opp: PreparedOpportunity
    elig: EligibilityResult
    sr: ScoreResult
    score: float
    breakdown: Dict[str, Dict[str, float]]
    similar_to_saved: bool = False


def _as_date(value: Any) -> Optional[date]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        raise ValidationError({"today": "must be a date or ISO date string"}, entity="engine")


class RecommendationEngine:
    """Rule-based, deterministic recommender. Eligibility is independent of the relevance score."""

    def __init__(self, config: Optional[ScoringConfig] = None, today: Any = None) -> None:
        self.config = config or ScoringConfig()
        self._today = _as_date(today)

    # ------------------------------------------------------------------ utils
    def today(self) -> date:
        return self._today or date.today()

    def _generated_at(self) -> str:
        if self._today:
            return datetime(self._today.year, self._today.month, self._today.day, tzinfo=timezone.utc).isoformat()
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _check_list(opportunities: Any) -> Sequence:
        if opportunities is None:
            return []
        if isinstance(opportunities, (str, bytes, Mapping)) or not isinstance(opportunities, Iterable):
            raise ValidationError("opportunities must be a list of dicts", entity="opportunities")
        return opportunities if isinstance(opportunities, (list, tuple)) else list(opportunities)

    def _prepare_all(self, opportunities: Any, excluded: Counter) -> List[PreparedOpportunity]:
        out = []
        for raw in self._check_list(opportunities):
            try:
                out.append(prepare_opportunity(raw))
            except ValidationError:
                excluded["invalid"] += 1
        return out

    def exclusion_reason(self, opp: PreparedOpportunity, today: Optional[date] = None) -> Optional[str]:
        """Why an opportunity may not be shown at all (None = active)."""
        today = today or self.today()
        if opp.publication_status != "published":
            return "unpublished"
        if opp.verification_status not in VERIFIED_STATUSES:
            return "unverified"
        if opp.lifecycle_status in INACTIVE_STATUSES:
            return INACTIVE_STATUSES[opp.lifecycle_status]
        if opp.deadline is not None and opp.deadline < today:
            return "expired"
        return None

    def _active(self, prepared: List[PreparedOpportunity], excluded: Counter) -> List[PreparedOpportunity]:
        today = self.today()
        out = []
        for p in prepared:
            reason = self.exclusion_reason(p, today)
            if reason:
                excluded[reason] += 1
            else:
                out.append(p)
        return out

    def _candidate(self, st: PreparedStudent, opp: PreparedOpportunity) -> _Candidate:
        elig = assess(st, opp)
        sr = score_opportunity(st, opp, self.config)
        return _Candidate(opp, elig, sr, sr.score, sr.breakdown)

    def _record(self, c: _Candidate, rank_no: int, language: str) -> Dict[str, Any]:
        sr, ac, opp = c.sr, c.sr.academic, c.opp
        explanation = build_explanation(
            language=language,
            matching_skills=sr.skills.matching_skills,
            matching_interests=sr.matching_interests,
            matching_career=sr.matching_career,
            department_match=ac.department,
            programme_match=ac.programme,
            field_match=ac.field_name if ac.field_overlap >= 0.5 else None,
            category_match=opp.category if sr.category.matched else None,
            open_to_all_departments=ac.open_to_all,
            similar_to_saved=c.similar_to_saved,
            eligibility_status=c.elig.status,
            missing_info=c.elig.missing_info,
            failed_checks=c.elig.failed_checks,
            failed_criteria=[k["criterion"] for k in c.elig.checks if k["result"] == "not_met"],
            deadline=opp.deadline,
        )
        return {
            "opportunity_id": opp.opportunity_id,
            "relevance_score": c.score,
            "rank": rank_no,
            "eligibility_status": c.elig.status,
            "eligibility_reasons": list(c.elig.reasons) + [f"Not met: {f}" for f in c.elig.failed_checks],
            "eligibility_checks": [dict(k) for k in c.elig.checks],
            "missing_info": list(c.elig.missing_info),
            "profile_coverage": sr.coverage,
            "profile_gaps": list(sr.gaps or []),
            "matching_skills": list(sr.skills.matching_skills),
            "matching_interests": list(sr.matching_interests),
            "matching_department": ac.department,
            "matching_programme": ac.programme,
            "score_breakdown": copy.deepcopy(c.breakdown),
            "explanation": explanation,
        }

    # ------------------------------------------------------------- core API
    def recommend(self, student: Mapping[str, Any], opportunities: Sequence[Mapping[str, Any]], top_k: Optional[int] = 10,
                  include_ineligible: bool = False, min_score: float = 0.0,
                  language: Optional[str] = None) -> Dict[str, Any]:
        return self._run(student, opportunities, top_k, include_ineligible, min_score, language)

    def _run(self, student, opportunities, top_k, include_ineligible, min_score, language,
             keep: Optional[Callable[[_Candidate], Optional[str]]] = None,
             pool: Optional[Callable[[PreparedStudent, List[PreparedOpportunity], Counter], List[_Candidate]]] = None
             ) -> Dict[str, Any]:
        st = prepare_student(student)
        if top_k is not None and (isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 0):
            raise ValidationError({"top_k": "must be a non-negative integer or None"}, entity="arguments")
        if isinstance(min_score, bool) or not isinstance(min_score, (int, float)):
            raise ValidationError({"min_score": "must be a number"}, entity="arguments")
        lang = language or st.preferred_language
        excluded: Counter = Counter()
        prepared = self._prepare_all(opportunities, excluded)
        total = len(self._check_list(opportunities))
        if pool is not None:
            cands = pool(st, prepared, excluded)
        else:
            cands = [self._candidate(st, o) for o in self._active(prepared, excluded)]
        kept: List[_Candidate] = []
        for c in cands:
            if not include_ineligible and c.elig.status == NOT_ELIGIBLE:
                excluded["not_eligible"] += 1
            elif keep is not None and (why := keep(c)):
                excluded[why] += 1
            elif c.score < min_score:
                excluded["below_min_score"] += 1
            else:
                kept.append(c)
        ranked, dups = rank(
            kept, key=lambda c: sort_key(c.score, c.elig.status, c.opp.deadline, c.opp.id_key),
            id_key=lambda c: c.opp.id_key, dup_key=lambda c: c.opp.dup_key, top_k=top_k)
        if dups:
            excluded["duplicate"] += dups
        return {
            "student_id": st.student_id,
            "generated_at": self._generated_at(),
            "total_candidates": total,
            "total_excluded": sum(excluded.values()),
            "excluded_reasons": dict(excluded),
            "recommendations": [self._record(c, i, lang) for i, c in enumerate(ranked, 1)],
        }

    # -------------------------------------------------------------- helpers
    def latest(self, opportunities: Sequence[Mapping[str, Any]], limit: int = 10) -> List[Dict[str, Any]]:
        """Newest active opportunities (by published_at/created_at, undated last), de-duplicated."""
        excluded: Counter = Counter()
        active = self._active(self._prepare_all(opportunities, excluded), excluded)
        undated = date.min.toordinal()
        active.sort(key=lambda o: (-(o.published_at.toordinal() if o.published_at else undated), o.id_key))
        ranked = self._dedupe_sorted(active)
        return [self._summary(o) for o in ranked[: max(0, limit)]]

    @staticmethod
    def _dedupe_sorted(items: List[PreparedOpportunity]) -> List[PreparedOpportunity]:
        seen_i, seen_d, out = set(), set(), []
        for o in items:
            if o.id_key in seen_i or (o.dup_key is not None and o.dup_key in seen_d):
                continue
            seen_i.add(o.id_key)
            if o.dup_key is not None:
                seen_d.add(o.dup_key)
            out.append(o)
        return out

    @staticmethod
    def _summary(o: PreparedOpportunity) -> Dict[str, Any]:
        return {"opportunity_id": o.opportunity_id, "title": o.title, "category": o.category,
                "provider": o.provider or None,
                "deadline": o.deadline.isoformat() if o.deadline else None,
                "published_at": o.published_at.isoformat() if o.published_at else None}

    def similar(self, opportunity_id: Any, opportunities: Sequence[Mapping[str, Any]], top_k: int = 5) -> List[Dict[str, Any]]:
        """Active opportunities most similar (text + skills + category) to the given one; excludes itself."""
        excluded: Counter = Counter()
        prepared = self._prepare_all(opportunities, excluded)
        key = str(opportunity_id).strip().lower()
        target = next((p for p in prepared if p.id_key == key), None)
        if target is None:
            raise ValidationError({"opportunity_id": f"{opportunity_id!r} not found in opportunities"}, entity="arguments")
        scored = []
        for o in self._active(prepared, excluded):
            if o.id_key == target.id_key or (target.dup_key is not None and o.dup_key == target.dup_key):
                continue
            sim = opportunity_similarity(target, o)
            if sim > 0:
                scored.append((sim, o))
        scored.sort(key=lambda t: (-t[0], t[1].deadline.toordinal() if t[1].deadline else date.max.toordinal(), t[1].id_key))
        picked = self._dedupe_sorted([o for _, o in scored])
        sims = {o.id_key: s for s, o in scored}
        out = []
        for o in picked[: max(0, top_k)]:
            d = self._summary(o)
            d["similarity"] = round(sims[o.id_key], 4)
            out.append(d)
        return out

    def by_department(self, student, opportunities, top_k: Optional[int] = 10, **kw) -> Dict[str, Any]:
        """Opportunities that explicitly list the student's department or programme."""
        return self._run(student, opportunities, top_k, kw.get("include_ineligible", False),
                         kw.get("min_score", 0.0), kw.get("language"),
                         keep=lambda c: None if (c.sr.academic.department or c.sr.academic.programme)
                         else "not_department_match")

    def cross_disciplinary(self, student, opportunities, top_k: Optional[int] = 10, **kw) -> Dict[str, Any]:
        """Relevant by skills/interests but not explicitly targeted at the student's department/programme."""
        def keep(c: _Candidate) -> Optional[str]:
            if c.sr.academic.department or c.sr.academic.programme:
                return "department_match"
            if not (c.sr.skills.matching_skills or c.sr.matching_interests):
                return "no_skill_or_interest_match"
            return None
        return self._run(student, opportunities, top_k, kw.get("include_ineligible", False),
                         kw.get("min_score", 0.0), kw.get("language"), keep=keep)

    def by_deadline(self, opportunities: Sequence[Mapping[str, Any]], within_days: int = 30) -> List[Dict[str, Any]]:
        """Active opportunities whose deadline falls within the next ``within_days`` days (soonest first)."""
        excluded: Counter = Counter()
        today = self.today()
        limit = today + timedelta(days=max(0, within_days))
        active = self._dedupe_sorted(self._active(self._prepare_all(opportunities, excluded), excluded))
        hits = [o for o in active if o.deadline is not None and today <= o.deadline <= limit]
        hits.sort(key=lambda o: (o.deadline, o.id_key))
        out = []
        for o in hits:
            d = self._summary(o)
            d["days_left"] = (o.deadline - today).days
            out.append(d)
        return out

    def from_saved(self, student, saved_opportunity_ids: Iterable[Any], opportunities, top_k: Optional[int] = 10,
                   **kw) -> Dict[str, Any]:
        """Recommend active opportunities similar to the saved ones (never the saved ones themselves).

        score = 0.5 * profile relevance + 0.5 * (max similarity to a saved item * 100).
        """
        saved_keys = {str(s).strip().lower() for s in (saved_opportunity_ids or [])}

        def pool(st: PreparedStudent, prepared: List[PreparedOpportunity], excluded: Counter) -> List[_Candidate]:
            saved = [p for p in prepared if p.id_key in saved_keys]
            saved_dups = {p.dup_key for p in saved if p.dup_key is not None}
            out = []
            for o in self._active(prepared, excluded):
                if o.id_key in saved_keys or (o.dup_key is not None and o.dup_key in saved_dups):
                    excluded["already_saved"] += 1
                    continue
                sim = max((opportunity_similarity(s, o) for s in saved), default=0.0)
                if sim <= 0:
                    excluded["not_similar_to_saved"] += 1
                    continue
                c = self._candidate(st, o)
                b = {k: {"component_score": v["component_score"], "weight": round(v["weight"] * (1 - SAVED_BLEND), 4),
                         "contribution": round(v["contribution"] * (1 - SAVED_BLEND), 2)} for k, v in c.breakdown.items()}
                b["saved_similarity"] = {"component_score": round(sim, 4), "weight": SAVED_BLEND,
                                         "contribution": round(SAVED_BLEND * sim * 100, 2)}
                c.breakdown = b
                c.score = round(min(100.0, max(0.0, (1 - SAVED_BLEND) * c.sr.score + SAVED_BLEND * sim * 100)), 2)
                c.similar_to_saved = True
                out.append(c)
            return out

        return self._run(student, opportunities, top_k, kw.get("include_ineligible", False),
                         kw.get("min_score", 0.0), kw.get("language"), pool=pool)


def recommend(student: Mapping[str, Any], opportunities: Sequence[Mapping[str, Any]], **kw) -> Dict[str, Any]:
    """Convenience wrapper. Accepts ``config``/``today`` plus the keyword args of ``RecommendationEngine.recommend``."""
    config = kw.pop("config", None)
    today = kw.pop("today", None)
    return RecommendationEngine(config=config, today=today).recommend(student, opportunities, **kw)
