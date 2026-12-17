TRAINING THE BASKETBALL / RIM / BACKBOARD DETECTOR (PHASE 3) - STEP BY STEP
==========================================================================

Goal: train an RF-DETR detector on free cloud GPUs, get back an ONNX file and an
honest metrics report. Cost target: $0. Hard cap if you ever pay: $30 total.

Files in this folder (all under training/):
  DATASETS.txt             which public datasets, licences, attribution, risks
  build_dataset.py         downloads + merges + de-duplicates + splits (also embedded in the notebook)
  train_rfdetr_kaggle.ipynb  the notebook you upload to Kaggle (or Colab)
  make_notebook.py         regenerates the notebook (only needed if you edit the scripts)
  extract_frames.py        pulls training frames out of YOUR videos
  eval_detector.py         tests a model on YOUR footage; compares with the old orange-HSV detector
  requirements-train.txt   pinned packages (for a local or RunPod environment)
  selftest_pipeline.py     developer self-test (synthetic data; proves plumbing, says nothing about accuracy)

Everything below marked "ESTIMATE" is a guess that has NOT been measured on a real GPU
by us. The notebook's smoke test measures the real number for you.


PART 1 - ONE-TIME SETUP (about 30 minutes)
------------------------------------------

1. Roboflow account (free): https://roboflow.com -> sign up.
   Get the key: Settings -> "Roboflow API" (or "API Keys") -> copy the PRIVATE API key.
   Treat it like a password. Never paste it into the notebook cells; use a Secret (step 4).

2. Make the two un-downloadable datasets downloadable (recommended; skip for a first test).
   Follow DATASETS.txt section 4 (Fork -> Create New Version, no preprocessing, no
   augmentation). Write down "<workspace>/<project>/<version>" for each fork.
   Without this, you can only download: Hooper v6 (ball + hoop) and the 64-image AIxCross
   sample. That is enough to prove the pipeline but gives almost no backboard data.

3. Kaggle account (free): https://www.kaggle.com -> sign up, then verify your phone number
   (Settings -> Phone verification). Kaggle requires this before it turns on GPUs and internet
   access for notebooks.
   Facts checked 2026-12-16: free GPU is about 30 hours per week, one session can run up to
   12 hours, the only free GPU choice is "T4 x2" (the P100 option is retired), and
   /kaggle/working keeps up to 20 GB. The two T4s do NOT combine into one big GPU; the
   notebook uses one of them.

4. Create the notebook on Kaggle:
   a. kaggle.com -> Create -> New Notebook.
   b. File -> Import Notebook -> upload training/train_rfdetr_kaggle.ipynb.
   c. Right-hand "Session options" panel (names may differ slightly in the current UI):
        Accelerator: GPU T4 x2
        Internet: On
   d. Add-ons -> Secrets -> Add secret. Label: ROBOFLOW_API_KEY   Value: your key.
      Make sure it is switched ON (attached) for this notebook.
   e. Open the first code cell (CONFIG). If you forked datasets in step 2, edit:
        SOURCES   = "basketball_and_rim,freddy_basketball_shot,hooper_detection_v6,aixcross_rim_backboard"
        OVERRIDES = {"basketball_and_rim": "<workspace>/<project>/<version>",
                     "freddy_basketball_shot": "<workspace>/<project>/<version>",
                     "aixcross_rim_backboard": "<workspace>/<project>/<version>"}
      (the three forks; Hooper stays as is).


PART 2 - SMOKE TEST (about 15-30 minutes of GPU time, ESTIMATE)
---------------------------------------------------------------

Leave SMOKE_TEST = True. Click Run All.

What it does: downloads a few hundred images, trains 1 epoch at your real batch size and
resolution, evaluates, exports ONNX, writes a zip. It proves:
  * the GPU is found and your batch size fits in memory,
  * the secret and the downloads work,
  * checkpoints, ONNX export and the metrics report work.
