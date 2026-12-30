"""Degree level normalisation."""
from __future__ import annotations

from typing import Any, Optional

from .text import normalize_text

_BACHELORS = {"bachelors", "bachelor", "bs", "bsc", "ba", "bba", "be", "beng", "btech", "bcom",
              "undergraduate", "undergrad", "bs hons", "bsc hons", "bachelors degree", "bachelor degree"}
_MASTERS = {"masters", "master", "ms", "msc", "ma", "mba", "mcs", "meng", "mtech", "mphil", "postgraduate",
            "graduate", "masters degree", "master degree"}
_ASSOCIATE = {"associate", "associates", "associate degree", "associates degree", "adp", "ads",
              "diploma", "dae", "associate degree program"}
_OTHER_KNOWN = {"phd", "doctorate", "doctoral", "dphil", "postdoc", "doctor of philosophy", "other"}


def recognize_degree_level(value: Any) -> Optional[str]:
    """Return a canonical level or ``None`` when the text is not recognised at all."""
    s = normalize_text(value)
    if not s:
        return None
    if s in _BACHELORS:
        return "bachelors"
    if s in _MASTERS:
        return "masters"
    if s in _ASSOCIATE:
        return "associate"
    if s in _OTHER_KNOWN:
        return "other"
    first = s.split(" ", 1)[0]
    if first.startswith("bachelor"):
        return "bachelors"
    if first.startswith("master"):
        return "masters"
    if first.startswith(("associate", "diploma")):
        return "associate"
    if first.startswith("doctor"):
        return "other"
    return None


def normalize_degree_level(value: Any) -> Optional[str]:
    """bachelors | masters | associate | other (None for empty input).

    MPhil is treated as masters level; PhD/doctorate and anything unknown map to ``other``.
    """
    if value is None or not normalize_text(value):
        return None
    return recognize_degree_level(value) or "other"
