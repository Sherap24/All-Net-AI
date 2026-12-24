# All Net AI beta API (v1)

Contract shared by `server/` (FastAPI) and `mobile/` (Expo app). All paths are
under `/api/v1`. JSON everywhere except uploads and media. Times are ISO-8601 UTC.

Auth: `Authorization: Bearer <token>` on everything except `/health`,
`/auth/signup`, `/auth/login`, `/meta/plans`. Media URLs returned by the API
carry a short-lived `?t=<media token>` query param so `<Video>`/`<Image>` can
load them without headers.

Errors: `{"detail": "<human readable>"}` with 400/401/403/404/409/413/422/429/503.
Many errors also carry a machine-readable `code`; `detail` is always fine to
show to the user as is.
A Pro-only feature requested without the entitlement returns
`403 {"detail": "...", "code": "pro_required", "feature": "<feature key>"}`.

| status | code | when |
|---|---|---|
| 429 | `rate_limited` | too many requests (also login lockout); `Retry-After` header |
| 429 | `daily_upload_limit` / `daily_analysis_limit` | plan quota per rolling 24 h; `Retry-After` |
| 409 | `too_many_pending` | the user already has the maximum number of sessions waiting |
| 503 | `server_busy` | the global analysis queue is full; `Retry-After` |
| 413 | `upload_too_large` / `storage_quota` / `body_too_large` | upload over `MAX_UPLOAD_MB`, user storage full, JSON body too big |
| 422 | `unsupported_video` / `video_unreadable` / `video_too_long` / `video_resolution` / `field_too_long` | upload rejected |

Other users' sessions, shots, corrections and media answer `404` (never `403`).

## Plans and entitlements (freemium-ready, no billing in the beta)

Feature keys:

| key | free | pro |
|---|---|---|
| `upload_analysis` | yes | yes |
| `session_history` | yes (unlimited) | yes |
| `basic_insights` (attempts, makes, misses, uncertain, make %) | yes | yes |
| `shot_review` (corrections) | yes | yes |
| `form_metrics` (per-shot elbow/knee/release proxies) | no | yes |
| `trends` (multi-session charts) | no | yes |
| `shot_clips` (per-shot review clips, annotated video) | no | yes |
| `advanced_insights` | no | yes |

User plan resolution (server side, `server/app/entitlements.py`):
`plan = "pro"` if `user.plan_override == "pro"` or `BETA_ALL_PRO=true` (default
true) or `trial_ends_at > now`; otherwise `"free"`. A future billing webhook only
sets `plan_override` / `trial_ends_at`.

## Auth and account

- `POST /auth/signup` `{email, password, display_name, birth_year, consent_analysis: true, consent_training: bool}` → `201 {token, user}`.
  Rejects age < 13 (computed from `birth_year` as `current_year - birth_year`, <13 → 422 `"You must be 13 or older to join the beta."`) and `consent_analysis != true` (422). Password 8 to 128 chars. Email (trimmed, lower-cased) unique (409). `display_name` 1 to 60 chars.
- `POST /auth/login` `{email, password}` → `{token, user}`; 401 `"Wrong email or password."` on bad credentials (same text for unknown emails); 429 `rate_limited` after too many attempts.
- `POST /me/password` `{current_password, new_password}` → `{token, user}`. Every token issued before (bearer and media) stops working; use the returned token.
- `GET /me/limits` → `{"limits": {"uploads_per_day", "analyses_per_day", "max_pending", "max_video_s", "storage_mb", "max_upload_mb"}, "used": {"uploads_today", "analyses_today", "pending", "storage_mb"}}`.
- `GET /me` → `user`.
- `PATCH /me` `{display_name?, consent_training?}` → `user`.
- `DELETE /me` → `204`. Deletes the user, sessions, labels, stored files.

`user` object:

```json
{
  "id": "uuid", "email": "a@b.c", "display_name": "Asahi",
  "created_at": "...", "consent_training": false,
  "plan": "pro", "plan_source": "beta" ,
  "trial_ends_at": null,
  "entitlements": {"upload_analysis": true, "form_metrics": true, "...": true}
}
```

