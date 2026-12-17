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
| `SECRET_KEY` | random per start | **set it in production**, otherwise every token dies on restart |
| `BETA_ALL_PRO` | `true` | everyone gets Pro during the beta |
| `TRIAL_DAYS` | `0` | >0 gives new signups a Pro trial (`trial_ends_at`) once `BETA_ALL_PRO=false` |
| `MAX_UPLOAD_MB` | `500` | 413 above this |
| `MAX_FRAMES` | unset (all) | cap frames analysed per video; see memory note below |
| `WORKER_INLINE` | `true` | run the job thread inside the API process |
| `CORS_ORIGINS` | `*` | comma-separated list |
| `PUBLIC_BASE_URL` | request URL | base for media URLs (set when behind a proxy that rewrites hosts) |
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
   (then moved to `training/<id>/`). Withdrawing consent (`PATCH /me`) deletes those copies.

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
  -e SECRET_KEY=$(openssl rand -hex 32) -e MAX_FRAMES=2700 allnet-api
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
* **Memory:** the pipeline keeps every decoded frame in memory for the annotated
  video and clips (~1.2 MB per 848x478 frame, ~6 MB per 1080p frame). A 60 s
  1080p clip needs several GB. Set `MAX_FRAMES` (e.g. 2700 = 90 s at 30 fps) and
  size the machine accordingly; a truncated run is reported in the session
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

## Not done yet (TODO)

* S3/R2 storage adapter (`server/app/storage.py`), Alembic migrations (`db.py` uses `create_all`).
* Rate limiting, email verification, password reset.
* Cleanup of raw uploads for sessions abandoned at `preview_ready`.
* Billing: a webhook would only set `plan_override` / `trial_ends_at`.
