# EduPath HTTP API (v1) — hand-written reference

Status: covers the **recommendation**, **saved opportunities**, **application tracker** and **notification** and **assistant** endpoints. Earlier endpoints (auth, academic structure, student profile, opportunities, organizations) are listed in `docs/DEVELOPMENT_CHECKLIST.md`. A generated OpenAPI document is still a to-do (Phase 17); until then this file and the tests (`backend/tests/`) are the contract.

## Conventions
- Base path `/api/v1`. JSON in, JSON out. Session cookie auth (`POST /auth/login`); in production state-changing requests also need the CSRF token from `GET /auth/csrf` (`X-CSRFToken` header).
- Success: `{"success": true, "data": ..., "meta": {...}}` (`meta` only when there is any).
- Error: `{"success": false, "error": {"code": "...", "message": "...", "details": ...}}`.
- Codes: `401 unauthenticated`, `403 forbidden`, `404 not_found` (also used for "exists but is not yours" — no existence leak), `409` (state conflict), `422 validation_error` (unknown fields are rejected), `429` (rate limit), `503 recommendation_unavailable`.
- Recommendations, saved opportunities and the tracker are **student-only**: other roles, including super administrators, get `403`; anonymous users get `401`. Notifications (last section) are available to **every authenticated role**, each seeing only their own.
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


## Notifications
Base `/api/v1/notifications`. Any authenticated role; every query is filtered by the signed-in user, and another user's notification id behaves like a missing one (`404`). Text is rendered in the reader's language: `?lang=en|ur`, else the user's `preferred_language`, else English.

| Method / path | Notes |
|---|---|
| `GET /notifications` | Filters: `unread=true|false`, `category`; `page`, `per_page` (1–100, default 20); newest first. `meta` adds `unread_count` and `language`. Items link to an opportunity with `opportunity_available` (false once it is withdrawn). |
| `GET /notifications/unread-count` | `{"unread": n}`. |
| `POST /notifications/{id}/read` | Idempotent; `read_at` keeps its first value. |
| `POST /notifications/read-all` | Optional `{"category": ...}`; returns `{"updated": n, "unread": n}`. |
| `GET /notifications/preferences` | `application_updates`, `deadline_reminders`, `saved_opportunity_updates`, `review_updates` (booleans, default true), `reminder_days` (default `[7,3,1]`), `email_notifications`. |
| `PATCH /notifications/preferences` | Partial update; empty body, nulls and unknown fields → `422`. `reminder_days`: 1–5 unique integers from 1 to 30. Audited as `notification.preferences`. |

Categories: `application_updates`, `deadline_reminders`, `saved_opportunity_updates`, `review_updates`. A disabled category creates no notifications at all.
Rules:
- One notification per `(user, dedupe key)`; re-running any job, or repeating a workflow step, never duplicates.
- Application-status notices confirm the student's **own** change in their personal tracker and say so ("self-reported"). EduPath has no integration with organizations, so no notice ever says an application was submitted, received or verified.
- Reminders cover saved opportunities, tracked-not-applied opportunities, a student's `personal_deadline`, and closing-soon opportunities the student is Eligible for. Only public (published and verified), open opportunities qualify; none are sent after `applied` is recorded.
- Writes share the `RATELIMIT_TRACKING` budget per endpoint.

CLI (schedule externally; both are safe to repeat or run concurrently):
- `flask send-deadline-reminders [--date YYYY-MM-DD]`: once a day, after midnight in `APP_TIMEZONE`.
- `flask send-notification-emails`: every few minutes; sends nothing unless `MAIL_ENABLED` is on and the user opted in.


## Assistant
Base `/api/v1/assistant`. **Students only** (other roles `403`). Rate limit `RATELIMIT_ASSISTANT` (default `20 per minute`) on writes.

| Method / path | Notes |
|---|---|
| `POST /assistant/chat` | `{message (1-1000 chars), conversation_id?, language?: en|ur}` → `201` with `conversation_id, language, intent, generated_by ("rules"|"llm"), grounded, user_message, assistant_message`. Omit `conversation_id` to start a conversation. `assistant_message.sources` lists the opportunities the answer used. |
| `GET /assistant/conversations` | Own conversations, newest first; `page`, `per_page`. |
| `GET /assistant/conversations/{id}` | With `messages` (oldest first). Someone else's id → `404`. |
| `DELETE /assistant/conversations/{id}` | Deletes the conversation and its messages. |

