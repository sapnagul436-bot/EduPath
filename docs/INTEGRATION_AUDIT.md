# Integration audit: `main` (FastAPI prototype) into the Flask architecture

Branch: `integration/main-into-foundation` · merges `origin/main` @ `026c5d0` into `feature/foundation-backend-ai-engine` @ `09e8638`.
`main` itself was **not modified**. Nothing here has been merged into `main`; that needs the owner's approval.

## 1. What `main` contained

| Change on `main` | Author | What it is |
|---|---|---|
| PR #2 | Raheela (`Raheela-786`, commits as `icreativez-raheela`) | FastAPI app, `GET /api/health` |
| PR #3 | Raheela | In-memory profile API: `GET/PUT /api/profile/{student_id}` |
| `021f46e`, `cdcb7f1`, `b5aeedd` | `sapnagul436-bot` | Root `recommendation_engine.py` (stdlib), edits to the two Pydantic model files |

## 2. Why the prototype was archived, not merged in place

`git merge-tree` reported **no text conflicts**, but the result was semantically broken. Git does not detect these:

| Hazard | Effect |
|---|---|
| `backend/app.py` (FastAPI) vs `backend/app/` (Flask package) | `import backend.app` resolves to the package; `uvicorn backend.app:app` fails |
| Git rename detection carried `main`'s edits into our renamed `legacy_*` schema files and removed `backend/models/` | `backend/routes/profile.py` imported a package that no longer existed |
| FastAPI in no requirements file | The prototype could not be installed from the repo |
| 277 tests still passed on the merged tree | CI would not have caught any of it |

## 3. Architecture comparison

| | Flask app (kept) | FastAPI prototype (archived) |
|---|---|---|
| Persistence | SQLAlchemy, 36 tables, Alembic | In-memory dict, lost on restart |
| Auth / RBAC | Sessions, lockout, reset, 5 roles, university scoping | None |
| Identity | Student identified by session | Client-supplied integer id in the URL (anyone can read/write anyone) |
| Engine | `ai_engine/`: configurable weights over 6 signals, eligibility separate from relevance, Urdu, metrics, 135 tests | Hard-coded 40/35/25 over 3 signals, no tests |
| Matching | By id (department/programme/university) | By name string; spelling variants fail |
| Missing data | `Possibly Eligible` + named `missing_info` | `needs_review` (also supported) |
| Excluded items | Counted with a reason (`excluded_reasons`) | Silently dropped |
| Duplicates | De-duplicated | Same id recommended twice |
| Deadline types | ISO string or `date` | `date` object raises `TypeError` |
| Spec fit | CGPA/deadline optional; no invented defaults | Requires CGPA, hard-codes `"UET Mardan"` as default university, default degree `"Undergraduate"` never matches `"Bachelor's"` |

**Decision:** the Flask app and `ai_engine` are the official architecture. Only the *eligibility decisions* are compared against the prototype (section 6).

## 4. What was done

1. Created `integration/main-into-foundation` from the feature branch and merged `origin/main` (`--no-ff`).
2. Archived the five prototype files **verbatim** under `legacy/fastapi_prototype/` (paths mirror the original). Each is byte-identical to `origin/main`; SHA-256 hashes are pinned in `backend/tests/test_repo_layout.py`.
3. Added `legacy/fastapi_prototype/README.md` with attribution, a file-to-replacement table and optional run instructions.
4. Removed the two unused `legacy_*` schema files from `backend/app/schemas/`. They were an earlier relocation of the same prototype models and are now preserved, unmodified, in the archive and in git history. Nothing imported them.
5. Added the `/api/health` alias (same body as `/api/v1/health`) in case anything built against the prototype's URL.
6. Added `Opportunity.related_interests` (migration `c8d2e4f6a7b9`, nullable, additive, reversible). See section 7.
7. Strengthened `test_migrations.py` (it assumed the CHECK-constraint migration was head); see section 8.

No file from `main` was deleted from history, and no other developer's work was altered.

## 5. Mapping for anyone who built against the prototype

| Prototype | Now | Note |
|---|---|---|
| `GET /api/health` | `GET /api/v1/health` (alias `/api/health` kept) | Same response |
| `GET /api/profile/{id}` | `GET /api/v1/students/me` | Requires login; id comes from the session |
| `PUT /api/profile/{id}` | `PATCH /api/v1/students/me`, `PUT /api/v1/students/me/skills`, `PUT /api/v1/students/me/interests` | Partial updates |
| `department: "Computer Science"` | `department_id` | Names become ids from the academic structure |
| `programme`, `university` (names) | `programme_id`, `university_id` | |
| `semester`, `cgpa` required | optional | Missing means "unknown", never "ineligible" |
| `preferred_language: "English"` | `"en"` / `"ur"` | |
| `minimum_cgpa` | `min_cgpa` (plus `max_cgpa`) | |
| `eligible_departments: [names]` | `eligible_department_ids` | |
| `verified`/`published`/`archived` booleans | `verification_status`, `publication_status`, `status` | Workflow with review history |
| `related_interests` | `related_interests` | Kept, now validated and searchable |

## 6. Recommendation consistency (tested)

`ai_engine/tests/test_prototype_parity.py` loads the archived engine by file path (stdlib only, never imported as a package) and runs `main`'s own demo scenario plus 12 edge cases through both engines.

- **Same:** eligible ids and order (`AI Internship`, then `Python Online Course`); Business Internship not eligible; CGPA below minimum; CGPA missing; expired, unverified, unpublished, archived; department and semester mismatch and match.
- **Different on purpose:** scores (74.12 / 56.62 vs 80 / 75, different weights and signals), and excluded items are reported with a reason instead of dropped.
- **Prototype defects reproduced and shown fixed:** `date` deadline crash; duplicate recommendations.

## 7. `related_interests`

The prototype's interest list is kept as a real column (comma-separated text, like `keywords`). It is:
- validated (list of strings, each at most 100 characters, trimmed, case-insensitively de-duplicated);
- searchable through `q`;
- merged into `keywords` by `Opportunity.to_engine_input()`, so it feeds the engine's interest matching;
- non-material: editing it does not send a published opportunity back to review. A material change in the same request still does.

Interests influence relevance only; they never change eligibility (tested). The engine canonicalises aliases (`AI` matches `artificial intelligence`), which the prototype's exact-string comparison could not.

## 8. Test results (actual)

`python -m pytest -o addopts="" -W error::DeprecationWarning` → **328 passed**.

| Group | Count |
|---|---|
| Original suite before integration | 277 |
| `test_prototype_parity.py` (engine consistency) | 17 |
| `test_repo_layout.py` (architecture conflicts) | 15 |
| `test_related_interests.py` | 18 |
| `test_migrations.py` (+1 new head test) | 1 |

Of the 277 originals, 276 passed unmodified on the merged tree. The one that failed, `test_upgrade_downgrade_upgrade_and_published_requires_verified`, assumed the CHECK-constraint migration was the head. It now steps down through both migrations and additionally asserts the new column, the constraint, and that data survives the cycle. It checks strictly more than before.

The layout tests were mutation-checked: recreating `backend/app.py` fails two tests, and appending to an archived file fails the hash test.

## 9. Not verified / limitations

- **MySQL 8 has still never been run** (no server in the build environment). Migrations were exercised on SQLite only, including the new one.
- The archived prototype's own run instructions were not executed; FastAPI is not installed here. Its *code* is hash-verified, and its engine logic is exercised by the parity tests.
- No notification has been sent to Raheela. A message about the `/api/profile/{id}` change is recommended before merging to `main`.
- Integration into `main` requires the owner's approval, by pull request.
