import time

import pytest

from ai_engine import RecommendationEngine, ScoringConfig, recommend
from ai_engine.exceptions import ValidationError
from ai_engine.tests.factories import TODAY, ids, opp, student

REC_KEYS = {"opportunity_id", "relevance_score", "rank", "eligibility_status", "eligibility_reasons",
            "missing_info", "matching_skills", "matching_interests", "matching_department",
            "matching_programme", "score_breakdown", "explanation",
            "eligibility_checks", "profile_coverage", "profile_gaps"}


def test_output_shape(engine):
    res = engine.recommend(student(skills=["python"]), [opp("a", required_skills=["python"])])
    assert {"student_id", "generated_at", "total_candidates", "total_excluded", "recommendations",
            "excluded_reasons"} <= set(res)
    assert res["student_id"] == "s1" and res["total_candidates"] == 1 and res["total_excluded"] == 0
    assert set(res["recommendations"][0]) == REC_KEYS
    assert res["recommendations"][0]["rank"] == 1
    assert res["recommendations"][0]["matching_skills"] == ["python"]


def test_module_level_recommend():
    res = recommend(student(), [opp("a")], today=TODAY, top_k=5)
    assert ids(res) == ["a"]


def test_same_vs_different_department_and_programme(engine):
    s = student(department_id="cs", programme_id="bscs")
    opps = [opp("prog", eligible_programme_ids=["bscs"]), opp("dept", eligible_department_ids=["cs"]),
            opp("other", eligible_department_ids=["bba"]), opp("open")]
    res = engine.recommend(s, opps)
    assert ids(res) == ["prog", "dept", "open"]
    by = {r["opportunity_id"]: r for r in res["recommendations"]}
    assert by["prog"]["matching_programme"] and not by["prog"]["matching_department"]
    assert by["dept"]["matching_department"] and not by["dept"]["matching_programme"]
    assert not by["open"]["matching_department"]
    assert res["excluded_reasons"] == {"not_eligible": 1} and res["total_excluded"] == 1


def test_different_university_excluded_unless_include_ineligible(engine):
    s = student(university_id="u2")
    o = [opp("a", eligible_university_ids=["u1"]), opp("b", eligible_university_ids=[]),
         opp("c", eligible_university_ids=["u2"])]
    assert set(ids(engine.recommend(s, o))) == {"b", "c"}
    res = engine.recommend(s, o, include_ineligible=True)
    assert set(ids(res)) == {"a", "b", "c"}
    assert [r for r in res["recommendations"] if r["opportunity_id"] == "a"][0]["eligibility_status"] == "Not Eligible"
    assert ids(res)[-1] == "a"  # ties on score: eligible-first


def test_all_discipline_opportunity_recommended_to_anyone(engine):
    res = engine.recommend(student(department_id="law"), [opp("a", title="Open hackathon")])
    assert ids(res) == ["a"]


def test_skill_and_interest_matches_raise_score(engine):
    s = student(skills=["python"], interests=["robotics"])
    o = [opp("match", title="Robotics with Python", required_skills=["python"]), opp("none", title="Cooking class")]
    res = engine.recommend(s, o)
    assert ids(res) == ["match", "none"]
    top = res["recommendations"][0]
    assert top["matching_skills"] == ["python"] and top["matching_interests"] == ["robotics"]
    assert top["relevance_score"] > res["recommendations"][1]["relevance_score"]
    assert "python" in top["explanation"] and "robotics" in top["explanation"]


def test_cgpa_cases(engine):
    o = [opp("minreq", min_cgpa=3.0), opp("maxreq", max_cgpa=2.5), opp("free")]
    r = engine.recommend(student(cgpa=2.0), o)
    assert set(ids(r)) == {"maxreq", "free"}
    r = engine.recommend(student(cgpa=3.8), o)
    assert set(ids(r)) == {"minreq", "free"}
    r = engine.recommend(student(), o)  # missing cgpa => possibly eligible, not excluded
    by = {x["opportunity_id"]: x for x in r["recommendations"]}
    assert set(by) == {"minreq", "maxreq", "free"}
    assert by["minreq"]["eligibility_status"] == "Possibly Eligible" and by["minreq"]["missing_info"] == ["cgpa"]
    assert by["free"]["eligibility_status"] == "Eligible"
    assert "cgpa" in by["minreq"]["explanation"]


