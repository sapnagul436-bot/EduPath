"""Ranking and de-duplication."""
from __future__ import annotations

from datetime import date
from typing import Callable, List, Sequence, Tuple, TypeVar

T = TypeVar("T")

ELIGIBILITY_ORDER = {"Eligible": 0, "Possibly Eligible": 1, "Eligibility Unknown": 2, "Not Eligible": 3}


def sort_key(score: float, status: str, deadline, opp_id: str):
    """score desc, eligible first, earlier deadline first (None last), then id."""
    return (-score, ELIGIBILITY_ORDER.get(status, 9),
            deadline.toordinal() if isinstance(deadline, date) else date.max.toordinal(), opp_id)


def rank(items: Sequence[T], key: Callable[[T], tuple], id_key: Callable[[T], str],
         dup_key: Callable[[T], object], top_k=None) -> Tuple[List[T], int]:
    """Sort, drop duplicates (same id or same normalised title+provider; best-ranked kept).

    Returns (ranked items limited to top_k, number of duplicates removed).
    """
    ordered = sorted(items, key=key)
    seen_ids, seen_dups = set(), set()
    out: List[T] = []
    dups = 0
    for it in ordered:
        i, d = id_key(it), dup_key(it)
        if i in seen_ids or (d is not None and d in seen_dups):
            dups += 1
            continue
        seen_ids.add(i)
        if d is not None:
            seen_dups.add(d)
        out.append(it)
    if top_k is not None:
        out = out[:top_k]
    return out, dups
