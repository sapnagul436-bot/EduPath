"""Pure evaluation metrics. They return ``None`` when ground truth is absent."""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set


def _ids(items: Optional[Iterable[Any]]) -> Optional[List[str]]:
    if items is None:
        return None
    out = []
    for it in items:
        out.append(str(it["opportunity_id"]) if isinstance(it, Mapping) else str(it))
    return out


def precision_at_k(recommended: Optional[Sequence[Any]], relevant: Optional[Iterable[Any]], k: int) -> Optional[float]:
    """Hits among the top-k recommendations divided by k. None without ground truth."""
    rec, rel = _ids(recommended), _ids(relevant)
    if rec is None or rel is None or k is None or k <= 0:
        return None
    rel_set = set(rel)
    hits = len({r for r in rec[:k] if r in rel_set})
    return hits / k


def recall_at_k(recommended: Optional[Sequence[Any]], relevant: Optional[Iterable[Any]], k: int) -> Optional[float]:
    """Relevant items found in the top-k divided by all relevant items. None if no relevant set."""
    rec, rel = _ids(recommended), _ids(relevant)
    if rec is None or not rel or k is None or k <= 0:
        return None
    rel_set = set(rel)
    return len({r for r in rec[:k] if r in rel_set}) / len(rel_set)


def coverage(recommendation_lists: Optional[Iterable[Sequence[Any]]], catalogue: Optional[Iterable[Any]]) -> Optional[float]:
    """Share of the catalogue recommended at least once. None when the catalogue is unknown/empty."""
    cat = _ids(catalogue)
    if not cat or recommendation_lists is None:
        return None
    cat_set = set(cat)
    seen: Set[str] = set()
    for lst in recommendation_lists:
        seen.update(_ids(lst) or [])
    return len(seen & cat_set) / len(cat_set)


def duplicate_rate(items: Optional[Sequence[Any]]) -> Optional[float]:
    """Fraction of items that repeat an earlier id (or, for dicts, an earlier title+provider)."""
    if not items:
        return None
    seen_ids: Set[str] = set()
    seen_tp: Set[tuple] = set()
    dups = 0
    for it in items:
        if isinstance(it, Mapping):
            oid = str(it.get("opportunity_id"))
            tp = None
            if it.get("title") and it.get("provider"):
                tp = (" ".join(str(it["title"]).lower().split()), " ".join(str(it["provider"]).lower().split()))
        else:
            oid, tp = str(it), None
        if oid in seen_ids or (tp is not None and tp in seen_tp):
            dups += 1
        seen_ids.add(oid)
        if tp is not None:
            seen_tp.add(tp)
    return dups / len(items)


def eligibility_accuracy(cases: Optional[Sequence[Mapping[str, Any]]]) -> Optional[float]:
    """Accuracy over labelled cases.

    Each case needs an ``expected`` status plus either ``predicted`` or both ``student`` and
    ``opportunity`` dicts (assessed with the engine's own assessor). Unlabelled cases are
    skipped; returns None if no case is labelled.
    """
    from ..eligibility import assess
    from ..preprocessing import prepare_opportunity, prepare_student

    total = correct = 0
    for c in cases or []:
        expected = c.get("expected")
        if expected is None:
            continue
        predicted = c.get("predicted")
        if predicted is None:
            if "student" not in c or "opportunity" not in c:
                continue
            predicted = assess(prepare_student(c["student"]), prepare_opportunity(c["opportunity"])).status
        total += 1
        correct += 1 if predicted == expected else 0
    return correct / total if total else None
