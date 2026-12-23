# All Net AI beta backend

FastAPI API + background analysis worker for the mobile beta. The contract the
app is written against is [`API.md`](API.md). The analysis itself is the
existing `src/` pipeline (the same code the Streamlit app runs).

```
mobile app ──HTTP──> FastAPI (server/app)  ──jobs in DB──> worker (inline thread or `python -m server.worker`)
                         │                                      │
                         └── SQLite / Postgres                  └── src/ pipeline → CSVs, metrics.json, clips
                         └── storage (local disk; S3/R2 later)  ←── ffmpeg H.264 transcode, thumbnails
```

## Run locally

```bash
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r server/requirements.txt pytest httpx
export SECRET_KEY=dev-only-change-me                 # Windows: set SECRET_KEY=...
uvicorn server.app.main:app --reload --port 8000
```

`ffmpeg` on the PATH is recommended (clips are re-encoded to H.264 so phones and
browsers can play them). Without it, `pip install imageio-ffmpeg` also works;
with neither, clips are served as OpenCV wrote them (mp4v), which iOS may not play.

Smoke test with curl:

```bash
B=http://localhost:8000/api/v1
TOKEN=$(curl -s -X POST $B/auth/signup -H 'content-type: application/json' \
  -d '{"email":"me@example.com","password":"password123","display_name":"Me","birth_year":2000,"consent_analysis":true,"consent_training":false}' \
  | python -c 'import sys,json;print(json.load(sys.stdin)["token"])')
SID=$(curl -s -X POST $B/sessions -H "Authorization: Bearer $TOKEN" \
  -F file=@assets/demo_annotated_clip.mp4 | python -c 'import sys,json;print(json.load(sys.stdin)["id"])')
curl -s $B/sessions/$SID/preview -H "Authorization: Bearer $TOKEN"        # 409 until preview_ready
curl -s -X POST $B/sessions/$SID/analyze -H "Authorization: Bearer $TOKEN" \
  -H 'content-type: application/json' -d '{"hoop":{"x1":430,"y1":70,"x2":516,"y2":166}}'
curl -s $B/sessions/$SID -H "Authorization: Bearer $TOKEN"                # poll until status=done
```

OpenAPI docs: <http://localhost:8000/docs>.

## Environment variables

