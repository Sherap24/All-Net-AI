# Basketball All Net AI

A research-minded basketball training assistant. Give it a phone or webcam video of a shooting session and it will:

- track the shooter with **MediaPipe Pose** and group pose events into **shot attempts**,
- measure **2D form proxies** per shot (elbow and knee angle, release height, follow-through, drift),
- track the **ball** (orange HSV fallback or an optional YOLO model) and the **hoop** (automatic rim estimate or a manual box),
- estimate each outcome as **made / missed / uncertain**, preferring `uncertain` over a wrong call,
- save reviewable evidence per session: CSVs, a metrics JSON, a text report, debug images and an annotated video.

> **Status: working research prototype, not a finished product.** Makes and misses are heuristic estimates, not verified ground truth. No accuracy figure is claimed yet (see [Validation](#validation-and-honesty-rules)).

![Annotated session demo](assets/demo_annotated.gif)

[Full demo clip (MP4)](assets/demo_annotated_clip.mp4)

| Release frame with hoop, scoring zone and release corridor | Per-shot debug image | Body movement path |
|---|---|---|
| ![release](assets/release_frame_shot_001.jpg) | ![debug](assets/shot_005_debug.jpg) | ![path](assets/movement_path.png) |

Demo media comes from one 37-second practice clip analysed with a manually placed hoop: 7 grouped shot attempts, 6 estimated makes and 1 uncertain. These are the app's estimates and have not been checked against hand labels.

## Quick start

**Windows (one click):** double-click `run_app.bat`. On first run it creates `.venv`, installs the requirements and opens the app in your browser.

**Manual (any OS):**

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows
# source .venv/bin/activate       # macOS / Linux
pip install -r requirements.txt
streamlit run app.py
```

Use Python 3.10 to 3.12. MediaPipe is pinned to `0.10.21`: it still ships the legacy `mp.solutions.pose` API this project uses, and the older `<0.10.15` releases are no longer installable from PyPI.

### Using the app

1. Upload your own practice video (a fixed camera that sees the shooter and the hoop works best).
2. Check the **setup preview**. Confirm the automatic hoop or draw a manual hoop box. Makes and misses are withheld until a hoop is confirmed.
3. Click **Run analysis** and review the results and the saved session folder.

Each run writes `sessions/session_YYYYMMDD_HHMMSS/` containing `pose_keypoints.csv`, `shot_attempts.csv`, `shot_form_metrics.csv`, `ball_hoop_detections.csv`, `ball_tracks.csv`, `shot_outcomes.csv`, `metrics.json`, `summary_report.txt`, `movement_path.png`, `annotated_video.mp4` and debug images.

## Beta app (server, web and mobile)

- `server/`: FastAPI API plus analysis worker. Sign-up with a 13+ age gate and separate consents (analysis, optional model training), upload, hoop confirmation, results, shot corrections that become training labels, trends, rate limits and quotas. Contract: `server/API.md`.
- `mobile/`: Expo (React Native) app for iPhone, Android and the web. During the beta every user gets Pro; plans and entitlements are already in place for freemium later.
- `deploy/`: one-container deployment for $0 (Oracle Cloud Always Free or your own PC with a Cloudflare tunnel).

Outcomes in the app are labelled beta estimates, and `uncertain` is always shown.

## How it works

```
video -> pose tracking -> shot candidates -> grouped attempts -> form metrics
      \-> ball + hoop detection -> ball track -> release link -> make / miss / uncertain
                                                   \-> reports, CSVs, annotated video
```

| Area | Module |
|---|---|
| UI and orchestration | `app.py` |
| Pose and shooter ROI | `src/vision/pose_tracker.py`, `person_roi.py` |
| Ball and hoop detection | `src/vision/ball_hoop_detector.py`, `hoop_selection.py`, `hoop_zones.py` |
| Setup preview and calibration | `src/vision/setup_preview.py`, `src/storage/calibration_profiles.py` |
| Shots and form | `src/analysis/shot_detector.py`, `form_analyzer.py` |
| Ball track and outcomes | `src/analysis/ball_tracker.py`, `release_link.py`, `make_miss_detector.py` |
| Reports and storage | `src/reporting/`, `src/storage/session_store.py` |

## Validation and honesty rules

- `uncertain` is preferred over an unsupported make or miss. In a clip where the hoop could not be confirmed, every shot is reported as uncertain by design.
- Missing values are never treated as zero.
- Pose metrics are 2D proxies, not 3D biomechanics, and no inch-based measurement is reported without calibration.
- Any future accuracy claim must name the dataset, split method, sample size, metric definition and uncertainty policy.

Run the tests (48 currently pass):

```bash
python -m pytest -q
```

## Related work and what we learned

A short survey of similar projects (sources below) shaped the roadmap:

- Typical pipelines detect ball and rim, link the ball into a trajectory and decide make or miss from the path relative to the hoop. A recent Roboflow write-up also calibrates scale from the rim's known 18 inch diameter and uses drop speed to judge shots hidden by the net.
- Published numbers are mostly detector mAP or very small test sets, so honest per-session make/miss precision, recall and uncertain rate would stand out.
- The form literature is inconsistent and small-sample, so this project reports each shooter's own consistency instead of a single "correct" angle.

## Roadmap

1. Build a hand-labelled, held-out evaluation set split by session, and report false-make rate, recall and uncertain rate.
2. Use a permissively licensed detector (for example RF-DETR, Apache-2.0) fine-tuned for ball and rim, with a Kalman or physics gap filler.
3. Rim-width calibration for scale, and a trajectory-derived entry angle.
4. Per-shooter consistency reports (mean and spread of elbow and knee angle at set point and release).
5. Framing warnings (rim cut off, ball lost), one-tap confirmation of uncertain shots, then on-device processing for a public release.

## Limitations

- One shooter in frame, fixed camera, reasonable light.
- Pose is 2D; ball tracking falls back to orange colour and can fail on other balls or backgrounds.
- Automatic rim detection is a colour and shape heuristic and can be rejected or wrong. Confirm it, or draw the hoop box.
- Long videos are slow; use the "Max frames" control.

## Sources

- [Roboflow: AI basketball shot evaluator](https://roboflow.com/blog/how-to-build-an-ai-basketball-shot-evaluator)
- [chonyy/basketball-shot-detection](https://github.com/chonyy/basketball-shot-detection)
- [Stanford CS231n 2024: few-shot basketball outcome prediction](https://cs231n.stanford.edu/2024/papers/scoring-with-few-shots-applying-few-shot-learning-to-basketball-.pdf)
- [MDPI: kinematics of made vs missed shots](https://mdpi.com/2673-7078/2/3/28)
- [Noah Basketball: shot arc and the 45/11 idea](https://noahbasketball.com/blog/the-art-and-science-of-45/11)

## License

MIT, see `LICENSE`. Use only video you have the right to record and share.