def test_missing_eligibility_info_and_free_text(engine):
    r = engine.recommend(student(), [opp("a", eligible_department_ids=["cs"]),
                                     opp("b", eligibility_criteria="Letter of recommendation needed")])
    by = {x["opportunity_id"]: x["eligibility_status"] for x in r["recommendations"]}
    assert by == {"a": "Possibly Eligible", "b": "Eligibility Unknown"}


@pytest.mark.parametrize("kw,reason", [
    ({"deadline": "2026-12-19"}, "expired"),
    ({"status": "expired"}, "expired"),
    ({"status": "archived"}, "archived"),
    ({"lifecycle_status": "Archived"}, "archived"),
    ({"verification_status": "pending"}, "unverified"),
    ({"verification_status": None}, "unverified"),
    ({"publication_status": "draft"}, "unpublished"),
    ({"publication_status": None}, "unpublished"),
])
def test_excluded_opportunities(engine, kw, reason):
    res = engine.recommend(student(), [opp("bad", **kw), opp("good")])
    assert ids(res) == ["good"]
    assert res["excluded_reasons"] == {reason: 1} and res["total_excluded"] == 1 and res["total_candidates"] == 2


def test_deadline_today_still_active_and_approved_accepted(engine):
    res = engine.recommend(student(), [opp("a", deadline=TODAY, verification_status="approved")])
    assert ids(res) == ["a"]


def test_invalid_opportunity_is_skipped_and_counted(engine):
    res = engine.recommend(student(), [opp("good"), {"title": "no id"}, "garbage"])
    assert ids(res) == ["good"] and res["excluded_reasons"] == {"invalid": 2}


def test_invalid_student_raises(engine):
    with pytest.raises(ValidationError):
        engine.recommend({"cgpa": 2}, [opp()])
    with pytest.raises(ValidationError):
        engine.recommend(student(), "not a list")
    with pytest.raises(ValidationError):
        engine.recommend(student(), [], top_k=-1)


def test_empty_student_profile_weak_but_valid(engine):
    o = [opp("a", title="Python internship", required_skills=["python"], category="internship"), opp("b")]
    res = engine.recommend({"student_id": "only"}, o)
    assert len(res["recommendations"]) == 2
    for r in res["recommendations"]:
        assert 0 <= r["relevance_score"] < 40
        assert r["matching_skills"] == [] and r["matching_interests"] == []
        assert "Limited overlap" in r["explanation"]


def test_empty_opportunities(engine):
    res = engine.recommend(student(), [])
    assert res["recommendations"] == [] and res["total_candidates"] == 0


def test_duplicates_deduped_by_id_and_title_provider(engine):
    o = [opp("a", title="Intern  Program", provider="ACME"),
         opp("A", title="Something else"),                      # same id (case-insensitive)
         opp("b", title="intern program", provider=" acme "),    # same normalised title+provider
         opp("c", title="Intern Program", provider="Other Co"),  # different provider -> kept
         opp("d", title="Intern Program"), opp("e", title="Intern Program")]  # no provider -> not deduped
    res = engine.recommend(student(), o)
    assert sorted(ids(res)) == ["a", "c", "d", "e"]
    assert res["excluded_reasons"]["duplicate"] == 2


def test_dedupe_keeps_best_ranked_copy(engine):
    s = student(skills=["python"])
    o = [opp("weak", title="Course", provider="P"), opp("strong", title="Course", provider="P", required_skills=["python"])]
    assert ids(engine.recommend(s, o)) == ["strong"]


def test_tie_break_eligible_then_deadline_then_id(engine):
    o = [opp("z", deadline="2027-02-01"), opp("b", deadline="2027-01-01"), opp("a", deadline="2027-01-01"),
         opp("n")]  # no deadline -> last among ties
    assert ids(engine.recommend(student(), o)) == ["a", "b", "z", "n"]


def test_tie_break_eligible_first():
    # identical scores, one Eligible and one Possibly Eligible
    eng = RecommendationEngine(config=ScoringConfig(skills=0, interests=0, academic=1, level_semester=0,
                                                    category=0, career=0), today=TODAY)
    o = [opp("a", eligible_campus_ids=["c1"]), opp("b")]  # student has no campus => 'a' possibly eligible
    res = eng.recommend(student(), o)
    assert [r["relevance_score"] for r in res["recommendations"]] == [50.0, 50.0]
    assert ids(res) == ["b", "a"]


