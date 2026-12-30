import math

import pytest

from ai_engine.exceptions import ConfigError
from ai_engine.matching import (
    match_academic, match_category, match_interests, match_level_semester, match_skills,
    opportunity_similarity,
)
from ai_engine.preprocessing import prepare_opportunity, prepare_student
from ai_engine.scoring import COMPONENTS, ScoringConfig, combine, score_opportunity
from ai_engine.tests.factories import opp, student

CFG = ScoringConfig()


def P(s=None, **o):
    return prepare_student(s or student()), prepare_opportunity(opp(**o))


# ---- skills
def test_skill_weighted_overlap_hand_computed():
    s, o = P(student(skills=["Python", "Docker", "Java"]), required_skills=["python", "sql"],
             preferred_skills=["docker"])
    m = match_skills(s, o, CFG)
    assert m.score == pytest.approx((1.0 + 0.5) / (2 * 1.0 + 0.5))
    assert m.matched_required == ["python"] and m.matched_preferred == ["docker"] and not m.used_fallback


def test_skill_alias_matching():
    s, o = P(student(skills=["ML"]), required_skills=["Machine Learning"])
    assert match_skills(s, o, CFG).score == 1.0


def test_skill_no_overlap_and_no_student_skills():
    s, o = P(student(skills=["go"]), required_skills=["python"])
    assert match_skills(s, o, CFG).score == 0.0
    s, o = P(student(), required_skills=["python"])
    assert match_skills(s, o, CFG).score == 0.0


def test_skill_fallback_uses_text_with_lower_confidence():
    s, o = P(student(skills=["python", "sql"]), title="Python workshop", description="learn python and data")
    m = match_skills(s, o, CFG)
    assert m.used_fallback and m.matched_fallback == ["python"]
    assert m.score == pytest.approx((1 / 2) * 0.7)


def test_skill_fallback_zero_when_nothing_found():
    s, o = P(student(skills=["python"]), title="Debate club")
    assert match_skills(s, o, CFG).score == 0.0


# ---- interests
def test_interest_title_vs_description_vs_none():
    sp = prepare_student(student(interests=["robotics"]))
    assert match_interests(sp, prepare_opportunity(opp(title="Robotics camp")), CFG) == (1.0, ["robotics"])
    assert match_interests(sp, prepare_opportunity(opp(description="about robotics")), CFG)[0] == 0.85
    assert match_interests(sp, prepare_opportunity(opp(title="Cooking")), CFG) == (0.0, [])


def test_interest_saturation_and_academic_preferences():
    sp = prepare_student(student(interests=["a1x", "b2y"], academic_preferences=["c3z", "d4w"]))
    score, matched = match_interests(sp, prepare_opportunity(opp(title="a1x b2y")), CFG)
    assert matched == ["a1x", "b2y"] and score == pytest.approx(2 / 3)
    assert match_interests(sp, prepare_opportunity(opp(title="a1x b2y c3z d4w")), CFG)[0] == 1.0


def test_interest_partial_token_overlap():
    sp = prepare_student(student(interests=["applied data science"]))
    score, matched = match_interests(sp, prepare_opportunity(opp(title="Data science bootcamp")), CFG)
    assert matched == ["applied data science"] and score == pytest.approx(0.7 * 2 / 3)


def test_interest_alias_and_plural():
    sp = prepare_student(student(interests=["AI"]))
    assert match_interests(sp, prepare_opportunity(opp(description="a course on artificial intelligence")), CFG)[0] == 0.85
    sp = prepare_student(student(interests=["robot"]))
    assert match_interests(sp, prepare_opportunity(opp(title="Robots in action")), CFG)[0] == 1.0


def test_interest_matches_category_text():
    sp = prepare_student(student(interests=["scholarship"]))
    assert match_interests(sp, prepare_opportunity(opp(category="scholarship")), CFG)[0] == 0.85


# ---- academic
def test_academic_programme_department_open_restricted():
    s = student(department_id="cs", programme_id="bscs")
    assert match_academic(*P(s, eligible_programme_ids=["bscs"])).score == 1.0
    m = match_academic(*P(s, eligible_department_ids=["cs"]))
    assert m.score == 0.8 and m.department and not m.programme
    m = match_academic(*P(s))
    assert m.score == 0.5 and m.open_to_all and not m.department
    assert match_academic(*P(s, eligible_department_ids=["bba"])).score == 0.0


def test_academic_open_to_all_is_neutral_not_penalty():
    # student with no academic info vs student with info: both neutral on an open opportunity
    assert match_academic(*P(student())).score == 0.5
    assert match_academic(*P(student(department_id="x"))).score == 0.5


def test_academic_field_name_partial_credit():
    s = student(department_name="Computer Science", department_id="cs")
    m = match_academic(*P(s, title="Computer science olympiad"))
    assert m.field_overlap == 1.0 and m.score == pytest.approx(0.75)
    m = match_academic(*P(s, eligible_department_ids=["bba"], title="Computer science olympiad"))
    assert m.score == pytest.approx(0.6)  # restricted + mismatch: only partial text credit