It prints, near the end of the training cell:
  "Speed projection ... ~N min per epoch for 25000 train images"  and
  "Peak GPU memory ... GB of ... GB".
Use those two numbers:
  * If peak memory is above ~90% of the GPU, set BATCH_SIZE = 2 and GRAD_ACCUM = 8
    (same effective batch). If it still fails, RESOLUTION = 576.
  * Pick EPOCHS so that  EPOCHS x (minutes per epoch)  is under about 9 hours for one session
    (leave slack; Kaggle stops a session at 12 hours).
The projection comes from a tiny run, so treat it as rough (and probably pessimistic).

Before spending the real hours, LOOK at the "label audit sheet" the data cell shows
(all sheets are also saved in the audit/ folder of the release zip). Check: are boxes tight, are balls missing
labels, do "rim" boxes include the net? If the Hooper "hoop" boxes include the net, set
HOOP_AS = "drop" (see DATASETS.txt risk R2).

Our unmeasured guess (ESTIMATE, not a promise): RF-DETR Small at 640 px on one T4 might need
roughly 15-40 minutes per epoch for ~25,000 training images. With the free 30 GPU-hours per
week that is on the order of 40-100 epochs-worth of compute in total, enough for a first
public-data stage plus a later owner-data fine-tune. The smoke test replaces this guess with
a measured number.


PART 3 - THE REAL RUN
---------------------

1. In the CONFIG cell set SMOKE_TEST = False and EPOCHS to your chosen number.
2. Kaggle: top right "Save Version" -> "Save & Run All (Commit)". Pick the GPU in the
   advanced settings. It keeps running with your browser closed. The notebook has a time
   limit (12 h per session).
3. When it finishes, open the version's Output tab:
     bb_detector_release.zip   <- download this
     run/last.ckpt             <- only needed if you want to continue training later
4. If the session is stopped before finishing (time limit or a crash), nothing is lost
   except the current epoch: last.ckpt is saved every epoch. To continue:
     Output tab -> "New Dataset" from the run/ folder (private) -> open the notebook ->
     Add Input -> that dataset -> Run again. The notebook finds last.ckpt and resumes. Keep
     MODEL_SIZE, RESOLUTION and CLASSES the same (it refuses to resume otherwise).

Stop rules: if the validation mAP printed each epoch has not improved for EARLY_STOP_PATIENCE
epochs, training stops early on its own. That is expected and fine.


PART 4 - WHAT YOU GET AND HOW TO READ IT
----------------------------------------

bb_detector_release.zip contains:
  rfdetr-small.onnx (or -medium)   the model for the app (see PART 4b)
  checkpoint_best_total.pth        PyTorch weights (for more training / eval_detector.py)
  training_summary.json            versions, config, dataset counts, metrics, export checks
  metrics.csv                      per-epoch training/validation numbers
  build_report.json, manifest.csv, class_mapping_report.csv, ATTRIBUTION.txt   data provenance
  audit/                           contact sheets of labelled images with boxes drawn

In training_summary.json -> evaluation -> subsets look at:
  test_owner_holdout   your own footage from sessions never seen in training. THIS is the number
                       that means something about your gym. It exists only if you supplied owner
                       labels and holdout sessions.
  test_public          public images. Optimistic: the same videos can appear on both sides of a
                       split, so do NOT quote it as the accuracy.
  null                 means "undefined, no ground truth of that kind", never zero.
  AP_small / recall for small objects are reported separately, because the ball is small.
This measures the DETECTOR (does it find ball/rim/backboard), not make/miss accuracy.
Any accuracy claim needs: dataset name, split method, sample size, metric definition and
uncertainty (the report gives Wilson 95% intervals for recall).

