# Airball (All Net AI)

The app is called **Airball**. The repository and the server still use the earlier name, All Net AI.

Film your shooting, mark the rim, and go through the session shot by shot. There are two ways to use it:

- **On the phone, with no account or server ("Your shots").** Film in the app or choose a video. On Android the app finds the shots, plays each one in slow motion close on the rim, and calls it **made** or **missed**. It asks you about the ones it can't tell. The phone can be handheld. The videos stay on the phone.
- **With the full pipeline on a computer or server.** Upload a session and get each detected attempt with a review clip, 2D form measurements (elbow and knee angle, release height, follow-through, drift) and a call of **made**, **missed** or **uncertain**.

You can correct any call, and the session stats update.

The project is an Expo app for Android, iPhone and web, a FastAPI server with an analysis worker, and a Python vision pipeline that also runs on its own in Streamlit.

![Release frame of one shot, with the shooter's release point, the corridor toward the hoop, the hoop box and the scoring zone drawn on it](assets/release_frame_shot_001.jpg)

## Where it stands (checked 27 December 2026)

**Makes and misses are now called, but there is no accuracy figure for new courts yet.** The rules were built and checked on the same 19 real shots (6 makes, 13 misses): three clips, one gym, one shooter. Expect lower numbers elsewhere.

With our trained ball and rim detector and a rim confirmed by hand, the full pipeline gives:

| What happened | Result |
|---|---|
| Real shots found | 19 of 19 |
| False attempts (dribbling, walking, pump fakes) | 0 |
| Makes called "made" | 4 of 6 |
| Misses called "missed" | 10 of 13 |
| Wrong calls (a make called missed, or the reverse) | 0 |
| Left "uncertain" | 5 (2 makes, 3 misses) |

The Android app uses its own, lighter version. [Its results, and how these were measured](#results-so-far).

**The trained model is not in this repository.** Without it, a fresh clone or Docker build falls back to orange colour detection, which rarely finds the ball near the rim, and an Android build leaves every call to the player.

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

This is the full pipeline. "Your shots" on the phone does not use the server; its code is listed in the table below.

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

With a confirmed rim and the trained ball model, attempts are taken from the ball track instead: an attempt opens when the ball is seen above the rim, and the release is searched back along the ball's path (`src/analysis/ball_first.py`).

| Area | Where |
|---|---|
| Pipeline entry point | `src/pipeline/run.py` |
| Pose and shooter region (MediaPipe) | `src/vision/pose_tracker.py`, `person_roi.py` |
| Ball and hoop detection (RF-DETR through ONNX Runtime, optional YOLO, colour fallback) | `src/vision/ball_hoop_detector.py`, `rfdetr_backend.py` |
| Hoop choice, zones and calibration | `src/vision/hoop_selection.py`, `hoop_zones.py`, `setup_preview.py` |
| Attempts and form | `src/analysis/ball_first.py`, `shot_detector.py` (from arm motion, the fallback), `form_analyzer.py` |
| Ball track and outcomes | `src/analysis/ball_tracker.py`, `release_link.py`, `make_miss_detector.py` |
| On-phone shot finding and calls | `mobile/src/film/`, `mobile/modules/rim-scan/` (Android only) |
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

`ffmpeg` on the PATH is recommended so that clips play on phones. Set `SECRET_KEY` to keep logins valid across restarts. See [`server/README.md`](server/README.md) for configuration and [`mobile/README.md`](mobile/README.md) for running on a phone and building the Android app.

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

CI runs these tests, type-checks and builds the client, and drives the web build through sign-up, upload, rim confirmation, results and a correction in a real browser against the mock API. That browser test covers the client, not the vision pipeline. A separate workflow builds the Android app and walks through it on an emulator, with a stand-in for the private ball detector.

## Results so far

Full reports: [ball and rim detector](training/results/2026-12-18_trained_rfdetr.txt), [make/miss rules](training/results/2026-12-18_make_miss_rim_rules.txt) and [shots from the ball](training/results/2026-12-24_ball_first_attempts.txt).

**Finding the ball near the rim.** On 59 sampled frames with the ball near the rim:

| Detector | Ball found |
|---|---|
| RF-DETR Small, fine-tuned on public basketball images | 55 of 59 |
| RF-DETR Small, stock COCO weights | 41 of 59 |
| Orange colour detection (the fallback) | 1 of 59 |

These labels were not made by a person. The one labeller was an AI reviewing enlarged crops, as the [17 December report](training/results/2026-12-17_pretrained_rfdetr_vs_hsv.txt) states. Frames from the same clip are also correlated, so treat the gap between detectors as more informative than the exact rates.

**Calling makes and misses, full pipeline.** Scored on saved ball tracks with the current rules:

| Clip | Real shots | Makes called right | Misses called right | Uncertain | False attempts |
|---|---|---|---|---|---|
| Horizontal 2 | 7 | 2 of 2 | 4 of 5 | 1 | 0 |
| Horizontal V | 5 | 1 of 1 | 4 of 4 | 0 | 0 |
| Vertical 1 | 7 | 1 of 3 | 2 of 4 | 4 | 0 |
| Total | 19 | 4 of 6 | 10 of 13 | 5 | 0 |

An AI reviewer judged the outcomes by eye. The project owner then confirmed two corrections, both from make to miss, so earlier reports list 8 makes and 11 misses.

**What changed since 18 December.** Then, no makes were recognised, 2 real shots were not found and there were 11 false attempts.

- The confirmed box is now treated as the rim itself. Before, it was trimmed so much that balls dropping through the net fell outside it.
- A shot now starts from the ball reaching the rim, not from arm motion. This removed the false attempts and found the 2 missing shots.
- A "made" becomes "uncertain" when the ball falls past the net at close to free-fall speed, because it probably passed in front of or behind it. This check rests on one real example.

**On the phone (Android).** The app looks for movement around the rim, then runs a smaller version of the ball detector on those moments. On the same 19 shots:

| Camera | Found | Called right | Wrong calls | Left to the player |
|---|---|---|---|---|
| Still | 17 | 15 | 0 | 2 |
| Simulated shake, 4 versions | 17 each | 9 to 10 | 0 | 7 to 8 |

These were measured on a computer, and the rules were tuned on these clips too. Real handheld video has not been scored yet, and neither has speed on a real phone.

**About the older demo media.** The [animated demo](assets/demo_annotated.gif), [demo clip](assets/demo_annotated_clip.mp4) and [shot 5 debug image](assets/shot_005_debug.jpg) come from an earlier run that estimated 6 makes and 1 uncertain. The later check, with one label since corrected, found 2 makes and 5 misses on what appears to be the same 7-attempt clip. Do not trust the make counts and shooting percentage drawn on them.

## Validation rules

- `uncertain` is preferred over an unsupported make or miss. If the hoop is not confirmed, every shot is uncertain by design.
- Missing values are never treated as zero.
- Pose metrics are 2D proxies, not 3D biomechanics. No measurement is given in inches without calibration.
- Any accuracy claim must name the dataset, split method, sample size, metric definition and uncertainty policy.
- User corrections are feedback, not ground truth, until a reviewer has checked them.

## Limitations

- There is no accuracy figure for new courts, players or cameras. Check the calls before relying on a shooting percentage.
- The trained detector is not distributed here. Without it, the full pipeline relies on orange colour and rarely finds the ball near the rim, and the phone app makes no calls.
- The rim box has to be tight. A box 5 pixels off in these small videos can cause wrong calls.
- On a hoop with no net, the full pipeline can mark makes as uncertain.
- Finding and calling shots on the phone works on Android only. On iPhone and the web, you mark the shots in "Your shots" yourself.
- If two hoops are in view, the full pipeline looks for the one that balls fall past, but it can pick wrong or give up. Confirm or draw the rim.
- The full pipeline expects one shooter in frame, a fixed camera and reasonable light. The phone app follows the rim when the camera moves, but needs a still camera when there is only a bare wall behind the hoop.
- With a confirmed rim and the trained ball model, an attempt is a ball tracked to the rim. A shot whose ball is never tracked above the rim is missed (a very short airball, for example). Without either, attempts come from arm motion alone, and dribbling, walking and pump fakes can be picked up.
- Long videos are slow. The Streamlit app has a "Max frames" control.

## Next steps

1. Film and label shots on several new courts, keep them out of tuning, and report false-make rate, recall and uncertain rate on them.
2. Test the Android app on real phones: speed, handheld video, and hoops without a net.
3. Reduce the shots left uncertain without adding wrong calls.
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