def test_weight_config_changes_ranking():
    s = student(skills=["python"], preferred_categories=["scholarship"])
    o = [opp("skillful", required_skills=["python"], category="course"), opp("catty", category="scholarship")]
    default = RecommendationEngine(today=TODAY).recommend(s, o)
    assert ids(default) == ["skillful", "catty"]
    cfg = ScoringConfig(skills=0.05, category=0.6, interests=0.1, academic=0.1, level_semester=0.1, career=0.05)
    assert ids(RecommendationEngine(config=cfg, today=TODAY).recommend(s, o)) == ["catty", "skillful"]


def test_weights_normalisation_through_engine():
    cfg = ScoringConfig(skills=6, interests=0, academic=0, level_semester=0, category=0, career=0)
    res = RecommendationEngine(config=cfg, today=TODAY).recommend(student(skills=["python"]),
                                                                  [opp("a", required_skills=["python"])])
    assert res["recommendations"][0]["relevance_score"] == 100.0


def test_scores_in_range_and_ranks_sequential(engine):
    s = student(skills=["python", "sql"], interests=["data"], preferred_categories=["course"])
    o = [opp(f"o{i}", title=f"data python {i}", category="course", required_skills=["python", "sql"][: i % 3 + 0 or 1])
         for i in range(30)]
    res = engine.recommend(s, o, top_k=None)
    sc = [r["relevance_score"] for r in res["recommendations"]]
    assert all(0 <= x <= 100 for x in sc) and sc == sorted(sc, reverse=True)
    assert [r["rank"] for r in res["recommendations"]] == list(range(1, len(sc) + 1))


def test_top_k_and_min_score(engine):
    o = [opp("a", title="python", required_skills=["python"]), opp("b"), opp("c")]
    s = student(skills=["python"])
    assert len(engine.recommend(s, o, top_k=2)["recommendations"]) == 2
    assert engine.recommend(s, o, top_k=0)["recommendations"] == []
    res = engine.recommend(s, o, min_score=40)
    assert ids(res) == ["a"] and res["excluded_reasons"]["below_min_score"] == 2


def test_cross_disciplinary_ai_course_for_business_student(engine):
    s = student(department_id="bba", department_name="Business Administration", programme_id="bba-4y",
                interests=["AI"], university_id="u1")
    o = [opp("ai", title="Introduction to AI", description="Online course open to every discipline",
             category="online-course", provider="Coursera"),
         opp("cs-only", title="Compiler lab", eligible_department_ids=["cs"]),
         opp("biz", title="Marketing Fellowship", eligible_department_ids=["bba"])]
    res = engine.recommend(s, o)
    by = {r["opportunity_id"]: r for r in res["recommendations"]}
    assert "ai" in by and "cs-only" not in by
    assert by["ai"]["matching_interests"] == ["artificial intelligence"]
    assert by["ai"]["eligibility_status"] == "Eligible"
    assert by["ai"]["score_breakdown"]["academic"]["component_score"] == 0.5  # neutral, not penalised
    cd = engine.cross_disciplinary(s, o)
    assert ids(cd) == ["ai"]
    assert ids(engine.by_department(s, o)) == ["biz"]


def test_urdu_explanation(engine):
    s = student(skills=["python"], interests=["robotics"], preferred_language="ur")
    o = [opp("a", title="Robotics with Python", required_skills=["python"])]
    ur = engine.recommend(s, o)["recommendations"][0]["explanation"]
    assert "مہارتوں" in ur and "python" in ur and "robotics" in ur
    en = engine.recommend(s, o, language="en")["recommendations"][0]["explanation"]
    assert en.startswith("Recommended because") and "مہارت" not in en
    assert engine.recommend(s, o, language="fr")["recommendations"][0]["explanation"] == en  # fallback


def test_explanation_never_mentions_unmatched(engine):
    s = student(skills=["python"], interests=["robotics"], career_goals=["lawyer"], preferred_categories=["course"])
    r = engine.recommend(s, [opp("a", title="Cooking class", category="event")])["recommendations"][0]
    e = r["explanation"]
    for word in ("python", "robotics", "lawyer", "skills", "interests", "career", "category"):
        assert word not in e


