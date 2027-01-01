import pytest

from ai_engine.eligibility import ELIGIBLE, NOT_ELIGIBLE, POSSIBLY_ELIGIBLE, UNKNOWN, assess
from ai_engine.preprocessing import prepare_opportunity, prepare_student
from ai_engine.tests.factories import opp, student


def run(s, o):
    return assess(prepare_student(s), prepare_opportunity(o))


def test_open_to_all_no_restrictions():
    r = run(student(), opp())
    assert r.status == ELIGIBLE and not r.missing_info and not r.failed_checks


def test_free_text_only_is_unknown():
    r = run(student(), opp(eligibility_criteria="Must have 2 years experience"))
    assert r.status == UNKNOWN
    assert "manual check recommended" in r.reasons[0]


def test_free_text_ignored_when_structured_present():
    r = run(student(university_id="u1"), opp(eligible_university_ids=["u1"], eligibility_criteria="see site"))
    assert r.status == ELIGIBLE


def test_same_university_and_different_university():
    o = opp(eligible_university_ids=["u1"])
    assert run(student(university_id="u1"), o).status == ELIGIBLE
    r = run(student(university_id="u2"), o)
    assert r.status == NOT_ELIGIBLE and r.failed_checks[0].startswith("university")


def test_ids_case_and_type_insensitive():
    assert run(student(university_id=7), opp(eligible_university_ids=["7"])).status == ELIGIBLE
    assert run(student(university_id="ABC"), opp(eligible_university_ids=["abc"])).status == ELIGIBLE


def test_all_university_opportunity():
    assert run(student(university_id="anything"), opp(eligible_university_ids=[])).status == ELIGIBLE


def test_same_department_vs_different_department():
    o = opp(eligible_department_ids=["cs", "se"])
    assert run(student(department_id="cs"), o).status == ELIGIBLE
    assert run(student(department_id="bba"), o).status == NOT_ELIGIBLE


def test_same_programme_vs_different_programme():
    o = opp(eligible_programme_ids=["bscs"])
    assert run(student(programme_id="bscs"), o).status == ELIGIBLE
    assert run(student(programme_id="bba"), o).status == NOT_ELIGIBLE


def test_campus_check():
    o = opp(eligible_campus_ids=["c1"])
    assert run(student(campus_id="c1"), o).status == ELIGIBLE
    assert run(student(campus_id="c2"), o).status == NOT_ELIGIBLE


def test_missing_student_value_is_missing_info_not_failure():
    r = run(student(), opp(eligible_department_ids=["cs"]))
    assert r.status == POSSIBLY_ELIGIBLE and r.missing_info == ["department_id"] and not r.failed_checks


def test_failure_beats_missing():
    r = run(student(university_id="u2"), opp(eligible_university_ids=["u1"], eligible_department_ids=["cs"]))
    assert r.status == NOT_ELIGIBLE and r.missing_info == ["department_id"]


def test_degree_level():
    o = opp(eligible_degree_levels=["Bachelor's"])
    assert run(student(degree_level="BS"), o).status == ELIGIBLE
    assert run(student(degree_level="MS"), o).status == NOT_ELIGIBLE
    assert run(student(), o).status == POSSIBLY_ELIGIBLE


def test_semester_or_year():
    o = opp(eligible_semesters=[5, 6])
    assert run(student(semester=5), o).status == ELIGIBLE
    assert run(student(academic_year=6), o).status == ELIGIBLE
    assert run(student(semester=2), o).status == NOT_ELIGIBLE
    assert run(student(), o).status == POSSIBLY_ELIGIBLE


def test_cgpa_below_min():
    r = run(student(cgpa=2.5), opp(min_cgpa=3.0))
    assert r.status == NOT_ELIGIBLE and "cgpa" in r.failed_checks[0] and "below" in r.failed_checks[0]


def test_cgpa_above_max():
    r = run(student(cgpa=3.9), opp(max_cgpa=3.0))
    assert r.status == NOT_ELIGIBLE and "above" in r.failed_checks[0]


def test_cgpa_within_range_and_boundary():
    assert run(student(cgpa=3.0), opp(min_cgpa=3.0, max_cgpa=3.5)).status == ELIGIBLE
    assert run(student(cgpa=3.5), opp(min_cgpa=3.0, max_cgpa=3.5)).status == ELIGIBLE


def test_missing_student_cgpa_is_possibly_eligible():
    r = run(student(), opp(min_cgpa=3.0))
    assert r.status == POSSIBLY_ELIGIBLE and r.missing_info == ["cgpa"]


def test_no_cgpa_requirement_ignores_student_cgpa():
    assert run(student(cgpa=1.0), opp()).status == ELIGIBLE


def test_all_checks_verified():
    s = student(university_id="u1", campus_id="c1", department_id="d1", programme_id="p1",
                degree_level="MS", semester=3, cgpa=3.4)
    o = opp(eligible_university_ids=["u1"], eligible_campus_ids=["c1"], eligible_department_ids=["d1"],
            eligible_programme_ids=["p1"], eligible_degree_levels=["masters"], eligible_semesters=[3],
            min_cgpa=3.0)
    r = run(s, o)
    assert r.status == ELIGIBLE and len(r.reasons) == 7


def test_to_dict():
    assert set(run(student(), opp()).to_dict()) == {"status", "reasons", "missing_info", "failed_checks", "checks"}


# ---- structured checks (one entry per restriction, used by the opportunity page) ---------------------------------
def _by(checks):
    return {c["criterion"]: c["result"] for c in checks}


def test_checks_report_met_not_met_and_unknown_per_criterion():
    r = run(student(semester=5, cgpa=None), opp(eligible_semesters=[7, 8], min_cgpa=3.0))
    assert _by(r.checks) == {"semester": "not_met", "cgpa": "unknown"}
    assert r.status == NOT_ELIGIBLE


def test_checks_are_empty_for_an_open_opportunity():
    assert run(student(), opp()).checks == []