`plan_source` is one of `beta`, `trial`, `override`, `free`.

- `GET /meta/plans` → `{"plans": [{"id": "free", "name": "Free", "features": [...]}, {"id": "pro", "name": "Pro", "features": [...]}], "beta_all_pro": true}`.

## Sessions

Status lifecycle: `uploaded` → `preview_ready` (setup preview done) →
`queued` → `processing` → `done` | `failed`. A failed preview goes to `failed`.

- `GET /sessions/upload-check` → `200 {"ok": true, "limits", "used"}`, or the same 409/413/429/503 the upload would get right now. Call it before sending a large file.
- `POST /sessions` multipart: `file` (MP4/MOV/WebM video, ≤ `MAX_UPLOAD_MB`, default 500, ≤ the plan's duration limit, default 10 min, ≤ 4K), optional `title` (≤ 120 chars), `camera_position` (`side|behind|baseline|front|other`), `orientation` (`landscape|portrait`), `notes` (≤ 500 chars). → `201 session` with status `uploaded`; the server builds the setup preview in the background. Sessions left `uploaded`/`preview_ready` for 24 h expire (status `failed`, raw video deleted).
- `GET /sessions` → `{"sessions": [session_summary...]}` newest first.
- `GET /sessions/{id}` → `session` (full detail, see below).
- `GET /sessions/{id}/preview` → when status ≥ `preview_ready`:
  `{"frame_url": "...jpg", "frame_w": 1280, "frame_h": 720, "fps": 30.0, "duration_s": 37.1, "proposed_hoop": {"x1":..,"y1":..,"x2":..,"y2":..} | null, "proposal_reason": "text"}`; `409` before that.
- `POST /sessions/{id}/analyze` `{"hoop": {"x1","y1","x2","y2"} | null}` in full-frame pixel coords. `hoop` set = user confirmed (or drew) the hoop → outcomes can be made/missed. `null` = skip; outcomes stay `uncertain` (the app must say so). Invalid box → 422 with the validator message. → `202 session` (status `queued`).
  Also accepted for `done` / `failed` sessions while the raw video still exists; otherwise `409` (upload it again). See Retention.
- `DELETE /sessions/{id}` → `204`.
- `GET /sessions/{id}/events`: not in v1; the app polls `GET /sessions/{id}` every 3 s while `queued|processing` (`progress` 0..1).

`session_summary`:

```json
{
  "id": "uuid", "title": "Tuesday shootaround", "created_at": "...",
  "status": "done", "progress": 1.0, "error": null,
  "duration_s": 37.1, "thumbnail_url": "...jpg | null",
  "stats": {"attempts": 7, "made": 3, "missed": 2, "uncertain": 2,
             "make_pct": 60.0, "judged": 5, "corrected": 1, "to_review": 1} | null
}
```

`make_pct` = made / (made + missed) × 100 over judged shots, `null` when 0
judged. `stats` use the user's corrections when present (a corrected shot counts
by its corrected label; `not_a_shot` removes it from attempts).

`session` = `session_summary` plus:

```json
{
  "camera_position": "side", "orientation": "landscape", "notes": "",
  "hoop_confirmed": true,
  "raw_video_retained": false,
  "insights": [{"id": "make_rate", "text": "...", "metric": "make_pct", "value": 60.0, "evidence_level": "beta_estimate"}],
  "shots": [shot...],
  "annotated_video_url": "... | null (pro: shot_clips)",
  "locked_features": ["form_metrics"]
}
```

`shot`:

```json
{
  "shot_id": 1, "release_time_s": 3.4, "release_frame": 102,
  "outcome": "made|missed|uncertain", "outcome_confidence": 0.62,
  "reason": "plain-language reason from the pipeline",
  "correction": "made|missed|not_a_shot|cant_tell | null",
  "final_outcome": "made|missed|uncertain|not_a_shot",
  "thumbnail_url": "...jpg | null",
  "clip_url": "...mp4 | null (pro: shot_clips)",
  "form": {"elbow_angle_deg": 92.1, "knee_flexion_deg": 41.0, "release_height_ratio": 1.2, "...": null} | null (pro: form_metrics)
}
```