def test_explanation_possibly_and_unknown_and_ineligible(engine):
    r = engine.recommend(student(), [opp("a", min_cgpa=3.0)])["recommendations"][0]["explanation"]
    assert "cgpa" in r and "verify" in r
    r = engine.recommend(student(cgpa=2), [opp("a", min_cgpa=3.0)], include_ineligible=True)["recommendations"][0]
    assert "do not meet" in r["explanation"] and any("below the minimum" in x for x in r["eligibility_reasons"])


def test_determinism(engine):
    s = student(skills=["python"], interests=["ai"])
    o = [opp(f"o{i}", title=f"AI python {i % 4}", required_skills=["python"] if i % 2 else []) for i in range(50)]
    assert engine.recommend(s, o) == engine.recommend(s, o)


def test_does_not_mutate_inputs(engine):
    import copy
    s = student(skills=["python"])
    o = [opp("a", required_skills=["Python"])]
    s0, o0 = copy.deepcopy(s), copy.deepcopy(o)
    engine.recommend(s, o)
    assert s == s0 and o == o0


# ---- helper APIs
def test_latest(engine):
    o = [opp("old", published_at="2026-01-01"), opp("new", published_at="2026-12-01"),
         opp("undated"), opp("expired", published_at="2026-12-10", deadline="2026-01-01"),
         opp("draft", published_at="2026-12-15", publication_status="draft")]
    res = engine.latest(o, limit=10)
    assert [r["opportunity_id"] for r in res] == ["new", "old", "undated"]
    assert len(engine.latest(o, limit=1)) == 1


def test_similar_excludes_itself_and_ranks(engine):
    o = [opp("t", title="Python data science course", category="course", required_skills=["python"]),
         opp("close", title="Python data analysis course", category="course", required_skills=["python"]),
         opp("far", title="Football trials", category="sports"),
         opp("expired", title="Python data science course 2", category="course", deadline="2020-01-01"),
         opp("twin", title="python data science course", provider="x"),
         ]
    res = engine.similar("t", o, top_k=5)
    got = [r["opportunity_id"] for r in res]
    assert "t" not in got and "expired" not in got and "far" not in got
    assert got[0] in ("close", "twin") and res[0]["similarity"] > 0
    assert all(res[i]["similarity"] >= res[i + 1]["similarity"] for i in range(len(res) - 1))
    with pytest.raises(ValidationError):
        engine.similar("nope", o)


def test_by_deadline(engine):
    o = [opp("soon", deadline="2026-12-25"), opp("later", deadline="2027-03-01"), opp("past", deadline="2026-12-01"),
         opp("none"), opp("today", deadline=TODAY), opp("draft", deadline="2026-12-22", publication_status="draft")]
    res = engine.by_deadline(o, within_days=14)
    assert [r["opportunity_id"] for r in res] == ["today", "soon"]
    assert [r["days_left"] for r in res] == [0, 5]


def test_by_department_filters(engine):
    s = student(department_id="cs")
    o = [opp("a", eligible_department_ids=["cs"]), opp("b"), opp("c", eligible_department_ids=["bba"])]
    assert ids(engine.by_department(s, o)) == ["a"]


def test_cross_disciplinary_excludes_explicit_department_matches(engine):
    s = student(department_id="cs", skills=["python"])
    o = [opp("mine", eligible_department_ids=["cs"], required_skills=["python"]),
         opp("open", required_skills=["python"]), opp("irrelevant")]
    assert ids(engine.cross_disciplinary(s, o)) == ["open"]


def test_from_saved(engine):
    s = student(skills=["python"])
    o = [opp("saved", title="Python data course", category="course", required_skills=["python"]),
         opp("sim", title="Python data workshop", category="course", required_skills=["python"]),
         opp("diff", title="Football trials", category="sports"),
         opp("saved-copy", title="python data course", provider="P1"),
         ]
    o[0]["provider"] = "P1"
    res = engine.from_saved(s, ["saved"], o)
    got = ids(res)
    assert got == ["sim"] and "saved" not in got and "saved-copy" not in got
    r = res["recommendations"][0]
    assert "similar to an opportunity you saved" in r["explanation"]
    assert "saved_similarity" in r["score_breakdown"] and 0 < r["relevance_score"] <= 100
    assert engine.from_saved(s, [], o)["recommendations"] == []