| var | default | notes |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./data/allnet.db` | `postgres://` / `postgresql://` URLs are accepted (psycopg 3 driver) |
| `STORAGE_DIR` | `./data/storage` | raw uploads, derived media, artifacts |
| `ENV` | `development` | `production` turns on the safety checks below (the Docker image sets it) |
| `SECRET_KEY` | random per start (dev only) | **required in production** (≥ 32 chars); see "Security and limits" |
| `BETA_ALL_PRO` | `true` | everyone gets Pro during the beta |
| `TRIAL_DAYS` | `0` | >0 gives new signups a Pro trial (`trial_ends_at`) once `BETA_ALL_PRO=false` |
| `MAX_UPLOAD_MB` | `500` | 413 above this |
| `MAX_FRAMES` | unset (all) | extra cap on frames analysed per video (the plan's duration limit also caps it) |
| `WORKER_INLINE` | `true` | run the job thread inside the API process |
| `ALLOWED_ORIGINS` | `*` in development, none in production | comma-separated web origins (`CORS_ORIGINS` is the old name) |
| `PUBLIC_BASE_URL` | request URL | base for media URLs; set it behind any HTTPS proxy or tunnel, or the links are `http://` |
| `AUTH_TOKEN_TTL_S` | 30 days | bearer token lifetime |
| `MEDIA_TOKEN_TTL_S` | 2 hours | `?t=` media token lifetime (scoped to one session) |
| `WORKER_POLL_S` | `1.0` | idle poll interval |
| `JOB_STALE_S` | `900` | a claimed job with no heartbeat for this long is re-queued |
| `YOLO_MODEL_PATH` | unset | optional detector weights (defaults to `models/basketball_yolo.pt` if present) |

## How a session flows

1. `POST /sessions` stores the upload at `sessions/<id>/raw/` (never served) → `uploaded`.
2. Worker builds the setup preview (`build_setup_preview`): one display frame,
   a thumbnail, the proposed hoop (or `null` + reason, plus an additive
   `starting_box` to prefill the editor) → `preview_ready`.
3. `POST /analyze {"hoop": box|null}` validates with `validate_hoop_box` → `queued`.
4. Worker runs the pipeline exactly like the Streamlit "confirm hoop and lock"
   path: `make_locked_calibration(video_sha256, preview_w, preview_h, box, proposal)`
   passed as `locked_calibration`, `manual_hoop_box=None`, `auto_hoop_confirmed=False`,
   sidebar defaults. `hoop: null` locks nothing, so every outcome stays `uncertain`.
   Progress is written to the DB; then CSVs are parsed into shot objects
   (NaN → `null`), per-shot thumbnails are cut at the release frame, the
   per-shot review clips and annotated video are transcoded to H.264.
5. Retention: the raw video is deleted unless the user has `consent_training=true`
   (then moved to `training/<id>/`). A failed job deletes it at once (with the
   consent it stays up to 24 h for a re-run). Withdrawing consent (`PATCH /me`) deletes those copies.

Stats, insights and Pro gating are computed on read, so corrections apply immediately.

## Tests

```bash
python -m pytest -q                       # fast; pipeline is faked in server tests
python -m pytest -m slow -q -s            # real end-to-end on assets/demo_annotated_clip.mp4 (~15 s)
TEST_DATABASE_URL=postgresql://user:pw@localhost/allnet_test python -m pytest -q server/tests
```

## Deploy (single container)

```bash
docker build -t allnet-api .
docker run -p 8000:8000 -v allnet-data:/data \
  -e SECRET_KEY=$(openssl rand -hex 32) -e PUBLIC_BASE_URL=https://api.example.com allnet-api
```

* The image runs one uvicorn process with the inline worker; data lives in the
  `/data` volume (`sqlite:////data/allnet.db`, `/data/storage`).
* Works on any host that runs a container with a persistent disk (Fly.io volume,
  Render disk, Railway volume, a small VM). For Postgres set `DATABASE_URL`.
* Keep `--workers 1` while `WORKER_INLINE=true`. To scale, run the API with
  `WORKER_INLINE=false` and one or more `python -m server.worker` processes that
  share the same database **and storage volume** (or add the S3/R2 adapter first).
* Analysis is CPU-bound (MediaPipe): the 14 s demo clip takes ~24 s on 4 vCPUs,
  roughly 1.7x real time, one job at a time per worker.
* **Memory:** the worker streams frames from the file on disk (`process_video`
  with `reopen_frames`, like `run_video_file`): it decodes the video once for
  analysis and once to render the annotated video, keeping only the frames the
  per-shot clips need (JPEG-compressed). Peak RSS for the whole analysis of
  `assets/demo_annotated_clip.mp4` (420 frames, 848x478) went from 955 MB to
  518 MB; memory no longer grows with clip length the way it did. A run cut short
  by `MAX_FRAMES` or the duration limit is reported in the session
  (`analysis.truncated` and a `partial_analysis` insight).

## Export labels for retraining

```bash
python -m server.export_labels --out labels/
```

Writes `labels/<session_id>/attempts.csv` (columns = `src.eval.labels.LABEL_COLUMNS`)
and `meta.json` for sessions of users with `consent_training=true` only. Rows
keep `label_source=app_user_correction|app_user_missed`; they are user feedback,
not `manual_label` ground truth, so `src.eval` refuses to load them as an
evaluation set until a reviewer promotes them. `labeler` is `app_user:<user id>`
(no email or name).

## Security and limits

The beta runs as one container on a free or very cheap machine (e.g. a 4-core
ARM Oracle Cloud Always Free VM, or a 2 vCPU Hugging Face Space), behind an
HTTPS reverse proxy (Caddy) or a Cloudflare tunnel. The server protects itself:
everything below is in-process (no Redis) and configured by environment
variables.

### Production checklist

```bash
ENV=production                       # the Docker image sets this
SECRET_KEY=$(openssl rand -hex 32)   # required: the server refuses to start without a strong key
ADMIN_TOKEN=$(openssl rand -hex 24)  # optional: enables /api/v1/admin/stats
PUBLIC_BASE_URL=https://api.example.com   # media URLs use https behind the proxy
TRUST_PROXY_HEADERS=true             # only when the proxy/tunnel is the only way in
MAX_UPLOAD_MB=100                    # behind a Cloudflare tunnel (free plan caps bodies at 100 MB)
```

With `ENV=production` the server **refuses to start** when `SECRET_KEY` is
missing, shorter than 32 characters, a known placeholder or low-entropy, when
`ALLOWED_ORIGINS` contains `*`, or when `ADMIN_TOKEN` is set but shorter than 24
characters. `/docs`, `/redoc` and `/openapi.json` are off unless `ENABLE_DOCS=true`.

### Environment variables

| var | default | what it does |
|---|---|---|
| `ENV` | `development` | `production` enables the checks above, HSTS, no docs, no default CORS |
| `SECRET_KEY` | random (dev only) | signs bearer and media tokens |
| `ENABLE_DOCS` | `true` in dev, `false` in production | OpenAPI docs at `/docs` |
| `ALLOWED_ORIGINS` | `*` in dev, empty in production | CORS allow-list (the native app needs none; list web origins) |
| `ADMIN_TOKEN` | unset (admin route answers 404) | `Authorization: Bearer <token>` or `X-Admin-Token` for `/api/v1/admin/stats` |
| `TRUST_PROXY_HEADERS` | `false` | use `CF-Connecting-IP`, else the right-most `X-Forwarded-For` entry, as client IP |
| `AUTH_TOKEN_TTL_S` | `2592000` (30 days) | bearer token lifetime; a password change (`POST /me/password`) invalidates older tokens |
| `MEDIA_TOKEN_TTL_S` | `7200` (2 h) | `?t=` media token lifetime; scoped to one session |
| `MAX_JSON_BODY_KB` | `64` | body limit for every non-upload request (413) |
| `MAX_UPLOAD_MB` | `500` | upload body limit, enforced while streaming (413) |
| `RATE_LIMIT_ENABLED` | `true` | master switch for the limits below |
| `RATE_LIMIT_SIGNUP` | `5/hour` | `POST /auth/signup` per client IP |
| `RATE_LIMIT_LOGIN` | `10/15min` | `POST /auth/login` per IP (all attempts) and per email (failed attempts; lockout message) |
| `RATE_LIMIT_API` | `120/min` | every other `/api/v1` call, per user (per IP when signed out) |
| `RATE_LIMIT_EVENTS` | `60/min` | `POST /events` per user |
| `RATE_LIMIT_MEDIA` | `300/min` | `/media/...` per user |
| `MAX_QUEUE` | `10` | global cap on sessions `uploaded` + `queued` + `processing`; beyond it uploads and analyze calls get `503 server_busy` |
| `JOB_TIMEOUT_MIN` | `30` | wall-clock limit per analysis job; the session is marked failed |
| `MAX_JOB_ATTEMPTS` | `2` | a job that was interrupted (restart, OOM kill) this many times is failed instead of retried |
| `ABANDONED_UPLOAD_HOURS` | `24` | raw videos of sessions left `uploaded`/`preview_ready` (or `failed`, with training consent) this long are deleted |
| `MAX_VIDEO_PIXELS` | `8294400` (4K) | larger frames are rejected (422 `video_resolution`) |
| `BETA_QUOTA_PLAN` | `free` | quota tier for users who are Pro only because of `BETA_ALL_PRO` |
| `QUOTA_<PLAN>_UPLOADS_PER_DAY` | free `5`, pro `10` | accepted uploads per rolling 24 h (deleting a session does not give it back) |
| `QUOTA_<PLAN>_ANALYSES_PER_DAY` | free `10`, pro `20` | analysis runs (incl. re-runs) per rolling 24 h |
| `QUOTA_<PLAN>_MAX_PENDING` | free `2`, pro `3` | sessions waiting (`uploaded`/`preview_ready`/`queued`/`processing`) per user |
| `QUOTA_<PLAN>_MAX_VIDEO_MIN` | `10` | longest video accepted; frames analysed are also capped to it |
| `QUOTA_<PLAN>_STORAGE_MB` | free `2048`, pro `5120` | files kept per user |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | (Docker CMD) proxies uvicorn trusts for `X-Forwarded-*` |

`<PLAN>` is `FREE` or `PRO`; the defaults live in `server/app/entitlements.py`
(`PLAN_QUOTAS`). `GET /api/v1/me/limits` shows a user their limits and usage.

### What the server does

* **Rate limits** (`server/app/ratelimit.py`): sliding window, thread-safe, in
  memory (reset on restart). Keyed by user id when the token is valid, else by
  client IP. Over the limit: `429 {"detail", "code": "rate_limited"}` with `Retry-After`.
* **Uploads** (`server/app/uploads.py`): quotas and the queue cap are checked
  *before* the body is read (`GET /sessions/upload-check` runs the same checks so
  the app can ask before sending a big file). The multipart body is streamed to a
  random file name under `STORAGE_DIR/tmp` and aborted as soon as it passes
  `MAX_UPLOAD_MB`, whatever `Content-Length` said. The first bytes must be an
  MP4/MOV (`ftyp`) or WebM/MKV (EBML) container. OpenCV then decodes a frame and
  reads size, fps and length (ffprobe fallback for the duration): unreadable,
  too long or too large videos get a clear `422`. The client's file name is only
  a label; files are stored as `sessions/<uuid>/raw/<random>.<ext>`.
* **Jobs** (`server/app/worker.py`): one at a time; frames analysed are capped by
  `MAX_FRAMES` and the duration quota; a job past `JOB_TIMEOUT_MIN` is stopped
  and the session marked failed; ffmpeg runs from an argument list with
  timeouts. At start-up the inline worker re-queues jobs left by a dead process
  (failing them after `MAX_JOB_ATTEMPTS`). Every 10 minutes it deletes raw
  videos of abandoned sessions, stale temp files, and session folders older than an
  hour that have no row in the database (skipped when the database has no users,
  which usually means a wrong `DATABASE_URL`). Restore database and storage backups together.
* **Auth**: scrypt passwords (8 to 128 characters), NFKC + lower-case emails, one
  generic login error, constant-time comparisons, tokens carry a `token_version`
  (bumped by `POST /me/password`), deleted accounts' tokens stop working.
  Every session, shot, correction and media route checks ownership (404 for
  other users' ids).
* **HTTP**: `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`,
  `X-Frame-Options: DENY`, a `default-src 'none'; sandbox` CSP, `Cache-Control:
  no-store` on JSON, HSTS in production. JSON bodies over `MAX_JSON_BODY_KB` get
  413; titles ≤ 120, notes and correction notes ≤ 500, display names ≤ 60
  characters; analytics event names are an allow-list with props ≤ 2 KB.
* **Logs** never contain passwords; `?t=` media tokens are redacted from access logs.

### Beta metrics

```bash
curl -s -H "Authorization: Bearer $ADMIN_TOKEN" https://api.example.com/api/v1/admin/stats | python -m json.tool
```

Users (total, new, active), sessions by status, queue depth, average processing
time, event counts by name over the last 7 days (including the server's own
`server_upload` / `server_analysis`), and disk usage. `/health` stays a cheap
`{"status": "ok"}`.

### Reverse proxy notes

* **Caddy**: `api.example.com { request_body { max_size 500MB }  reverse_proxy allnet:8000 }`.
  Caddy sets `X-Forwarded-For`; set `TRUST_PROXY_HEADERS=true` only if port 8000
  is not reachable from the internet directly. Strip a client-sent
  `CF-Connecting-IP` (`request_header -Cf-Connecting-Ip`) when you are not behind Cloudflare.
* **Cloudflare tunnel**: Cloudflare sets `CF-Connecting-IP`; the free plan caps
  request bodies at 100 MB, so set `MAX_UPLOAD_MB=100`.
  Set `PUBLIC_BASE_URL` to the tunnel address; see `deploy/cloudflared.md`.

## Not done yet (TODO)

* S3/R2 storage adapter (`server/app/storage.py`), Alembic migrations (`db.py`
  uses `create_all` plus a small add-missing-columns step).
* Email verification, password reset (by email).
* Billing: a webhook would only set `plan_override` / `trial_ends_at`.