`form` values are not all numbers: `shooting_side`, `knee_bend_category`,
`follow_through_status`, `threshold_basis` and `notes` are strings (or `null`),
and `feedback_tags` / `descriptive_tags` are lists of strings. Clients must not
assume every value is numeric.

Values are `null` when unknown; never 0 for missing.

## Corrections (labels / training data)

- `PUT /sessions/{id}/shots/{shot_id}/correction` `{"label": "made|missed|not_a_shot|cant_tell", "note": "optional, ≤ 500 chars"}` → updated `shot`.
- `DELETE /sessions/{id}/shots/{shot_id}/correction` → `204`.
- `POST /sessions/{id}/missed-shot` `{"time_s": 12.3, "label": "made|missed"}` → `201` (user reports a shot the app did not detect; stored as a label with `is_attempt=1`, `label_source=app_user_missed`).
  Body: `{"id", "time_s", "label", "is_attempt": 1}`. Safe to repeat: a report within 0.5 s of an existing one is the same shot, so it only changes that shot's `label` (same `id` and original `time_s`).
- `DELETE /sessions/{id}/missed-shot?time_s=12.3` → `204`. Removes the report nearest to `time_s` within 0.5 s; also `204` when there is none.
- `session` lists them in `reported_shots`: `[{"id", "time_s", "label", "created_at"}]`.

Labels are stored per user/session and exported by
`python -m server.export_labels --out labels/` into the existing
`labels/<session_id>/attempts.csv` schema (`attempt_id, release_frame,
rim_cross_frame, is_attempt, outcome_label (make|miss|not_determinable),
shot_type, net_present, camera_position, orientation, fps, labeler,
label_source`) **only for users with `consent_training=true`**.

## Trends (pro: `trends`)

- `GET /trends?limit=30` → `{"points": [{"session_id", "date", "attempts", "made", "missed", "make_pct"}], "totals": {"sessions", "attempts", "made", "missed", "make_pct"}}`. Totals are free (`basic_insights`) via `GET /me/summary` → `{"sessions", "attempts", "made", "missed", "make_pct", "streak_days", "best_streak", "rest_days", "streak_kept_today"}`.
- `GET /me/summary?tz=America/New_York&goal=50`: `streak_days` counts the player's calendar days in a row that had one session of 10 or more attempts (`not_a_shot` shots do not count), ending today or yesterday. Today never breaks it. `goal` (30, 50 or 100; anything else means 50) is the player's daily shot goal: a day whose sessions add up to it keeps the streak (even if no one session had 10) and banks a rest day, up to 2 (`rest_days`), and a missed day inside a streak spends one and still counts as a streak day. `best_streak` is the longest run so far, `streak_kept_today` whether today already counts. The rules live in `server/app/streaks.py`. `tz` is an optional IANA time zone name; missing or invalid means UTC, never an error.

## Analytics

- `POST /events` `{"name": "app_open|upload_started|upload_finished|preview_confirmed|preview_skipped|session_viewed|shot_corrected|share_tapped", "props": {}}` → `204`. Stored in an `events` table for beta metrics. Unknown names → 422; props ≤ 2 KB of JSON.

## Admin

- `GET /admin/stats` with `Authorization: Bearer <ADMIN_TOKEN>` (or `X-Admin-Token`) → users, sessions by status, queue depth, events by name over 7 days, disk usage. 404 when `ADMIN_TOKEN` is not configured, 401 with a wrong token.

## Media

- `GET /media/{session_id}/{path}?t=...` serves derived files (preview frame, thumbnails, shot clips, annotated video). Raw uploaded video is never served.

## Retention

Raw video is deleted after analysis unless the user has `consent_training=true`
(then kept under `storage/training/` for retraining). When a preview or an
analysis fails, the raw video is deleted at once; with `consent_training=true`
it stays up to 24 h so the analysis can be run again. Withdrawing consent
deletes the raw videos kept because of it. Derived artifacts (CSVs, metrics,
clips, the full annotated video) are kept until the session or account is deleted.

Media links start with `PUBLIC_BASE_URL` when it is set, otherwise with the
address the server sees in the request. Behind an HTTPS proxy or tunnel, set it.