# ---- performance
def test_performance_5000_opportunities():
    cats = ["course", "internship", "scholarship", "event", "competition"]
    skills = ["python", "sql", "java", "excel", "design", "writing", "machine learning", "docker"]
    opps = []
    for i in range(5000):
        opps.append(opp(f"p{i}", title=f"{cats[i % 5].title()} number {i} on {skills[i % 8]}",
                        description=("Learn and build things with " + skills[(i + 3) % 8] + ". ") * 5,
                        category=cats[i % 5], provider=f"prov{i % 50}",
                        required_skills=[skills[i % 8], skills[(i + 1) % 8]],
                        preferred_skills=[skills[(i + 2) % 8]],
                        eligible_department_ids=["cs"] if i % 3 == 0 else [],
                        eligible_degree_levels=["bachelors"] if i % 4 == 0 else [],
                        min_cgpa=2.5 if i % 5 == 0 else None, deadline="2027-06-01" if i % 2 else None))
    s = student(skills=["python", "ML", "docker"], interests=["AI", "design"], department_id="cs",
                degree_level="BS", semester=5, cgpa=3.2, preferred_categories=["course"],
                career_goals=["data scientist"], department_name="Computer Science")
    eng = RecommendationEngine(today=TODAY)
    t0 = time.perf_counter()
    res = eng.recommend(s, opps, top_k=10)
    elapsed = time.perf_counter() - t0
    assert elapsed < 2.0, f"took {elapsed:.2f}s"
    assert len(res["recommendations"]) == 10 and res["total_candidates"] == 5000


# ---- wording and Urdu for not-eligible items, and profile-aware scoring -----------------------------------------
def test_not_eligible_item_is_not_described_as_recommended(engine):
    res = engine.recommend(student(semester=2), [opp("a", eligible_semesters=[7, 8])], include_ineligible=True)
    text = res["recommendations"][0]["explanation"]
    assert res["recommendations"][0]["eligibility_status"] == "Not Eligible"
    assert not text.startswith("Recommended because")


def test_urdu_not_eligible_reason_names_the_criterion_in_urdu(engine):
    res = engine.recommend(student(semester=2), [opp("a", eligible_semesters=[7, 8])],
                           include_ineligible=True, language="ur")
    text = res["recommendations"][0]["explanation"]
    assert "سمسٹر" in text and "semester" not in text


def test_eligibility_checks_are_returned_per_record(engine):
    res = engine.recommend(student(semester=2), [opp("a", eligible_semesters=[7, 8])], include_ineligible=True)
    assert {"criterion": "semester", "result": "not_met", "detail": "7, 8"} in res["recommendations"][0]["eligibility_checks"]


def test_sparse_profile_is_not_penalised_as_if_it_had_no_match_in_profile_aware_mode():
    from ai_engine import RecommendationEngine, ScoringConfig
    s = student(skills=[], interests=[], career_goals=[])
    items = [opp("a", department_ids=[s["department_id"]])] if "department_id" in s else [opp("a")]
    plain = RecommendationEngine(config=ScoringConfig()).recommend(s, items)["recommendations"][0]
    adapt = RecommendationEngine(config=ScoringConfig(adapt_to_profile=True)).recommend(s, items)["recommendations"][0]
    assert adapt["relevance_score"] >= plain["relevance_score"]
    assert adapt["profile_coverage"] < 1 and "skills" in adapt["profile_gaps"]
    assert adapt["relevance_score"] <= 100 * (0.6 + 0.4 * adapt["profile_coverage"]) + 1e-6  # never as sure as a full profile


def test_full_profile_scores_identically_with_or_without_adaptation():
    from ai_engine import RecommendationEngine, ScoringConfig
    s = student(skills=["python"], interests=["ai"], career_goals=["engineer"], preferred_categories=["hackathons"])
    items = [opp("a", required_skills=["python"], category="hackathons")]
    a = RecommendationEngine(config=ScoringConfig()).recommend(s, items)["recommendations"][0]
    b = RecommendationEngine(config=ScoringConfig(adapt_to_profile=True)).recommend(s, items)["recommendations"][0]
    assert a["relevance_score"] == b["relevance_score"] and b["profile_coverage"] == 1.0


def test_min_confidence_must_be_positive():
    import pytest
    from ai_engine import ScoringConfig
    from ai_engine.exceptions import ConfigError
    with pytest.raises(ConfigError):
        ScoringConfig(min_confidence=0)