Next, on your own PC (Windows, repo root) test it on your own labelled frames (ideally the holdout
session's JPGs, which the model has never seen):
  .\.venv\Scripts\python.exe training\eval_detector.py --model <path to .onnx> --frames <folder of labelled JPGs> --labels <your COCO labels>.json --out-dir tmp\eval_run
(labels are matched to images by file name, so use --frames, not --video, when you pass --labels.
 The repo's .venv does NOT currently have onnxruntime: either "pip install onnxruntime" into a
 separate environment, or use a separate training environment (requirements-train.txt) which has it.
 For a .pth checkpoint instead of .onnx add --model-size small; that path needs rfdetr.)
It reports ball recall vs your labels, small-object recall, CPU milliseconds per frame, and the
same numbers for the current orange-HSV fallback so you can see if the new model is really better.
Add --video <clip> alone (no --labels) to time the model on a whole clip.


PART 4b - PUT THE MODEL IN THE APP
----------------------------------

1. Copy rfdetr-small.onnx to  models\rfdetr_ball_rim.onnx  and class_names.json (from the same
   zip) to  models\class_names.json . The app and scripts\run_pipeline.py pick up
   models\rfdetr_ball_rim.onnx automatically (it wins over an old YOLO .pt). Or type any .onnx path
   into the sidebar "Detector model path" box, or pass --model to run_pipeline.py.
2. The app needs onnxruntime (now in requirements.txt): .\.venv\Scripts\pip install -r requirements.txt
3. What the app does with it (src/vision/rfdetr_backend.py):
     * full-frame pass, plus a second pass on a full-resolution crop around the rim when the rim is
       known (locked in the setup preview or typed in the sidebar). Small balls near the rim are where
       the full-frame pass loses them;
     * ball threshold 0.15 inside the rim zone, 0.35 elsewhere; rim/backboard 0.35;
     * a ball box under 0.6 confidence on pixels that did not move since the last frame is dropped
       (stops static orange things such as wall pads and the scoreboard);
     * HSV stays as the explicit fallback only on frames where the model finds no ball, and the
       session report records which method found it (ball_detection_method = rfdetr / ...).
4. Before trusting it, compare it with HSV on a real clip:
     .\.venv\Scripts\python.exe training\compare_on_video.py --video "<clip>.mp4" --model models\rfdetr_ball_rim.onnx --hoop-box x1,y1,x2,y2 --stride 2 --out-dir tmp\compare
   This gives detection rates (not recall) and contact sheets you check by eye.

No trained model yet? The stock COCO RF-DETR Small (Apache-2.0) already finds a basketball as
"sports ball" and works with all of the above for the ball (it has no rim class). To make it:
     pip install "rfdetr[onnx]==1.13.2"   (separate environment)
     python -c "import rfdetr; rfdetr.RFDETRSmall().export(output_dir='models/coco')"
     copy models\coco\rfdetr-small.onnx models\rfdetr_ball_rim.onnx   (no class_names.json: COCO names are used)


PART 5 - USING YOUR OWN FOOTAGE (this is what makes it good)
------------------------------------------------------------

1. Pull frames from a clip (uniform + motion near the rim; --hoop-box is x1,y1,x2,y2 in pixels):
     .\.venv\Scripts\python.exe training\extract_frames.py --video "<clip>.mp4" --out tmp\owner_frames --hoop-box 445,93,476,106
   You get JPGs plus frames_manifest.csv (video hash + frame index per image).
2. Label them in CVAT (https://www.cvat.ai, free tier) or Label Studio with exactly these classes:
   basketball, rim, backboard. Export "COCO 1.0".
3. Upload to Kaggle as a private dataset ("bb-owner-labels"): the COCO json, frames_manifest.csv
   and the JPGs (an images/ folder).
4. In the notebook CONFIG:
     OWNER_DIR = "/kaggle/input/bb-owner-labels"
     HOLDOUT_SESSIONS = "<session id of a whole video/day you will never train on>"
   Session ids are the part of the frame file name before "__" (for example the video file name).
   Holdout sessions go ONLY to the test split. Keep at least one whole session as holdout, from a
   different day or court than the training sessions if you can.
5. Stage idea: first train on public data; then rerun with PRETRAIN_WEIGHTS pointing at the first
   stage's checkpoint_best_total.pth (attach it as a Kaggle dataset), SKIP_BEST_EPOCHS = 1, and a
   smaller LR (for example 5e-5), with your own labels included.


PART 6 - IF FREE GPU RUNS OUT (hard cap: $30 total)
----------------------------------------------------

Free options first:
  * Kaggle quota resets weekly. Wait, then resume (Part 3 step 4).
  * Google Colab free tier (T4): upload the same notebook, add ROBOFLOW_API_KEY under the key icon
    (Secrets), Runtime -> T4 GPU. Colab does not publish its limits and can disconnect; set
    USE_GOOGLE_DRIVE = True so checkpoints survive. The notebook detects Colab automatically.
    (The Colab path is written but was only tested on CPU here, not on Colab itself.)

Paid, only if needed. Prices read from the providers' pages on 2026-12-16; they change, so
re-check before buying:
  RunPod (pay per hour while a pod is running; stop or delete the pod when finished!):
      RTX 4090: community $0.34/h, secure $0.89/h      L4: community $0.44/h, secure $0.69/h
  Modal (Starter plan: no monthly fee and $30 of free compute credit per month): T4 about $0.54/h,
      L4 about $0.74/h. Modal needs different launch code from this notebook (not provided).
Budget arithmetic for the $30 cap: $30 / $0.89 per hour = about 33 hours on a secure RTX 4090;
$30 / $0.34 = about 88 hours at the community price. Plan for at most ~25 hours at the secure price
so a mistake cannot exceed the cap. Set the provider's spend limit / auto-top-up OFF, and prepay only
a small amount (for example $10) at a time.
Using the notebook on RunPod (UNTESTED): start a PyTorch pod, open JupyterLab, upload the notebook,
set the environment variable ROBOFLOW_API_KEY in the pod settings, run it exactly as on Kaggle. On
such a machine the notebook keeps its files in a folder next to itself. A 4090 has 24 GB, so you can
raise BATCH_SIZE (for example 8, GRAD_ACCUM 2).


TROUBLESHOOTING
---------------

"No GPU found"                 Kaggle: Session options -> Accelerator -> GPU T4 x2, then restart the session.
"ROBOFLOW_API_KEY not found"   Add the secret (Part 1 step 4d) and make sure its switch is on for this notebook.
Download error / HTTP 402/403  The fork/version does not exist or you are out of Roboflow free credits.
                               Remove that source from SOURCES and carry on, or fork again next month.
CUDA out of memory             BATCH_SIZE = 2, GRAD_ACCUM = 8; then RESOLUTION = 576.
"rfdetr X installed but Y pinned"  Session > Restart, run again. Do not change the pin casually.
"Cannot resume: ... changed"   Keep MODEL_SIZE / RESOLUTION / CLASSES identical, or start a fresh run.
No last.ckpt ever appears      CHECKPOINT_INTERVAL must be greater than 1 (the notebook enforces this).
Out of disk on /kaggle/working Each archived checkpoint is ~0.5 GB. Delete old checkpoint_*.ckpt in Output
                               (not last.ckpt) before a big run, or raise CHECKPOINT_INTERVAL.


RULES TO KEEP (from AGENTS.md)
------------------------------
* Do not describe any number as "accuracy" without naming the dataset, split, sample size, metric and
  uncertainty. The public-split numbers are not your accuracy.
* The detector's make/miss behaviour is a different, later validation (docs/VALIDATION_PROTOCOL.md).
* Keep the ATTRIBUTION.txt with any model or data you share.
* Only RF-DETR Small and Medium are allowed (Apache-2.0). Do not use Ultralytics YOLO (AGPL) or the
  Roboflow-PML sizes (Atto/Femto/Pico/XL/2XL) in anything you ship.
