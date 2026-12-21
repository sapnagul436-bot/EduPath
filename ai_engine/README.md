# EduPath AI engine

Independent, deterministic, rule-based recommendation engine (stdlib + pydantic only).
Eligibility (can the student apply?) is computed **separately** from relevance (how well does it fit?).
Missing information is never treated as a failed requirement and nothing is invented.

```python
from ai_engine import RecommendationEngine, ScoringConfig, recommend

engine = RecommendationEngine(config=ScoringConfig(), today="2026-12-20")   # today optional (default: date.today())
result = engine.recommend(student_dict, opportunity_dicts, top_k=10, include_ineligible=False, min_score=0.0)
# or: recommend(student, opps, config=None, today=None, top_k=10)
```

## Interface

`recommend(...)` returns:

```
{"student_id", "generated_at", "total_candidates", "total_excluded",
 "excluded_reasons": {reason: count},
 "recommendations": [{"opportunity_id", "relevance_score" (0-100), "rank", "eligibility_status",
   "eligibility_reasons", "missing_info", "matching_skills", "matching_interests",
   "matching_department": bool, "matching_programme": bool, "score_breakdown", "explanation"}]}
```

Optional extra kwarg `language="en"|"ur"` (default: student's `preferred_language`; unknown languages fall back to English).

`excluded_reasons` keys: `unpublished`, `unverified`, `archived`, `expired` (expired status or deadline < today),
`invalid` (opportunity dict failed validation), `not_eligible`, `below_min_score`, `duplicate`
(helpers add `not_department_match`, `department_match`, `no_skill_or_interest_match`, `already_saved`,
`not_similar_to_saved`). `total_excluded` is their sum; top_k truncation is not counted.

Helpers on the engine: `latest(opps, limit)`, `similar(opportunity_id, opps, top_k)`, `by_department(student, opps)`,
`cross_disciplinary(student, opps)`, `by_deadline(opps, within_days)`, `from_saved(student, saved_ids, opps)`.

Invalid student input raises `ai_engine.exceptions.ValidationError` (`.errors` = `[{"field","message"}]`).
Invalid items inside the opportunity list are skipped and counted under `invalid`.

## Input schemas (pydantic, `extra="ignore"`: `ai_engine.preprocessing.schemas`)

Student: `student_id` (required, the only required key), `university_id, campus_id, department_id, programme_id,
department_name, programme_name, degree_level, semester (int), academic_year (int), skills[], interests[],
academic_preferences[], cgpa (0-4), career_goals[], preferred_categories[], preferred_location, preferred_language`.

Opportunity: `opportunity_id, title` (required), `description, summary, category (slug), provider, required_skills[],
preferred_skills[], eligible_university_ids[], eligible_campus_ids[], eligible_department_ids[],
eligible_programme_ids[], eligible_degree_levels[], eligible_semesters[], min_cgpa, max_cgpa, eligibility_criteria,
location, location_type, deadline, start_date, published_at / created_at (used by `latest`),
publication_status ("published" required), verification_status ("verified" or "approved" required),
status / lifecycle_status ("expired"/"archived" excluded), keywords[]`.
Empty eligible_* lists mean "open to all". Dates may be `date`, `datetime` or ISO strings.

## Eligibility

Checks in order: university, campus, department, programme, degree level, semester/year, CGPA.
No restriction -> skipped. Restriction but student value missing -> `missing_info`. Definite mismatch -> `failed_checks`.

| situation | status |
|---|---|
| any failed check | Not Eligible |
| restrictions exist, none failed, none missing | Eligible |
| restrictions exist, none failed, some missing | Possibly Eligible |
| no structured restrictions, free-text `eligibility_criteria` present | Eligibility Unknown (manual check) |
| no restrictions, no free text | Eligible (open to all) |

Semester check passes if the student's `semester` **or** `academic_year` is in `eligible_semesters`.
CGPA is evaluated only when the opportunity has a min/max (missing student CGPA -> `missing_info`).

## Relevance score

`score = clamp(100 * sum(weight_c * component_c), 0, 100)`, rounded to 2 dp, each component in 0..1.
Default weights (`ScoringConfig`): skills .30, interests .25, academic .20, level_semester .10, category .10, career .05.
Weights that do not sum to 1 are rescaled (`auto_normalize=True`) or rejected with `ConfigError` (`auto_normalize=False`).

* **skills** = (1.0 * matched required + 0.5 * matched preferred) / (1.0 * n_required + 0.5 * n_preferred), after alias
  normalisation (`ml` = `machine learning`, `ai` = `artificial intelligence`, ...). With no listed skills: share of the
  student's skills found in title/description, `matched / min(n_skills, 3)`, times 0.7 (lower confidence).
* **interests** (interests + academic_preferences) and **career** (career_goals): per term, 1.0 if the phrase is in the
  title, 0.85 if elsewhere in title/summary/description/keywords/category/skills, 0.7 x fraction for partial token
  overlap (>= 50% of content tokens); summed and divided by `min(n_terms, 3)`, capped at 1.
* **academic**: 1.0 programme in explicit list; 0.8 department in explicit list; open-to-all 0.5 (neutral) plus up to
  +0.25 when the student's department/programme name appears in the opportunity text; explicit restriction not matched
  -> 0.0 (0.25 if the student has no department/programme at all; partial text credit `0.6 x overlap` if larger).
* **level_semester** = mean of degree-level fit and semester fit; each: 1.0 verified, 0.6 no restriction, 0.4 restricted
  but student value unknown, 0.0 mismatch.
* **category**: 1.0 if in `preferred_categories`; 0.5 if the student has no preference; else 0.

`score_breakdown[component] = {"component_score", "weight", "contribution"}` (contributions sum to the score, up to rounding).
`from_saved` blends: `0.5 * profile score + 0.5 * 100 * max similarity to a saved item` (breakdown shows both).

## Ranking

Sort by score desc, then eligibility (Eligible, Possibly Eligible, Eligibility Unknown, Not Eligible), earlier deadline
(no deadline last), then id. Duplicates are removed (best-ranked copy kept) by case-insensitive `opportunity_id` and by
normalised title + provider (only when a provider is present).

## Explanations

Templates (English; `language="ur"` Urdu) are filled only from real matches (skills, interests, career goals,
department/programme, category, field of study), plus the eligibility sentence and the deadline.

## Evaluation (`ai_engine.evaluation`)

`precision_at_k` (hits in top-k / k), `recall_at_k` (hits / |relevant|), `coverage`, `duplicate_rate`,
`eligibility_accuracy(cases)`. All return `None` when ground truth is absent.

## Tests

From the repository root: `python -m pytest ai_engine`
