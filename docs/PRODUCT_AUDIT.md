# Product audit and improvement plan (branch `feature/product-quality-improvements`)

Audited from `main` @ `671ec04` by running the demo app in Chromium (all student pages, the four staff portals,
registration) and by probing the API as a student. A page existing was not treated as proof that it works.

## What already works well (left alone)
Registration/login, profile with completion %, discovery filters (URL-synced), recommendations with explanations,
saved list, honest "self-reported" tracker, notifications, EN/UR with RTL, reports/exports, org/reviewer/admin
portals. These were not rebuilt.

## Problems found
| # | Finding | Evidence | Priority |
|---|---------|----------|----------|
| 1 | Feedback ("useful / not useful") is stored but nothing reads it and no screen offers it | no reader of `RecommendationFeedback`; no buttons in `recs.js` / `detail.js` | High |
| 2 | Not-eligible items are explained as "Recommended because it is open to your department. You do not meet..." | `ai_engine/explanations/templates.py` | High |
| 3 | The per-requirement eligibility checklist (`eligibility_reasons`) is returned by the API but never shown | `detail.js` shows only the one-line explanation | High |
| 4 | Not-eligible reasons are English even in Urdu answers | `failed_checks` strings are English | Medium |
| 5 | Students with empty skills/interests/career goals are scored 0 on those components (weights 60%), so every score is deflated and the "match %" is misleading | probe: score 26 with skills/interests/career all 0 | High |
| 6 | Discovery list shows no eligibility, saved or tracked state for a signed-in student | list item keys | High |
| 7 | No "closing soon" discovery filter; filters need a click on Apply | `discover.js` | Medium |
| 8 | Dashboard has no onboarding for new students and no list of the student's own upcoming deadlines (saved + tracked) | `dashboard.js` | High |
| 9 | Application tracker has no progress visualisation | `applications.js` | Medium |
| 10 | University admin cannot manage departments/programmes in the UI although the API exists | `admin.js` sections | High |
| 11 | Audit entries are written but cannot be viewed by anyone | no audit read endpoint | High |
| 12 | `GET /auth/me` returns 401 for signed-out visitors, logged as a console error on every public page | audit console output | Low |
| 13 | Duplicate detection only catches exact title+provider matches | `_find_duplicate` | Medium |

## Plan (in order)
A. Engine/service: explanation wording, Urdu reasons, missing-profile weighting, feedback learning (+tests)
B. API: list enrichment for students, `closing_within`, audit-log endpoint, near-duplicate warning, session probe (+tests)
C. UI: eligibility checklist, feedback buttons, discovery upgrades, onboarding + deadlines dashboard, pipeline view,
   academic structure screen, audit log screen, EN/UR strings (+browser checks)
D. Verify (SQLite, MySQL, browser, Urdu/mobile), docs, pull request. Not merged without approval.

Out of scope on purpose: new external AI services, a redesign of components that already work, any change to the
workflow rules or the self-reported tracker semantics.