def test_academic_unknown_student_on_restricted():
    assert match_academic(*P(student(), eligible_department_ids=["cs"])).score == 0.25


# ---- level / category
def test_level_semester_scores():
    full = match_level_semester(*P(student(degree_level="BS", semester=5),
                                   eligible_degree_levels=["bachelors"], eligible_semesters=[5]))
    assert full.score == 1.0
    unknown = match_level_semester(*P(student(), eligible_degree_levels=["bachelors"], eligible_semesters=[5]))
    assert unknown.score == pytest.approx(0.4)
    bad = match_level_semester(*P(student(degree_level="MS", semester=1),
                                  eligible_degree_levels=["bachelors"], eligible_semesters=[5]))
    assert bad.score == 0.0
    assert match_level_semester(*P(student())).score == pytest.approx(0.6)


def test_category_scores():
    assert match_category(*P(student(preferred_categories=["Internship"]), category="internship")).score == 1.0
    assert match_category(*P(student(preferred_categories=["internship"]), category="course")).score == 0.0
    assert match_category(*P(student(), category="course")).score == 0.5


# ---- similarity
def test_similarity_identical_and_unrelated():
    a = prepare_opportunity(opp("a", title="Python data course", category="course", required_skills=["python"]))
    b = prepare_opportunity(opp("b", title="Python data course", category="course", required_skills=["python"]))
    c = prepare_opportunity(opp("c", title="Football trials", category="sports"))
    assert opportunity_similarity(a, b) == 1.0
    assert opportunity_similarity(a, c) == 0.0
    assert 0 < opportunity_similarity(a, prepare_opportunity(opp("d", title="Python web course", category="course"))) < 1


# ---- config & scorer
def test_default_weights():
    assert CFG.weights == {"skills": .30, "interests": .25, "academic": .20, "level_semester": .10,
                           "category": .10, "career": .05}
    assert math.isclose(sum(CFG.weights.values()), 1.0)


def test_weights_auto_normalised():
    c = ScoringConfig(skills=3, interests=3, academic=2, level_semester=1, category=1, career=0)
    assert math.isclose(sum(c.weights.values()), 1.0)
    assert c.skills == pytest.approx(0.3) and c.career == 0


def test_weights_strict_mode_raises():
    with pytest.raises(ConfigError):
        ScoringConfig(skills=0.5, auto_normalize=False)
    ScoringConfig(auto_normalize=False)  # defaults sum to 1


@pytest.mark.parametrize("kw", [{"skills": -1}, {"skills": float("nan")}, {"skills": "x"},
                                {"skills": 0, "interests": 0, "academic": 0, "level_semester": 0,
                                 "category": 0, "career": 0}, {"fallback_skill_confidence": 2}])
def test_invalid_config(kw):
    with pytest.raises(ConfigError):
        ScoringConfig(**kw)


def test_from_dict():
    assert ScoringConfig.from_dict({"skills": 1, "interests": 0, "academic": 0, "level_semester": 0,
                                    "category": 0, "career": 0}).skills == 1.0
    with pytest.raises(ConfigError):
        ScoringConfig.from_dict({"bogus": 1})


def test_combine_clamps_and_rounds():
    score, bd = combine({n: 5.0 for n in COMPONENTS}, CFG)
    assert score == 100.0 and set(bd) == set(COMPONENTS)
    score, _ = combine({n: -1 for n in COMPONENTS}, CFG)
    assert score == 0.0
    score, bd = combine({"skills": 1 / 3}, CFG)
    assert score == 10.0 and bd["skills"]["contribution"] == 10.0


def test_score_opportunity_hand_computed():
    s = prepare_student(student(skills=["python"], interests=["robotics"], department_id="cs",
                                preferred_categories=["internship"], career_goals=["robotics engineer"],
                                degree_level="BS", semester=5))
    o = prepare_opportunity(opp(title="Robotics internship", category="internship", required_skills=["python"],
                                eligible_department_ids=["cs"], eligible_degree_levels=["bachelors"],
                                eligible_semesters=[5]))
    r = score_opportunity(s, o, CFG)
    # skills 1.0, interests 1.0 (title), academic 0.8, level 1.0, category 1.0, career: 'robotics engineer'
    # -> 1 of 2 content tokens (0.5 >= 0.5) -> 0.7*0.5 = 0.35 ... but phrase 'robotics' is not in title phrase, partial applies
    expected = 30 + 25 + 0.8 * 20 + 10 + 10 + 0.05 * 100 * 0.35
    assert r.score == pytest.approx(round(expected, 2))
    assert 0 <= r.score <= 100


def test_scores_always_within_bounds():
    s = prepare_student(student(skills=["a"] * 3 + ["b"], interests=["x", "y"], preferred_categories=["c"]))
    for i in range(20):
        o = prepare_opportunity(opp(f"o{i}", title="a b x y c", required_skills=["a", "b"], category="c"))
        assert 0 <= score_opportunity(s, o, CFG).score <= 100
