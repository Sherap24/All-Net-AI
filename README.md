# Airball (All Net AI)

The app is called **Airball**. The repository and the server still use the earlier name, All Net AI.

Film a shooting session on your phone, confirm where the rim is, and get the session back shot by shot: each detected attempt with a review clip, 2D form measurements (elbow and knee angle, release height, follow-through, drift) and a call of **made**, **missed** or **uncertain**. You can correct any call, and the session stats update.

It is a FastAPI server with an analysis worker, an Expo app for web, iPhone and Android, and a Python vision pipeline that also runs on its own in Streamlit.

![Release frame of one shot, with the shooter's release point, the corridor toward the hoop, the hoop box and the scoring zone drawn on it](assets/release_frame_shot_001.jpg)

## Where it stands (checked 18 December 2026)

**Make detection does not work yet.** With our trained ball and rim detector and a rim confirmed by hand, the pipeline was checked on 19 real shots:

| What happened | Result |
|---|---|
| Misses called "missed" | 9 of 11 |
| Makes called "made" | **0 of 8** |
| Wrong calls (a make called missed, or the reverse) | 0 |
| Real shots left "uncertain" | 8 (7 makes, 1 miss) |
| Real shots with no attempt detected | 2 (1 make, 1 miss) |
| False attempts (dribbling, walking, pump fakes) | 11, all marked "uncertain" |

This is a small first read, not an accuracy figure: three clips, one gym, one shooter, and an AI reviewer instead of a person. [What was measured and why makes fail](#results-so-far).

**The trained model is not in this repository.** A fresh clone or Docker build falls back to orange colour detection, which left all 7 attempts uncertain on the one clip where it was compared.

## Try it

**Click through the app with canned data.** This needs Node 22.13 or newer, and no Python or model. The shots and numbers are made up by the mock API; no video is analysed.

```bash
cd mobile
npm ci
npm run export:web
npm run mock-api          # leave running: mock API on http://localhost:8000
npm run serve:web         # second terminal, also in mobile/
```

Then open <http://localhost:8081>.

**Run the real pipeline on the clip in this repo.** After the [Python setup](#setup):

```bash
python scripts/run_pipeline.py assets/demo_annotated_clip.mp4 --hoop 430,70,516,166
```

It writes a session folder under `sessions/`. Without the trained model it finds 2 attempts and marks both uncertain. The clip already has an older run's overlay drawn on it, so use it to check that the pipeline runs, not to judge its calls.

## How it works

```mermaid
flowchart TD
    client["Expo client (web, iOS, Android)<br/>mobile/"] -->|"upload, confirmed rim, corrections"| api["FastAPI<br/>server/app"]
    api <--> db[("SQLite or Postgres<br/>sessions, job state, results, corrections")]
    api --> files[("File storage<br/>videos, clips, thumbnails")]
    worker["Analysis worker<br/>server/app/worker.py"] <-->|"claims jobs, writes progress and results"| db
    worker <--> files
    worker --> pipeline["Vision pipeline<br/>src/pipeline/run.py"]
    streamlit["Streamlit app<br/>app.py"] --> pipeline
    db -->|"consented corrections"| export["Label export<br/>server/export_labels.py"]
```

1. **Upload.** The client sends the video to the API, which checks size, type, length and quotas, stores it and records a session.
2. **Confirm the rim.** The worker samples frames and proposes a hoop. The player accepts the box or draws one. Skipping this step leaves every outcome uncertain.
3. **Analyse.** The worker picks up the queued session and runs the same `src/` pipeline as the Streamlit app. By default it is a thread inside the API process; it can also run separately with `python -m server.worker`.
4. **Review the evidence.** The API returns each attempt with its call, reason, form metrics, thumbnail and clip.
5. **Correct.** A player can relabel a shot, mark it as not a shot, or report one that was missed. Stats are computed on read, so corrections count at once. Corrections from users who opted in to training can be exported as labels. They are kept apart from reviewed ground truth. Nothing retrains automatically.

Inside the pipeline:

```
video -> pose tracking -> shot candidates -> grouped attempts -> form metrics
      \-> ball + hoop detection -> ball track -> release link -> made / missed / uncertain
                                                   \-> reports, CSVs, annotated video
```

With a confirmed rim and a trained ball model, attempts are taken from the ball track instead: an attempt opens when the ball is seen above the rim, and the release is searched back along the ball's path (`src/analysis/ball_first.py`).

| Area | Where |
|---|---|
| Pipeline entry point | `src/pipeline/run.py` |
| Pose and shooter region (MediaPipe) | `src/vision/pose_tracker.py`, `person_roi.py` |
| Ball and hoop detection (RF-DETR through ONNX Runtime, optional YOLO, colour fallback) | `src/vision/ball_hoop_detector.py`, `rfdetr_backend.py` |
| Hoop choice, zones and calibration | `src/vision/hoop_selection.py`, `hoop_zones.py`, `setup_preview.py` |
| Attempts and form | `src/analysis/shot_detector.py`, `form_analyzer.py` |
| Ball track and outcomes | `src/analysis/ball_tracker.py`, `release_link.py`, `make_miss_detector.py` |
| Evaluation against labels | `src/eval/`, `scripts/evaluate.py` |
| Detector training | `training/` |
| API contract | [`server/API.md`](server/API.md) |

## Setup

Use Python 3.10 to 3.12. MediaPipe is pinned because the project uses its older `mp.solutions.pose` API.

### Streamlit app

**macOS and Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

**Windows (PowerShell)**

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py
```

On Windows you can also double-click `run_app.bat`, which does the same steps on first run.

In the app, upload a video, confirm or draw the hoop in the setup preview, then click **Run analysis**. A fixed camera that sees both the shooter and the hoop works best. Each run writes `sessions/session_YYYYMMDD_HHMMSS/` with the CSVs, `metrics.json`, a text report, debug images and an annotated video.

### Server and client

With the virtual environment active, from the repo root:

```bash
pip install -r server/requirements.txt
uvicorn server.app.main:app --port 8000
```

Then in a second terminal:

```bash
cd mobile
npm ci
npm run export:web
npm run serve:web         # http://localhost:8081
```

Use `npm run web` instead for a development server.

`ffmpeg` on the PATH is recommended so that clips play on phones. Set `SECRET_KEY` to keep logins valid across restarts. See [`server/README.md`](server/README.md) for configuration and [`mobile/README.md`](mobile/README.md) for running on a phone.

### Docker

The image holds the API, the worker and the web app:

```bash
docker build -t allnet .
docker run -p 8000:8000 -v allnet-data:/data -e SECRET_KEY=$(openssl rand -hex 32) allnet
```

Hosting notes are in [`deploy/README.md`](deploy/README.md).

### Detector model

`*.onnx` and `*.pt` files are git-ignored and the Dockerfile does not copy a `models/` folder. To use RF-DETR, train it with the notebook in `training/` and put the result at `models/rfdetr_ball_rim.onnx`, with `class_names.json` beside it. The app, the server and `run_pipeline.py` then pick it up. [`training/README_TRAINING.txt`](training/README_TRAINING.txt) has the steps. For Docker, mount the folder at `/app/models`.

### Tests

```bash
pip install -r server/requirements.txt pytest httpx
python -m pytest -q
```

CI runs these tests, type-checks and builds the client, and drives the web build through sign-up, upload, rim confirmation, results and a correction in a real browser against the mock API. That browser test covers the client, not the vision pipeline.

## Results so far

Full report: [`training/results/2026-12-18_trained_rfdetr.txt`](training/results/2026-12-18_trained_rfdetr.txt).

**Finding the ball near the rim.** On 59 sampled frames with the ball near the rim:

| Detector | Ball found |
|---|---|
| RF-DETR Small, fine-tuned on public basketball images | 55 of 59 |
| RF-DETR Small, stock COCO weights | 41 of 59 |
| Orange colour detection (the fallback) | 1 of 59 |

These labels were not made by a person. The one labeller was an AI reviewing enlarged crops, as the [17 December report](training/results/2026-12-17_pretrained_rfdetr_vs_hsv.txt) states. Frames from the same clip are also correlated, so treat the gap between detectors as more informative than the exact rates.

**Calling makes and misses.** Outcomes were checked by eye on rim crops by an AI reviewer, not a person.

| Clip | Real shots | Makes | Misses | Real shots detected | False attempts |
|---|---|---|---|---|---|
| Horizontal 2 | 7 | 3 | 4 | 7 | 0 |
| Horizontal V | 5 | 1 | 4 | 5 | 4 |
| Vertical 1 | 7 | 4 | 3 | 5 | 7 |
| Total | 19 | 8 | 11 | 17 | 11 |

**Why makes fail.** The detector is not the main problem. On one made shot the ball is seen in every frame as it drops through the net. The make/miss step treats the confirmed box as a loose box around the hoop and trims 28% off each side. When the box is already tight on the rim, the remaining zone is too narrow and the ball falls just outside it. Treating the box as the rim itself recovered a few makes but lost correct misses, so those rules need tuning against labelled shots.

False and missed attempts come from the pose-based shot detector, not the ball model.

**About the older demo media.** The [animated demo](assets/demo_annotated.gif), [demo clip](assets/demo_annotated_clip.mp4) and [shot 5 debug image](assets/shot_005_debug.jpg) come from an earlier run that estimated 6 makes and 1 uncertain. The later check found 3 makes and 4 misses on what appears to be the same 7-attempt clip. Do not trust the make counts and shooting percentage drawn on them.

## Validation rules

- `uncertain` is preferred over an unsupported make or miss. If the hoop is not confirmed, every shot is uncertain by design.
- Missing values are never treated as zero.
- Pose metrics are 2D proxies, not 3D biomechanics. No measurement is given in inches without calibration.
- Any accuracy claim must name the dataset, split method, sample size, metric definition and uncertainty policy.
- User corrections are feedback, not ground truth, until a reviewer has checked them.

## Limitations

- Makes are not recognised yet, so the shooting percentage is not usable without corrections.
- The trained detector is not distributed here. Without it, ball tracking relies on orange colour and rarely finds the ball near the rim.
- If two hoops are in view, automatic rim selection can be rejected as ambiguous. Confirm or draw the rim.
- It expects one shooter in frame, a fixed camera and reasonable light.
- With a confirmed rim and the trained ball model, an attempt is a ball tracked to the rim. A shot whose ball is never tracked above the rim is missed (a very short airball, for example). Without either, attempts come from arm motion alone, and dribbling, walking and pump fakes can be picked up.
- Long videos are slow. The Streamlit app has a "Max frames" control.

## Next steps

1. Label shot outcomes by hand on a held-out set split by session, then report false-make rate, recall and uncertain rate.
2. Tune the rim-zone rules against those labels so that makes are recognised.
3. Reduce false and missed attempts in the pose-based shot detector.
4. Use rim width for scale and estimate entry angle from the ball's path.
5. Report each shooter's own consistency, and warn about bad framing before analysis.

## Related work and what we learned

A short survey of similar projects (sources below) shaped the plan:

- Typical pipelines detect ball and rim, link the ball into a trajectory and decide make or miss from the path relative to the hoop. A recent Roboflow write-up also calibrates scale from the rim's known 18 inch diameter and uses drop speed to judge shots hidden by the net.
- Published numbers are mostly detector mAP or very small test sets. This project aims to report per-session make/miss precision, recall and uncertain rate instead.
- The form literature is inconsistent and small-sample, so this project reports each shooter's own consistency instead of a single "correct" angle.

## Sources

- [Roboflow: AI basketball shot evaluator](https://roboflow.com/blog/how-to-build-an-ai-basketball-shot-evaluator)
- [chonyy/basketball-shot-detection](https://github.com/chonyy/basketball-shot-detection)
- [Stanford CS231n 2024: few-shot basketball outcome prediction](https://cs231n.stanford.edu/2024/papers/scoring-with-few-shots-applying-few-shot-learning-to-basketball-.pdf)
- [MDPI: kinematics of made vs missed shots](https://mdpi.com/2673-7078/2/3/28)
- [Noah Basketball: shot arc and the 45/11 idea](https://noahbasketball.com/blog/the-art-and-science-of-45/11)

## License

MIT, see `LICENSE`. Use only video you have the right to record and share.
