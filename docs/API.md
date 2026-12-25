# EduPath HTTP API (v1) — hand-written reference

Status: covers the **recommendation**, **saved opportunities** and **application tracker** endpoints. Earlier endpoints (auth, academic structure, student profile, opportunities, organizations) are listed in `docs/DEVELOPMENT_CHECKLIST.md`. A generated OpenAPI document is still a to-do (Phase 17); until then this file and the tests (`backend/tests/`) are the contract.

## Conventions
- Base path `/api/v1`. JSON in, JSON out. Session cookie auth (`POST /auth/login`); in production state-changing requests also need the CSRF token from `GET /auth/csrf` (`X-CSRFToken` header).
- Success: `{"success": true, "data": ..., "meta": {...}}` (`meta` only when there is any).
- Error: `{"success": false, "error": {"code": "...", "message": "...", "details": ...}}`.
- Codes: `401 unauthenticated`, `403 forbidden`, `404 not_found` (also used for "exists but is not yours" — no existence leak), `409` (state conflict), `422 validation_error` (unknown fields are rejected), `429` (rate limit), `503 recommendation_unavailable`.
- Everything below is **student-only**. Other roles, including super administrators, get `403`; anonymous users get `401`.
- Pagination: `page` (≥1), `per_page` (1–100, default 20); `meta` carries `page, per_page, total, pages`.

## Recommendations
| Method / path | Notes |
|---|---|
| `GET /recommendations` | `mode` personalized (default) / department / cross_disciplinary / saved / latest / deadline; `limit` 1–50; `include_ineligible`; `min_score` 0–100; `category` slug; `language` en/ur; `within_days` (deadline mode). Rate limit `RATELIMIT_RECOMMEND`. |
| `GET /recommendations/{opportunity_id}` | Engine assessment of one *public* opportunity for me. |
| `POST /recommendations/{opportunity_id}/feedback` | `{useful: bool, comment?: ≤500}`; one row per student+opportunity, resubmitting replaces it. |
| `GET /recommendations/feedback` | My feedback only. |

`latest` and `deadline` are not personalised; their items carry `personalised: false` and no eligibility fields.

## Saved opportunities
| Method / path | Notes |
|---|---|
| `POST /saved` | `{opportunity_id}`. `201` when new, `200 {already_saved: true}` when already saved (idempotent). `404` unless the opportunity is public. |
| `DELETE /saved/{opportunity_id}` | `404` if it was not saved. Works after the opportunity was withdrawn. |
| `GET /saved` | Filters: `category` (slug), `q` (title contains; `%`/`_` are literal), `availability` all/open/closed/unavailable; `sort` saved_at (default, newest first) / deadline (soonest first, undated last); `order` asc/desc. |

`availability`: `open`; `closed` (deadline passed, still public); `unavailable` (withdrawn, archived, deleted, no longer verified). An `unavailable` opportunity is reduced to `{id, title, availability}`. Each list item also includes `application: {id, status} | null` when I am tracking it.

## Application tracker
**This is the student's own record. EduPath does not submit applications to organizations, has no integration that could, and cannot confirm that one was received.** Every response carries:
```json
"tracking": {"scope": "edupath_personal_tracker", "submitted_through_edupath": false,
             "verified_by_organization": false, "message": "This is your own record. ..."}
```
and every opportunity card includes `how_to_apply: {application_url, source_url}`, the organization's own link. Status labels say "(self-reported)". There is deliberately no "submit" endpoint.

| Method / path | Notes |
|---|---|
| `GET /applications/statuses` | The six statuses with English/Urdu labels and whether a date is required. |
| `POST /applications` | `{opportunity_id, status?="interested", notes?, applied_on?, personal_deadline?}` → `201`. Duplicate → `409 already_tracked` with `details.application_id`. |
| `GET /applications` | Filters: `status`; `sort` updated (default) / created / deadline (personal deadline, else the opportunity's; undated last). `meta.counts_by_status` covers all my records regardless of filter. |
| `GET /applications/{id}` | Includes `history` (oldest first: `from_status, to_status, note, created_at`). |
| `PATCH /applications/{id}` | Any of `status`, `note` (history note; only with `status`), `notes` (null clears), `applied_on`, `personal_deadline`. Empty body → `422`. |
| `DELETE /applications/{id}` | Deletes the record and its history; the opportunity is untouched. |

Statuses: `interested`, `planning_to_apply`, `applied`, `under_review`, `accepted`, `rejected`.
Rules (all enforced server-side; the first two also by database CHECK constraints):
- Only these six values are storable.
- One record per student and opportunity (unique constraint).
- Creating or tracking needs a **public** opportunity; existing records stay editable if it is later withdrawn.
- `under_review`/`accepted`/`rejected` cannot be reached from `interested`/`planning_to_apply`; mark `applied` first (`409 invalid_transition`). Moving backwards (correcting a mistake) is allowed and recorded.
- Moving to `applied` stamps `applied_on` = today unless a date is given. A later status at creation needs an explicit `applied_on`; EduPath never invents a date. `applied_on` cannot be in the future and is refused while the status is before `applied`.
- Each status change appends one history row; setting the same status again adds none.
- Writes (`POST/PATCH/DELETE` on `/saved` and `/applications`) share the `RATELIMIT_TRACKING` budget per endpoint (default `120 per minute`).
- Audit log: `application.track`, `application.status`, `application.delete` (ids and statuses only, never note text).
