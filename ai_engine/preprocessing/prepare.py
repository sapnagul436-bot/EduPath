"""Validation + normalisation of raw dicts into immutable prepared records."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, FrozenSet, List, Mapping, Optional, Tuple

from pydantic import ValidationError as PydanticValidationError

from ..exceptions import ValidationError
from .degree import normalize_degree_level, recognize_degree_level
from .schemas import OpportunityInput, StudentInput
from .text import (
    ACADEMIC_STOPWORDS,
    content_tokens,
    is_content,
    match_tokens,
    normalize_id,
    normalize_slug,
    normalize_term,
    normalize_text,
)


@dataclass(frozen=True)
class Term:
    """A normalised skill/interest/goal term prepared for matching."""

    display: str
    phrase: str  # " tok tok " (padded for word-boundary containment checks)
    content: Tuple[str, ...]


def make_term(raw: Any) -> Optional[Term]:
    display = normalize_term(raw)
    if not display:
        return None
    toks = match_tokens(display)
    if not toks:
        return None
    return Term(display, " " + " ".join(toks) + " ", tuple(t for t in toks if is_content(t)))


def make_terms(values: Any) -> Tuple[Term, ...]:
    out: List[Term] = []
    seen = set()
    for v in values or []:
        t = make_term(v)
        if t and t.phrase not in seen:
            seen.add(t.phrase)
            out.append(t)
    return tuple(out)


@dataclass(frozen=True)
class PreparedStudent:
    student_id: str
    university_id: Optional[str]
    campus_id: Optional[str]
    department_id: Optional[str]
    programme_id: Optional[str]
    department_name: str
    programme_name: str
    degree_level: Optional[str]  # None when missing or unrecognised
    semester: Optional[int]
    academic_year: Optional[int]
    skills: Tuple[Term, ...]
    interests: Tuple[Term, ...]  # interests + academic_preferences
    career_goals: Tuple[Term, ...]
    cgpa: Optional[float]
    preferred_categories: FrozenSet[str]
    preferred_location: Optional[str]
    preferred_language: str
    field_names: Tuple[Tuple[str, Tuple[str, ...], str], ...]  # (display, content tokens, phrase)
    raw: Mapping[str, Any] = field(default_factory=dict, compare=False)


@dataclass(frozen=True)
class PreparedOpportunity:
    opportunity_id: str
    id_key: str
    title: str
    description: str
    summary: str
    category: Optional[str]
    provider: str
    dup_key: Optional[Tuple[str, str]]  # (normalised title, normalised provider) or None
    required_skills: Tuple[Term, ...]
    preferred_skills: Tuple[Term, ...]
    university_ids: FrozenSet[str]
    campus_ids: FrozenSet[str]
    department_ids: FrozenSet[str]
    programme_ids: FrozenSet[str]
    degree_levels: FrozenSet[str]
    semesters: FrozenSet[int]
    min_cgpa: Optional[float]
    max_cgpa: Optional[float]
    eligibility_criteria: str
    location: str
    location_type: str
    deadline: Optional[date]
    start_date: Optional[date]
    published_at: Optional[date]
    publication_status: str
    verification_status: str
    lifecycle_status: str
    keywords: Tuple[str, ...]
    text_phrase: str  # padded match-form of title+summary+description+keywords+category+skills
    title_phrase: str
    token_set: FrozenSet[str]  # all match tokens of the above
    sim_tokens: FrozenSet[str]  # content tokens of title+description+summary+keywords
    skill_phrases: FrozenSet[str]
    raw: Mapping[str, Any] = field(default_factory=dict, compare=False)

    @property
    def open_to_all_departments(self) -> bool:
        return not self.department_ids and not self.programme_ids

    @property
    def has_structured_restrictions(self) -> bool:
        return bool(
            self.university_ids or self.campus_ids or self.department_ids or self.programme_ids
            or self.degree_levels or self.semesters or self.min_cgpa is not None or self.max_cgpa is not None
        )


def _errors(exc: PydanticValidationError) -> List[Dict[str, str]]:
    out = []
    for e in exc.errors():
        loc = ".".join(str(p) for p in e.get("loc", ()))
        msg = e.get("msg", "invalid value")
        if msg.startswith("Value error, "):
            msg = msg[len("Value error, "):]
        out.append({"field": loc, "message": msg})
    return out


def validate_student(data: Any) -> StudentInput:
    if isinstance(data, StudentInput):
        return data
    if not isinstance(data, Mapping):
        raise ValidationError("student must be a mapping/dict", entity="student")
    try:
        return StudentInput.model_validate(dict(data))
    except PydanticValidationError as exc:
        raise ValidationError(_errors(exc), entity="student") from None


def validate_opportunity(data: Any) -> OpportunityInput:
    if isinstance(data, OpportunityInput):
        return data
    if not isinstance(data, Mapping):
        raise ValidationError("opportunity must be a mapping/dict", entity="opportunity")
    try:
        return OpportunityInput.model_validate(dict(data))
    except PydanticValidationError as exc:
        raise ValidationError(_errors(exc), entity="opportunity") from None


def _id_set(values) -> FrozenSet[str]:
    return frozenset(x for x in (normalize_id(v) for v in values) if x)


def prepare_student(data: Any) -> PreparedStudent:
    s = validate_student(data)
    dept_name = normalize_text(s.department_name)
    prog_name = normalize_text(s.programme_name)
    fields = []
    for name in (dept_name, prog_name):
        if name:
            toks = tuple(content_tokens(name, ACADEMIC_STOPWORDS))
            if toks:
                fields.append((name, toks, " " + " ".join(t for t in match_tokens(name) if t not in ACADEMIC_STOPWORDS) + " "))
    return PreparedStudent(
        student_id=s.student_id,
        university_id=normalize_id(s.university_id),
        campus_id=normalize_id(s.campus_id),
        department_id=normalize_id(s.department_id),
        programme_id=normalize_id(s.programme_id),
        department_name=dept_name,
        programme_name=prog_name,
        degree_level=recognize_degree_level(s.degree_level),
        semester=s.semester,
        academic_year=s.academic_year,
        skills=make_terms(s.skills),
        interests=make_terms(list(s.interests) + list(s.academic_preferences)),
        career_goals=make_terms(s.career_goals),
        cgpa=s.cgpa,
        preferred_categories=frozenset(c for c in (normalize_slug(x) for x in s.preferred_categories) if c),
        preferred_location=normalize_text(s.preferred_location) or None,
        preferred_language=s.preferred_language,
        field_names=tuple(fields),
        raw=data if isinstance(data, Mapping) else {},
    )


def prepare_opportunity(data: Any) -> PreparedOpportunity:
    o = validate_opportunity(data)
    req = make_terms(o.required_skills)
    pref = make_terms(o.preferred_skills)
    category = normalize_slug(o.category)
    kw = tuple(k for k in (normalize_term(x) for x in o.keywords) if k)
    skill_text = " ".join(t.display for t in req + pref)
    desc_toks = match_tokens(o.description or "")
    sum_toks = match_tokens(o.summary or "")
    title_toks = match_tokens(o.title)
    kw_toks = match_tokens(" ".join(kw))
    other_toks = match_tokens(" ".join([(category or "").replace("-", " "), skill_text]))
    toks = title_toks + sum_toks + desc_toks + kw_toks + other_toks
    prov = normalize_text(o.provider)
    title_norm = normalize_text(o.title)
    sim = frozenset(t for t in title_toks + desc_toks + sum_toks + kw_toks if is_content(t))
    levels = frozenset(lv for lv in (normalize_degree_level(x) for x in o.eligible_degree_levels) if lv)
    lifecycle = normalize_text(o.status or o.lifecycle_status)
    pid = o.opportunity_id
    return PreparedOpportunity(
        opportunity_id=pid,
        id_key=pid.lower(),
        title=o.title,
        description=o.description or "",
        summary=o.summary or "",
        category=category,
        provider=o.provider or "",
        dup_key=(title_norm, prov) if title_norm and prov else None,
        required_skills=req,
        preferred_skills=pref,
        university_ids=_id_set(o.eligible_university_ids),
        campus_ids=_id_set(o.eligible_campus_ids),
        department_ids=_id_set(o.eligible_department_ids),
        programme_ids=_id_set(o.eligible_programme_ids),
        degree_levels=levels,
        semesters=frozenset(o.eligible_semesters),
        min_cgpa=o.min_cgpa,
        max_cgpa=o.max_cgpa,
        eligibility_criteria=(o.eligibility_criteria or "").strip(),
        location=o.location or "",
        location_type=normalize_text(o.location_type),
        deadline=o.deadline,
        start_date=o.start_date,
        published_at=o.published_at or o.created_at,
        publication_status=normalize_text(o.publication_status),
        verification_status=normalize_text(o.verification_status),
        lifecycle_status=lifecycle,
        keywords=kw,
        text_phrase=" " + " ".join(toks) + " ",
        title_phrase=" " + " ".join(title_toks) + " ",
        token_set=frozenset(toks),
        sim_tokens=sim,
        skill_phrases=frozenset(t.phrase for t in req + pref),
        raw=data if isinstance(data, Mapping) else {},
    )