Answers are built only from published, verified opportunities and the student's own profile. A `409 conversation_full` is returned after 200 messages.

## Analytics (staff)
`GET /api/v1/analytics/overview` — roles: super_admin, university_admin, reviewer, organization (students get 403). Scoped to the caller: a university admin or reviewer sees only their university's opportunities and students; an organization only its own opportunities. Returns opportunity counts by status and category, items closing within 7 days, the review queue, organizations by verification status (super admin), student counts by department, engagement (saves, tracked applications by status, assistant conversations, a 14-day recommendation series, most saved) and users by role. Student data is aggregate only. Tracked-application counts are self-reported by students.

## Organization profile
Organization users: `PATCH /api/v1/organizations/me` edits their own profile (`name`, `org_type`, `website`, `contact_email`, `description`, `country`, `city`; unknown fields are rejected with 422; a case-insensitive duplicate name is a 409). Changing the **name or website of a verified organization reopens verification** (status back to unverified, a verification-history row is added); items already published stay public, new submissions wait for re-verification.
Staff with `organization.manage`: `GET /api/v1/organizations` (filters `q`, `status`, `verification_status`; each row has `opportunity_count`), `GET /api/v1/organizations/<id>` (details, verification history, opportunities by status), `PATCH /api/v1/organizations/<id>` (same fields plus `status`: `active` | `suspended`; a suspended organization cannot submit opportunities, existing published ones are untouched). Verification itself stays on `POST /api/v1/organizations/<id>/verify|reject`.

## Category management
Permission `category.manage` (super admin and university admins). `GET /api/v1/admin/categories` lists every category, including inactive ones, with `opportunity_count` and `published_count`. `POST` creates one (`name` 2–120 characters, optional `name_ur`, `description`, `slug`; a case-insensitive duplicate name is 409 `duplicate_name`, a duplicate slug 409 `duplicate_slug`). `PATCH /api/v1/admin/categories/<id>` edits `name`, `name_ur`, `description`; the `slug` is immutable (422). Only a **super admin** may change `is_active` (403 otherwise). There is no delete: deactivating hides the category from new use but never alters existing opportunities, and a draft that still uses an inactive category fails submission with 422 until it is reactivated or changed. All changes are audited.

## Reports and exports
`GET /api/v1/reports` lists the reports the caller may run; `GET /api/v1/reports/<key>?format=csv|xlsx|json&from=YYYY-MM-DD&to=YYYY-MM-DD` runs one (inverted or malformed ranges are 422). Keys: `my-applications`, `my-saved` (students, own data only); `opportunities` (organization: own; reviewer / university admin: their scope; super admin: all; only aggregate save/track counts, never who); `review-history`, `reviewer-workload` (a reviewer sees only their own actions); `student-engagement` (university admin / super admin; aggregate by university, department and degree level, no personal data); `organizations`, `platform-summary` (super admin only). Responses are attachments named `edupath-<key>-<date>.<ext>` with `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, `X-Report-Rows` and `X-Report-Truncated` (cut at 20 000 rows). CSV is UTF-8 with BOM and cells starting with `= + - @ TAB CR` are prefixed with an apostrophe; Excel cells are always written as text, never formulas. Rate limited by `RATELIMIT_EXPORT` (default 30 per hour); every export is audited as `report.exported` (report, format, row count, date range; no row data).

## Streamlit analytics app
`streamlit_app/` is a separate staff-only app that reads these same APIs (`/analytics/overview`, `/reports`); it never opens the database. See `streamlit_app/README.md`.

## Per-student state for one opportunity
`GET /api/v1/me/opportunity-state/<opportunity_id>` — students only. `{saved, tracker_id, tracker_status}`; 404 if the opportunity is not viewable by the student.

## Managed list
`GET /api/v1/opportunities/manage` items additionally carry `allowed_actions` (workflow actions this caller may take now) and `can_edit`.

## OpenAPI
`GET /api/v1/openapi.json` (also committed as `docs/openapi.json`): every route with its auth, CSRF, role and permission. Field-level schemas are not included.
