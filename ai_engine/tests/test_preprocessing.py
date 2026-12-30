import pytest

from ai_engine.exceptions import ValidationError
from ai_engine.preprocessing import (
    OpportunityInput, StudentInput, match_tokens, normalize_degree_level, normalize_term, normalize_text,
    prepare_opportunity, prepare_student,
)
from ai_engine.tests.factories import opp, student


def test_normalize_text_basics():
    assert normalize_text("  Machine   Learning \n") == "machine learning"
    assert normalize_text(None) == ""
    assert normalize_text("Node.js & C++") == "nodejs and c++"


@pytest.mark.parametrize("raw,expected", [
    ("ML", "machine learning"), ("AI", "artificial intelligence"), (" Machine-Learning ", "machine learning"),
    ("NLP", "natural language processing"), ("Python", "python"),
])
def test_aliases(raw, expected):
    assert normalize_term(raw) == expected


def test_alias_expansion_in_text_tokens():
    assert match_tokens("Intro to AI") == ["intro", "to", "artificial", "intelligence"]
    assert match_tokens("Artificial Intelligence (AI)") == ["artificial", "intelligence"]


@pytest.mark.parametrize("raw,expected", [
    ("Bachelor's", "bachelors"), ("BS", "bachelors"), ("BSc", "bachelors"), ("bachelors", "bachelors"),
    ("B.Sc", "bachelors"), ("Master's", "masters"), ("MS", "masters"), ("MPhil", "masters"),
    ("PhD", "other"), ("Diploma", "associate"), ("Associate Degree", "associate"), ("whatever", "other"),
    (None, None), ("", None),
])
def test_degree_levels(raw, expected):
    assert normalize_degree_level(raw) == expected


def test_empty_student_is_valid():
    p = prepare_student({"student_id": "x"})
    assert p.student_id == "x" and p.skills == () and p.cgpa is None and p.preferred_language == "en"


def test_extra_keys_ignored_and_ids_coerced():
    s = StudentInput.model_validate({"student_id": 5, "university_id": 3, "junk": 1})
    assert s.student_id == "5" and s.university_id == "3"
    o = OpportunityInput.model_validate({"opportunity_id": 1, "title": "T", "whatever": 2})
    assert o.opportunity_id == "1"


@pytest.mark.parametrize("payload,field", [
    ({}, "student_id"), ({"student_id": "a", "cgpa": 5}, "cgpa"), ({"student_id": "a", "cgpa": "abc"}, "cgpa"),
    ({"student_id": "a", "semester": "x"}, "semester"), ({"student_id": "a", "skills": {"a": 1}}, "skills"),
])
def test_invalid_student(payload, field):
    with pytest.raises(ValidationError) as ei:
        prepare_student(payload)
    assert field in ei.value.fields


def test_student_not_a_dict():
    with pytest.raises(ValidationError):
        prepare_student("nope")


@pytest.mark.parametrize("payload,field", [
    ({"title": "T"}, "opportunity_id"), ({"opportunity_id": "1"}, "title"),
    ({"opportunity_id": "1", "title": "T", "deadline": "not-a-date"}, "deadline"),
    ({"opportunity_id": "1", "title": "T", "min_cgpa": 3.5, "max_cgpa": 2.0}, ""),
    ({"opportunity_id": "1", "title": "T", "eligible_semesters": ["x"]}, "eligible_semesters"),
])
def test_invalid_opportunity(payload, field):
    with pytest.raises(ValidationError) as ei:
        prepare_opportunity(payload)
    assert any(field in f for f in ei.value.fields)


def test_deadline_parsing_variants():
    from datetime import date, datetime
    assert prepare_opportunity(opp(deadline="2027-01-05")).deadline == date(2027, 1, 5)
    assert prepare_opportunity(opp(deadline="2027-01-05T10:00:00Z")).deadline == date(2027, 1, 5)
    assert prepare_opportunity(opp(deadline=datetime(2027, 1, 5, 8))).deadline == date(2027, 1, 5)
    assert prepare_opportunity(opp(deadline=None)).deadline is None
    assert prepare_opportunity(opp(deadline="")).deadline is None


def test_normalised_fields():
    p = prepare_opportunity(opp(category="Online Course", required_skills=["ML", "ml", " Python "],
                                eligible_degree_levels=["BS", "Masters"], eligible_university_ids=[" U1 "]))
    assert p.category == "online-course"
    assert [t.display for t in p.required_skills] == ["machine learning", "python"]
    assert p.degree_levels == frozenset({"bachelors", "masters"})
    assert p.university_ids == frozenset({"u1"})


def test_student_unrecognised_degree_is_missing_not_other():
    assert prepare_student(student(degree_level="xyzzy")).degree_level is None
    assert prepare_student(student(degree_level="PhD")).degree_level == "other"
