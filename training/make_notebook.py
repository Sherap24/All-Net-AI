"""Generate training/train_rfdetr_kaggle.ipynb.

The notebook is generated (not hand-edited) so that the embedded copy of
build_dataset.py always matches the file next to this script.

    python training/make_notebook.py            # writes training/train_rfdetr_kaggle.ipynb

Uses nbformat when installed, otherwise writes the same structure as plain JSON
(nbformat 4.4, no cell ids). Both outputs are re-loaded and checked.
"""

from __future__ import annotations

import base64
import hashlib
import json
import sys
import textwrap
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "train_rfdetr_kaggle.ipynb"
NOTEBOOK_VERSION = "1.0"
RFDETR_PIN = "1.13.2"

CELLS = []  # (kind, tags, source)


def md(text: str, tags=()):
    CELLS.append(("markdown", list(tags), textwrap.dedent(text).strip("\n")))


def code(text: str, tags=()):
    CELLS.append(("code", list(tags), textwrap.dedent(text).strip("\n")))


# --------------------------------------------------------------------------------------
md(
    """
    # Basketball All Net AI - detector training (RF-DETR Small/Medium)

    Trains a **basketball / rim / backboard** detector, then reports honest metrics and exports ONNX.
    Runs on **Kaggle** (free, T4) or **Colab** (free T4) with no code changes.

    **How to use (first time):**
    1. Kaggle: *Settings -> Accelerator -> GPU T4 x2*, *Internet -> On*, *Add-ons -> Secrets* -> add `ROBOFLOW_API_KEY`.
    2. Leave `SMOKE_TEST = True` in the config cell and run everything. This is a short dry run on a few hundred images. It checks GPU memory at your batch size, measures speed, and proves export works.
    3. Read the "Speed projection" printed at the end of training. Set `EPOCHS` so the real run fits your free GPU hours.
    4. Set `SMOKE_TEST = False` and run again (Kaggle: *Save Version -> Save & Run All*, it keeps running with your browser closed).
    5. Download `bb_detector_release.zip` from the Output panel.

    **Honesty rules baked in:** metrics are computed on the held-out test split with pycocotools; a metric with no ground-truth
    objects is reported as `null` (never `0`); public-split scores are labelled optimistic; owner-holdout scores are reported
    separately; nothing here is a make/miss accuracy, only detector quality.

    Only the Apache-2.0 RF-DETR sizes (Small, Medium) are allowed here. Do not switch to Atto/Femto/Pico/XL/2XL (Roboflow PML licence) or to Ultralytics (AGPL).
    """
)

code(
    f"""
    # ===== CONFIG: the only cell you normally edit =====
    NOTEBOOK_VERSION = "{NOTEBOOK_VERSION}"
    SMOKE_TEST = True            # True = tiny dry run (1 epoch, a few hundred images). False = the real run.
    ALLOW_CPU = False            # only for testing the notebook without a GPU; real training needs a GPU

    # --- model / training (RF-DETR Small and Medium are the Apache-2.0 sizes) ---
    RFDETR_VERSION = "{RFDETR_PIN}"   # pinned; the checkpoint/ONNX layout was verified against this version
    INSTALL = True               # pip install the pinned rfdetr (Kaggle/Colab). Set False if already installed.
    MODEL_SIZE = "small"         # "small" or "medium"
    RESOLUTION = 640             # must be a multiple of 32. Larger helps the small ball, costs memory and time.
    BATCH_SIZE = 4               # images per step. Effective batch = BATCH_SIZE * GRAD_ACCUM.
    GRAD_ACCUM = 4
    EPOCHS = 20                  # set from the smoke-test speed projection
    LR = 1e-4
    LR_ENCODER = 1.5e-4
    EARLY_STOP_PATIENCE = 6
    SKIP_BEST_EPOCHS = 0         # use 1-2 when PRETRAIN_WEIGHTS is itself an already fine-tuned checkpoint
    CHECKPOINT_INTERVAL = 10     # MUST stay > 1: with 1, rfdetr writes no last.ckpt and resume is impossible
    NUM_WORKERS = 2
    SEED = 42
    PRETRAIN_WEIGHTS = None      # None = default COCO weights. Or a .pth path to continue from an earlier stage.
    RESUME = True                # continue from last.ckpt if one is found (own output or an attached Kaggle dataset)

    # --- data ---
    DATA_MODE = "roboflow_build" # "roboflow_build": download + merge public data here. "prebuilt": use a dataset you made.
    PREBUILT_DATASET_DIR = None  # prebuilt mode: folder containing train/ valid/ test/. None = auto-find under /kaggle/input
    CLASSES = "basketball,rim,backboard"
    # Sources downloadable WITHOUT forking: hooper_detection_v6 (ball + hoop), aixcross_rim_backboard (only 64 images in v1).
    # After you fork+generate versions of the others on roboflow.com, add them to SOURCES and OVERRIDES (see DATASETS.txt).
    SOURCES = "hooper_detection_v6,aixcross_rim_backboard"
    OVERRIDES = {{}}               # e.g. {{"basketball_and_rim": "my-workspace/basketball-and-rim/1"}}
    MAX_PER_SOURCE = {{"hooper_detection_v6": 10000}}   # cap huge sources so an epoch stays affordable
    HOOP_AS = "rim"              # Hooper's "hoop" boxes may include the net; use "drop" if the audit sheets show that
    # Owner labels (CVAT / Label Studio COCO export + extract_frames.py output), uploaded as a Kaggle dataset:
    OWNER_DIR = None             # folder with the COCO json (+ frames_manifest.csv, images/), e.g. "/kaggle/input/bb-owner-labels"
    OWNER_IMAGES_DIR = None
    HOLDOUT_SESSIONS = ""        # owner sessions used ONLY for the final test, e.g. "park_2027_01_03"
    OWNER_VALID_SESSIONS = ""
    AUDIT_SHEET_IMAGES = 120     # contact sheets with boxes drawn, to eyeball label quality before you spend GPU hours

    # --- evaluation / export ---
    EVAL_FLOOR = 0.01            # score floor used for AP (COCO AP needs low-confidence detections)
    EVAL_MAX_IMAGES = 3000       # random sample cap per subset (the sample size is reported)
    RECALL_THRESHOLDS = (0.3, 0.5)
    FULL_TRAIN_IMAGES_ESTIMATE = 25000   # only used by the smoke-test speed projection
    USE_GOOGLE_DRIVE = False     # Colab only: keep checkpoints on your Drive so they survive a disconnect

    # --- smoke-test overrides (applied automatically) ---
    MAX_IMAGES = None
    if SMOKE_TEST:
        EPOCHS = 1
        MAX_IMAGES = 400
    """,
    tags=["config"],
)

code(
    """
    import base64, csv, contextlib, hashlib, importlib, importlib.metadata as importlib_metadata, io, json, os
    import platform, random, shlex, shutil, subprocess, sys, time, zlib
    from datetime import datetime, timezone
    from pathlib import Path

    os.environ.setdefault("NO_ALBUMENTATIONS_UPDATE", "1")
    ON_KAGGLE = Path("/kaggle/working").exists()
    ON_COLAB = "COLAB_RELEASE_TAG" in os.environ or "COLAB_GPU" in os.environ

    if ON_COLAB and USE_GOOGLE_DRIVE:
        from google.colab import drive
        drive.mount("/content/drive")
        WORK = Path("/content/drive/MyDrive/bb_all_net_ai")
    elif os.environ.get("BB_NB_WORK"):
        WORK = Path(os.environ["BB_NB_WORK"])
    elif ON_KAGGLE:
        WORK = Path("/kaggle/working")          # persisted output (20 GB limit)
    elif ON_COLAB:
        WORK = Path("/content/bb_work")
    else:
        WORK = Path.cwd() / "nb_work"
    DATA_ROOT = Path(os.environ.get("BB_NB_DATA", "/tmp/bb_data" if (ON_KAGGLE or ON_COLAB) else str(WORK / "data")))
    OUTPUT_DIR = WORK / ("run_smoke" if SMOKE_TEST else "run")   # smoke and real runs never share checkpoints
    EXPORT_DIR = OUTPUT_DIR / "export"
    for d in (WORK, DATA_ROOT, OUTPUT_DIR):
        d.mkdir(parents=True, exist_ok=True)
    print("work:", WORK, "| data scratch:", DATA_ROOT, "| output:", OUTPUT_DIR)


    def sh(cmd, check=True):
        # Run a command (string via the shell, or an argument list without one) and stream its output into the cell.
        print("$", cmd if isinstance(cmd, str) else subprocess.list2cmdline([str(c) for c in cmd]), flush=True)
        if isinstance(cmd, str):
            proc = subprocess.Popen(cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        else:
            proc = subprocess.Popen([str(c) for c in cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        for line in proc.stdout:
            print(line, end="", flush=True)
        rc = proc.wait()
        if check and rc != 0:
            raise RuntimeError(f"command failed with exit code {rc}: {cmd}")
        return rc


    def sha256_file(path, chunk=1 << 20):
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for block in iter(lambda: f.read(chunk), b""):
                h.update(block)
        return h.hexdigest()


    def get_secret(name):
        if os.environ.get(name):
            return os.environ[name]
        try:
            from kaggle_secrets import UserSecretsClient
            return UserSecretsClient().get_secret(name)
        except Exception:
            pass
        try:
            from google.colab import userdata
            return userdata.get(name)
        except Exception:
            return None


    assert RESOLUTION % 32 == 0, "RESOLUTION must be a multiple of 32"
    assert CHECKPOINT_INTERVAL > 1, "CHECKPOINT_INTERVAL must be > 1 (1 disables last.ckpt, so resume would not work)"
    assert MODEL_SIZE in ("small", "medium"), "only the Apache-2.0 sizes are allowed"
    """
)

code(
    """
    if INSTALL:
        sh(f'"{sys.executable}" -m pip install -q "rfdetr[train,onnx,augment]=={RFDETR_VERSION}"')
    import rfdetr
    RFDETR_INSTALLED = importlib_metadata.version("rfdetr")
    print("rfdetr", RFDETR_INSTALLED)
    if RFDETR_INSTALLED != RFDETR_VERSION:
        raise RuntimeError(f"rfdetr {RFDETR_INSTALLED} installed but {RFDETR_VERSION} pinned. Restart the session and rerun, "
                           "or change RFDETR_VERSION knowingly (checkpoint names and APIs can differ between versions).")
    try:
        import albumentations  # noqa: F401
        HAS_ALBUMENTATIONS = True
    except ImportError:
        HAS_ALBUMENTATIONS = False
    # rfdetr resizes without antialiasing when trained through the albumentations pipeline, with it otherwise.
    # Inference must use the same setting or boxes/scores shift slightly.
    RESIZE_ANTIALIAS = not HAS_ALBUMENTATIONS
    print("albumentations available:", HAS_ALBUMENTATIONS, "| predict antialias =", RESIZE_ANTIALIAS)

    import torch
    HAS_CUDA = torch.cuda.is_available()
    GPU_NAME = torch.cuda.get_device_name(0) if HAS_CUDA else None
    print("torch", torch.__version__, "| cuda", torch.version.cuda, "| gpu:", GPU_NAME)
    if HAS_CUDA:
        total_gb = torch.cuda.get_device_properties(0).total_memory / 1e9
        print(f"GPU 0 memory: {total_gb:.1f} GB. {torch.cuda.device_count()} GPU(s) visible; training uses GPU 0 only (two T4s do not pool memory).")
    elif not ALLOW_CPU:
        raise RuntimeError("No GPU found. Kaggle: Settings -> Accelerator -> GPU T4 x2. Colab: Runtime -> Change runtime type -> T4 GPU.")
    else:
        print("WARNING: running on CPU (ALLOW_CPU=True). Only meaningful as a plumbing test.")
    """,
    tags=["install"],
)

# --------------------------------------------------------------------------------------
BUILD_SRC = (HERE / "build_dataset.py").read_bytes()
BUILD_SHA = hashlib.sha256(BUILD_SRC).hexdigest()
b64 = base64.b64encode(zlib.compress(BUILD_SRC, 9)).decode("ascii")
b64_lines = "\n".join(f'    "{b64[i:i + 96]}"' for i in range(0, len(b64), 96))

md(
    """
    ## Data

    `roboflow_build` mode downloads the public datasets, remaps classes to basketball/rim/backboard, removes near-duplicates,
    splits by group (never per frame) and writes COCO `train/valid/test`. The next cell is a generated copy of
    `training/build_dataset.py` (checksum printed) so this notebook works without the repository.
    """
)

code(
    f"""
    # Generated from training/build_dataset.py by training/make_notebook.py. Do not edit here.
    _BUILD_DATASET_B64 = (
    {b64_lines}
    )
    BUILD_DATASET_SHA256 = "{BUILD_SHA}"
    _src = zlib.decompress(base64.b64decode(_BUILD_DATASET_B64))
    assert hashlib.sha256(_src).hexdigest() == BUILD_DATASET_SHA256, "embedded build_dataset.py is corrupted"
    TOOLS_DIR = WORK / "tools"
    TOOLS_DIR.mkdir(exist_ok=True)
    BUILD_DATASET_PY = TOOLS_DIR / "build_dataset.py"
    BUILD_DATASET_PY.write_bytes(_src)
    print("build_dataset.py sha256", BUILD_DATASET_SHA256[:16], "->", BUILD_DATASET_PY)
    """
)

code(
    r"""
    def dataset_stats(ds):
        out = {}
        for split in ("train", "valid", "test"):
            p = Path(ds) / split / "_annotations.coco.json"
            if not p.exists():
                out[split] = None
                continue
            d = json.loads(p.read_text(encoding="utf-8"))
            cats = {c["id"]: c["name"] for c in d["categories"]}
            boxes = {n: 0 for n in cats.values()}
            small = {n: 0 for n in cats.values()}
            for a in d["annotations"]:
                n = cats.get(a["category_id"])
                if n is None:
                    continue
                boxes[n] += 1
                area = a.get("area") or (a["bbox"][2] * a["bbox"][3])
                if area < 32 * 32:
                    small[n] += 1
            out[split] = {"images": len(d["images"]), "boxes": boxes, "boxes_area_lt_32x32": small}
        return out


    def find_prebuilt(root):
        root = Path(root)
        hits = []
        for depth in ("", "*", "*/*", "*/*/*"):
            hits += [p.parent.parent for p in root.glob(f"{depth}/train/_annotations.coco.json".lstrip("/"))]
        return sorted(set(hits))


    def make_subset(src, dst, n_train, n_other):
        # Small copy of a prebuilt dataset for the smoke test (first N images per split, deterministic).
        shutil.rmtree(dst, ignore_errors=True)
        for split, n in (("train", n_train), ("valid", n_other), ("test", n_other)):
            sp = Path(src) / split / "_annotations.coco.json"
            if not sp.exists():
                continue
            d = json.loads(sp.read_text(encoding="utf-8"))
            imgs = sorted(d["images"], key=lambda i: i["file_name"])[:n]
            keep = {i["id"] for i in imgs}
            (Path(dst) / split).mkdir(parents=True, exist_ok=True)
            for i in imgs:
                shutil.copy2(Path(src) / split / i["file_name"], Path(dst) / split / i["file_name"])
            d["images"] = imgs
            d["annotations"] = [a for a in d["annotations"] if a["image_id"] in keep]
            (Path(dst) / split / "_annotations.coco.json").write_text(json.dumps(d), encoding="utf-8")
        for name in ("manifest.csv", "build_report.json", "ATTRIBUTION.txt"):
            if (Path(src) / name).exists():
                shutil.copy2(Path(src) / name, Path(dst) / name)
        return Path(dst)


    if DATA_MODE == "prebuilt":
        if PREBUILT_DATASET_DIR:
            DATASET_DIR = Path(PREBUILT_DATASET_DIR)
        else:
            found = find_prebuilt("/kaggle/input") if ON_KAGGLE else []
            if not found:
                raise RuntimeError("DATA_MODE='prebuilt' but no folder with train/_annotations.coco.json was found. "
                                   "Add your dataset under Input, or set PREBUILT_DATASET_DIR.")
            DATASET_DIR = found[0]
            print("auto-detected prebuilt dataset:", DATASET_DIR)
        if SMOKE_TEST:
            DATASET_DIR = make_subset(DATASET_DIR, DATA_ROOT / "dataset_smoke", 160, 40)
    elif DATA_MODE == "roboflow_build":
        key = get_secret("ROBOFLOW_API_KEY")
        if not key:
            raise RuntimeError("ROBOFLOW_API_KEY not found. Kaggle: Add-ons -> Secrets, add ROBOFLOW_API_KEY and tick it for this notebook. "
                               "Colab: key icon -> add ROBOFLOW_API_KEY.")
        os.environ["ROBOFLOW_API_KEY"] = key
        sh(f'"{sys.executable}" -m pip install -q roboflow')
        DATASET_DIR = DATA_ROOT / ("dataset_smoke" if SMOKE_TEST else "dataset")
        cmd = [sys.executable, str(BUILD_DATASET_PY), "--out", str(DATASET_DIR), "--raw-dir", str(DATA_ROOT / "raw"),
               "--sources", SOURCES, "--classes", CLASSES, "--hoop-as", HOOP_AS, "--seed", str(SEED),
               "--audit-sheet", str(AUDIT_SHEET_IMAGES), "--link", "--force"]
        for name, ref in OVERRIDES.items():
            cmd += ["--override", f"{name}={ref}"]
        for name, n in MAX_PER_SOURCE.items():
            cmd += ["--max-images-per-source", f"{name}={n}"]
        if MAX_IMAGES:
            cmd += ["--max-images", str(MAX_IMAGES)]
        if OWNER_DIR:
            cmd += ["--owner-dir", str(OWNER_DIR)]
            if OWNER_IMAGES_DIR:
                cmd += ["--owner-images-dir", str(OWNER_IMAGES_DIR)]
            if HOLDOUT_SESSIONS:
                cmd += ["--holdout-sessions", HOLDOUT_SESSIONS]
            if OWNER_VALID_SESSIONS:
                cmd += ["--owner-valid-sessions", OWNER_VALID_SESSIONS]
        sh(cmd)
    else:
        raise ValueError("DATA_MODE must be 'roboflow_build' or 'prebuilt'")

    DATASET_DIR = Path(DATASET_DIR)
    DATASET_STATS = dataset_stats(DATASET_DIR)
    print(json.dumps(DATASET_STATS, indent=2))
    if not DATASET_STATS["train"] or not DATASET_STATS["train"]["images"]:
        raise RuntimeError("train split is empty")
    if not DATASET_STATS["valid"] or not DATASET_STATS["valid"]["images"]:
        raise RuntimeError("valid split is empty (needed for early stopping and best-checkpoint choice)")
    if not DATASET_STATS["test"] or not DATASET_STATS["test"]["images"]:
        print("WARNING: test split is empty - no held-out metrics can be reported for this run.")
    for cls in CLASSES.split(","):
        n = DATASET_STATS["train"]["boxes"].get(cls.strip(), 0)
        if n == 0:
            print(f"WARNING: no '{cls}' boxes in the train split; that class cannot be learned from this data.")
    MANIFEST_PATH = DATASET_DIR / "manifest.csv"
    MANIFEST_SHA256 = sha256_file(MANIFEST_PATH) if MANIFEST_PATH.exists() else None
    BUILD_REPORT = json.loads((DATASET_DIR / "build_report.json").read_text()) if (DATASET_DIR / "build_report.json").exists() else None
    for w in (BUILD_REPORT or {}).get("warnings", [])[:30]:
        print("builder warning:", w)
    sheet = DATASET_DIR / "audit" / "audit_00.jpg"
    if sheet.exists():
        try:
            from IPython.display import Image, display
            print("Label audit sheet (look for loose boxes, missing balls, net-inclusive rim boxes):")
            display(Image(filename=str(sheet)))
        except Exception:
            print("audit sheets written to", sheet.parent)
    """,
    tags=["data"],
)

# --------------------------------------------------------------------------------------
md(
    """
    ## Train

    Checkpoints: `last.ckpt` is overwritten every epoch (full resumable state, ~0.5 GB). `checkpoint_best_total.pth` is the best
    model by validation mAP. If Kaggle stops the session, save the Output as a dataset, attach it to a new session and rerun:
    the notebook finds `last.ckpt` and resumes.
    """
)

code(
    """
    RUN_CONFIG_PATH = OUTPUT_DIR / "nb_run_config.json"
    run_config = {"model_size": MODEL_SIZE, "resolution": RESOLUTION, "epochs": EPOCHS, "classes": CLASSES,
                  "batch_size": BATCH_SIZE, "grad_accum": GRAD_ACCUM, "lr": LR, "lr_encoder": LR_ENCODER,
                  "dataset_manifest_sha256": MANIFEST_SHA256}

    RESUME_PATH = None
    last_ckpt = OUTPUT_DIR / "last.ckpt"
    if RESUME and not last_ckpt.exists():
        candidates = []
        if ON_KAGGLE:
            for pattern in ("*/last.ckpt", "*/*/last.ckpt", "*/*/*/last.ckpt"):
                candidates += sorted(Path("/kaggle/input").glob(pattern))
        if candidates:
            shutil.copy2(candidates[0], last_ckpt)
            prev = candidates[0].parent / "nb_run_config.json"
            if prev.exists():
                shutil.copy2(prev, RUN_CONFIG_PATH)
            print("copied resume checkpoint from", candidates[0])
    if RESUME and last_ckpt.exists():
        if RUN_CONFIG_PATH.exists():
            prev = json.loads(RUN_CONFIG_PATH.read_text())
            for k in ("model_size", "resolution", "classes"):
                if prev.get(k) != run_config[k]:
                    raise RuntimeError(f"Cannot resume: {k} changed ({prev.get(k)!r} -> {run_config[k]!r}). "
                                       "Use a new OUTPUT_DIR or set RESUME=False.")
            if prev.get("epochs") != EPOCHS:
                print(f"WARNING: EPOCHS changed {prev.get('epochs')} -> {EPOCHS}; the learning-rate schedule will not match the original run.")
            if prev.get("dataset_manifest_sha256") != MANIFEST_SHA256:
                print("WARNING: the dataset differs from the one the checkpoint was trained on; validation numbers across the resume are not comparable.")
        else:
            print("WARNING: no nb_run_config.json next to last.ckpt; cannot check that the config matches.")
        RESUME_PATH = last_ckpt
        print("RESUMING from", RESUME_PATH)
    else:
        print("starting a fresh run")
    RUN_CONFIG_PATH.write_text(json.dumps(run_config, indent=2))

    from rfdetr import RFDETRMedium, RFDETRSmall
    ModelCls = {"small": RFDETRSmall, "medium": RFDETRMedium}[MODEL_SIZE]
    model_kwargs = {"resolution": RESOLUTION}
    if PRETRAIN_WEIGHTS:
        model_kwargs["pretrain_weights"] = str(PRETRAIN_WEIGHTS)
    model = ModelCls(**model_kwargs)

    train_kwargs = dict(
        dataset_dir=str(DATASET_DIR), output_dir=str(OUTPUT_DIR), epochs=EPOCHS,
        batch_size=BATCH_SIZE, grad_accum_steps=GRAD_ACCUM, lr=LR, lr_encoder=LR_ENCODER,
        num_workers=NUM_WORKERS, seed=SEED, checkpoint_interval=CHECKPOINT_INTERVAL,
        early_stopping=True, early_stopping_patience=EARLY_STOP_PATIENCE, early_stopping_use_ema=True,
        skip_best_epochs=SKIP_BEST_EPOCHS, log_per_class_metrics=True, tensorboard=False,
    )
    if RESUME_PATH:
        train_kwargs["resume"] = str(RESUME_PATH)
    if not HAS_CUDA:
        train_kwargs["device"] = "cpu"

    t0 = time.time()
    model.train(**train_kwargs)
    train_seconds = time.time() - t0
    print(f"training segment finished in {train_seconds / 60:.1f} min")

    segments_path = OUTPUT_DIR / "training_segments.json"
    segments = json.loads(segments_path.read_text()) if segments_path.exists() else []
    segments.append({"started_utc": datetime.fromtimestamp(t0, timezone.utc).isoformat(), "seconds": round(train_seconds, 1),
                     "resumed": bool(RESUME_PATH), "epochs_target": EPOCHS, "gpu": GPU_NAME})
    segments_path.write_text(json.dumps(segments, indent=2))

    n_train = DATASET_STATS["train"]["images"]
    sec_per_img = train_seconds / max(1, n_train * max(1, EPOCHS))
    if SMOKE_TEST and not HAS_CUDA:
        print("CPU run: no speed projection (only a GPU run measures anything useful).")
    elif SMOKE_TEST:
        proj_min = sec_per_img * FULL_TRAIN_IMAGES_ESTIMATE / 60
        print(f"Speed projection (ESTIMATE from a tiny run incl. start-up and validation overhead, so likely pessimistic): "
              f"~{proj_min:.0f} min per epoch for {FULL_TRAIN_IMAGES_ESTIMATE} train images. "
              f"Choose EPOCHS so that EPOCHS x this fits your free GPU hours (Kaggle: ~30 h/week, 12 h/session).")
        if HAS_CUDA:
            print(f"Peak GPU memory in this run: {torch.cuda.max_memory_allocated() / 1e9:.1f} GB of {total_gb:.1f} GB "
                  "(if close to the limit, lower BATCH_SIZE and raise GRAD_ACCUM)")
    print("files in output dir:", sorted(p.name for p in OUTPUT_DIR.iterdir()))
    """,
    tags=["train"],
)

# --------------------------------------------------------------------------------------
md(
    """
    ## Evaluate (held-out test split, per class, pycocotools)

    * `AP`/`AP50` are COCO bbox metrics at score floor `EVAL_FLOOR`; `AP_small` uses COCO's "small" (area < 32x32 px in the **original image**).
    * `null` = undefined because that class or size bucket has no ground-truth objects in the subset. It is not zero.
    * `recall@score` counts a ground-truth box as found if any detection of that class with score >= threshold overlaps it at IoU >= 0.5.
      It does not penalise false positives; precision is not estimated here.
    * Subsets: `test_all`, `test_public` (public images, **optimistic**: same videos can recur across splits), `test_owner`,
      `test_owner_holdout` (whole sessions never seen in training: the honest estimate for new footage).
    """
)

code(
    r"""
    import numpy as np
    from PIL import Image
    from pycocotools.coco import COCO
    from pycocotools.cocoeval import COCOeval


    def wilson(k, n, z=1.96):
        if n == 0:
            return None
        p = k / n
        denom = 1 + z * z / n
        centre = p + z * z / (2 * n)
        margin = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5)
        return [round((centre - margin) / denom, 4), round((centre + margin) / denom, 4)]


    def _num(x):
        # COCOeval reports -1 when there is nothing to evaluate. That is "undefined", not zero.
        return None if x is None or x < 0 else round(float(x), 4)


    def iou_xywh(a, b):
        ax2, ay2, bx2, by2 = a[0] + a[2], a[1] + a[3], b[0] + b[2], b[1] + b[3]
        iw, ih = max(0.0, min(ax2, bx2) - max(a[0], b[0])), max(0.0, min(ay2, by2) - max(a[1], b[1]))
        inter = iw * ih
        union = a[2] * a[3] + b[2] * b[3] - inter
        return inter / union if union > 0 else 0.0


    def pick_best_checkpoint(out_dir):
        for name in ("checkpoint_best_total.pth", "checkpoint_best_ema.pth", "last_ema.pth"):
            if (Path(out_dir) / name).exists():
                return Path(out_dir) / name
        raise FileNotFoundError(f"no checkpoint_best_total.pth / checkpoint_best_ema.pth / last_ema.pth in {out_dir}")


    def predict_images(det_model, split_dir, coco_gt, img_ids, name_to_cat, floor):
        names = list(det_model.class_names)
        preds = {}
        for n, iid in enumerate(img_ids):
            info = coco_gt.imgs[iid]
            rgb = np.array(Image.open(Path(split_dir) / info["file_name"]).convert("RGB"))
            det = det_model.predict(rgb, threshold=floor, antialias=RESIZE_ANTIALIAS)
            items = []
            for box, score, cid in zip(det.xyxy, det.confidence, det.class_id):
                cid = int(cid)
                if not 0 <= cid < len(names) or names[cid] not in name_to_cat:
                    continue
                x1, y1, x2, y2 = (float(v) for v in box)
                items.append({"image_id": iid, "category_id": name_to_cat[names[cid]], "score": float(score),
                              "bbox": [x1, y1, x2 - x1, y2 - y1]})
            preds[iid] = items
            if (n + 1) % 200 == 0:
                print(f"  predicted {n + 1}/{len(img_ids)}")
        return preds


    def coco_block(gt, dt, img_ids, cat_ids):
        ev = COCOeval(gt, dt, "bbox")
        ev.params.imgIds = list(img_ids)
        ev.params.catIds = list(cat_ids)
        with contextlib.redirect_stdout(io.StringIO()):
            ev.evaluate()
            ev.accumulate()
            ev.summarize()
        s = ev.stats
        return {"AP": _num(s[0]), "AP50": _num(s[1]), "AP75": _num(s[2]), "AP_small": _num(s[3]),
                "AP_medium": _num(s[4]), "AP_large": _num(s[5]), "AR100": _num(s[8])}


    def evaluate_subset(label, split_dir, gt, img_ids, preds, name_to_cat):
        all_dets = [d for iid in img_ids for d in preds.get(iid, [])]
        out = {"images": len(img_ids), "classes": {}}
        dt = gt.loadRes(all_dets) if all_dets else None
        out["overall"] = coco_block(gt, dt, img_ids, list(name_to_cat.values())) if dt is not None else None
        for name, cid in name_to_cat.items():
            ann = [a for iid in img_ids for a in gt.imgToAnns.get(iid, []) if a["category_id"] == cid and not a.get("iscrowd", 0)]
            n_gt = len(ann)
            n_small = sum(1 for a in ann if a["area"] < 32 * 32)
            entry = {"gt_boxes": n_gt, "gt_boxes_small": n_small}
            if n_gt == 0:
                entry.update({"AP": None, "AP50": None, "AP_small": None, "note": "no ground-truth boxes in this subset"})
            elif dt is None:
                entry.update({"AP": 0.0, "AP50": 0.0, "AP_small": 0.0 if n_small else None, "note": "model produced no detections at the score floor"})
            else:
                entry.update(coco_block(gt, dt, img_ids, [cid]))
            recalls = {}
            for thr in RECALL_THRESHOLDS:
                for bucket, subset in (("all", ann), ("small", [a for a in ann if a["area"] < 32 * 32])):
                    hit = 0
                    for a in subset:
                        ds = [d for d in preds.get(a["image_id"], []) if d["category_id"] == cid and d["score"] >= thr]
                        hit += any(iou_xywh(a["bbox"], d["bbox"]) >= 0.5 for d in ds)
                    recalls[f"recall@score{thr}_iou0.5_{bucket}"] = (
                        None if not subset else {"found": hit, "of": len(subset), "rate": round(hit / len(subset), 4), "wilson95": wilson(hit, len(subset))})
            entry["recall"] = recalls
            out["classes"][name] = entry
        print(f"[{label}] images={out['images']} overall AP={None if out['overall'] is None else out['overall']['AP']}")
        for name, e in out["classes"].items():
            print(f"   {name:<10} gt={e['gt_boxes']:<6} AP={e.get('AP')} AP50={e.get('AP50')} AP_small={e.get('AP_small')} (small gt={e['gt_boxes_small']})")
        return out


    BEST_CKPT = pick_best_checkpoint(OUTPUT_DIR)
    print("evaluating checkpoint:", BEST_CKPT.name)
    eval_kwargs = {"pretrain_weights": str(BEST_CKPT), "resolution": RESOLUTION}
    if not HAS_CUDA:
        eval_kwargs["device"] = "cpu"
    eval_model = ModelCls(**eval_kwargs)
    print("class_names in checkpoint:", list(eval_model.class_names))

    EVALUATION = {"checkpoint": BEST_CKPT.name, "score_floor": EVAL_FLOOR, "resize_antialias": RESIZE_ANTIALIAS, "subsets": {}}
    test_json = DATASET_DIR / "test" / "_annotations.coco.json"
    if test_json.exists() and DATASET_STATS["test"] and DATASET_STATS["test"]["images"]:
        gt = COCO(str(test_json))
        name_to_cat = {c["name"]: c["id"] for c in gt.dataset["categories"]}
        manifest = {}
        if MANIFEST_PATH.exists():
            with open(MANIFEST_PATH, encoding="utf-8") as f:
                manifest = {r["out_file_name"]: r for r in csv.DictReader(f)}
        subsets = {"test_all": sorted(gt.imgs)}
        if manifest:
            def pick(flag, value):
                return sorted(i for i, info in gt.imgs.items() if manifest.get(info["file_name"], {}).get(flag) == value)
            for label, flag, value in (("test_public", "is_owner", "0"), ("test_owner", "is_owner", "1"), ("test_owner_holdout", "is_holdout", "1")):
                ids = pick(flag, value)
                if ids:
                    subsets[label] = ids
        rng = random.Random(SEED)
        sampled = {}
        for label, ids in subsets.items():
            if len(ids) > EVAL_MAX_IMAGES:
                ids = sorted(rng.sample(ids, EVAL_MAX_IMAGES))
            sampled[label] = ids
        needed = sorted({i for ids in sampled.values() for i in ids})
        print(f"predicting {len(needed)} test images ...")
        preds = predict_images(eval_model, DATASET_DIR / "test", gt, needed, name_to_cat, EVAL_FLOOR)
        for label, ids in sampled.items():
            res = evaluate_subset(label, DATASET_DIR / "test", gt, ids, preds, name_to_cat)
            res["subset_size_before_sampling"] = len(subsets[label])
            EVALUATION["subsets"][label] = res
    else:
        EVALUATION["note"] = "test split empty: no held-out metrics were computed"
        print(EVALUATION["note"])
    if "test_owner_holdout" not in EVALUATION["subsets"]:
        print("NOTE: no owner-holdout sessions in this run. These numbers come from public data only and are optimistic for new footage.")
    """,
    tags=["evaluate"],
)

# --------------------------------------------------------------------------------------
md(
    """
    ## Export (ONNX) and package

    The ONNX file is exported from the same checkpoint that was evaluated above. A quick parity check compares PyTorch and
    ONNX detections on a few test images (reported, not asserted). Use `training/eval_detector.py` on your own footage next:
    it measures ball recall against your labels and CPU time per frame, and compares with the current orange-HSV fallback.
    """
)

code(
    r"""
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    EXPORT = {"onnx": None, "error": None, "parity": None}
    try:
        # verbose=False: rfdetr prints the whole traced graph by default, which hangs the Jupyter output stream.
        out_path = eval_model.export(output_dir=str(EXPORT_DIR), format="onnx", opset_version=17, verbose=False)
        onnx_files = sorted(EXPORT_DIR.glob("*.onnx"))
        if not onnx_files:
            raise FileNotFoundError(f"export returned {out_path!r} but no .onnx file is in {EXPORT_DIR}")
        onnx_path = onnx_files[0]
        EXPORT["onnx"] = {"file": onnx_path.name, "bytes": onnx_path.stat().st_size, "sha256": sha256_file(onnx_path),
                          "opset": 17, "resolution": RESOLUTION}
        print("exported", onnx_path, f"({onnx_path.stat().st_size / 1e6:.0f} MB)")
    except Exception as exc:  # keep going so the summary still records what happened
        EXPORT["error"] = f"{type(exc).__name__}: {exc}"
        print("ONNX EXPORT FAILED:", EXPORT["error"])

    if EXPORT["onnx"] and test_json.exists() and DATASET_STATS["test"] and DATASET_STATS["test"]["images"]:
        try:
            from rfdetr import RFDETRInference
            runner = RFDETRInference(str(EXPORT_DIR / EXPORT["onnx"]["file"]), device="cpu")
            names = list(eval_model.class_names)
            sample_ids = sorted(gt.imgs)[:20]
            total = agree = 0
            for iid in sample_ids:
                rgb = np.array(Image.open(DATASET_DIR / "test" / gt.imgs[iid]["file_name"]).convert("RGB"))
                ref = eval_model.predict(rgb, threshold=0.3, antialias=RESIZE_ANTIALIAS)
                got = runner.predict(rgb, threshold=0.3)
                got_items = list(zip(got.xyxy, got.class_id))
                for box, cid in zip(ref.xyxy, ref.class_id):
                    total += 1
                    best = 0.0
                    for gbox, gcid in got_items:
                        if int(gcid) != int(cid):
                            continue
                        a = [box[0], box[1], box[2] - box[0], box[3] - box[1]]
                        b = [gbox[0], gbox[1], gbox[2] - gbox[0], gbox[3] - gbox[1]]
                        best = max(best, iou_xywh(a, b))
                    agree += best >= 0.8
            EXPORT["parity"] = {"images": len(sample_ids), "pytorch_detections_at_0.3": total, "matched_in_onnx_iou_ge_0.8": int(agree)}
            print("ONNX parity:", EXPORT["parity"])
        except Exception as exc:
            EXPORT["parity"] = {"error": f"{type(exc).__name__}: {exc}"}
            print("ONNX parity check failed:", EXPORT["parity"]["error"])

    for src in (BEST_CKPT, OUTPUT_DIR / "metrics.csv", OUTPUT_DIR / "training_config.json", OUTPUT_DIR / "training_segments.json",
                OUTPUT_DIR / "nb_run_config.json", DATASET_DIR / "ATTRIBUTION.txt", DATASET_DIR / "build_report.json",
                DATASET_DIR / "class_mapping_report.csv", DATASET_DIR / "manifest.csv"):
        if Path(src).exists():
            shutil.copy2(src, EXPORT_DIR / Path(src).name)
    if (DATASET_DIR / "audit").exists():
        shutil.copytree(DATASET_DIR / "audit", EXPORT_DIR / "audit", dirs_exist_ok=True)
    (EXPORT_DIR / "class_names.json").write_text(json.dumps(list(eval_model.class_names)))

    SUMMARY = {
        "notebook_version": NOTEBOOK_VERSION,
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "smoke_test": SMOKE_TEST,
        "environment": {"python": platform.python_version(), "torch": torch.__version__, "cuda": torch.version.cuda,
                        "gpu": GPU_NAME, "rfdetr": RFDETR_INSTALLED, "albumentations": HAS_ALBUMENTATIONS,
                        "platform": "kaggle" if ON_KAGGLE else "colab" if ON_COLAB else "other"},
        "config": {k: globals()[k] for k in ("MODEL_SIZE", "RESOLUTION", "BATCH_SIZE", "GRAD_ACCUM", "EPOCHS", "LR", "LR_ENCODER",
                                              "EARLY_STOP_PATIENCE", "SKIP_BEST_EPOCHS", "CHECKPOINT_INTERVAL", "SEED", "CLASSES",
                                              "SOURCES", "OVERRIDES", "MAX_PER_SOURCE", "HOOP_AS", "HOLDOUT_SESSIONS", "DATA_MODE")},
        "pretrain_weights": PRETRAIN_WEIGHTS or "rfdetr default (COCO)",
        "resumed": bool(RESUME_PATH),
        "dataset": {"stats": DATASET_STATS, "manifest_sha256": MANIFEST_SHA256, "build_dataset_sha256": BUILD_DATASET_SHA256,
                    "build_report": BUILD_REPORT},
        "training_segments": segments,
        "evaluation": EVALUATION,
        "export": EXPORT,
        "notes": [
            "Metrics: COCO bbox AP via pycocotools on the listed test subsets at the stated score floor. null means undefined (no ground truth), not zero.",
            "Public-data splits are group-split approximations; only test_owner_holdout reflects genuinely new footage. Cite dataset, split, sample size and metric together.",
            "This is detector quality only. It says nothing about make/miss accuracy.",
            "Image rights for public data are uploader-declared (CC BY 4.0 on Roboflow Universe) and unverified. See ATTRIBUTION.txt.",
            "ONNX preprocessing: resize without antialiasing unless RESIZE_ANTIALIAS says otherwise, ImageNet mean/std, outputs dets (cxcywh normalised) and labels (logits).",
        ],
    }
    SUMMARY["config"]["RESIZE_ANTIALIAS"] = RESIZE_ANTIALIAS
    (EXPORT_DIR / "training_summary.json").write_text(json.dumps(SUMMARY, indent=2, default=str))
    zip_base = WORK / ("bb_detector_release_SMOKE" if SMOKE_TEST else "bb_detector_release")
    shutil.make_archive(str(zip_base), "zip", EXPORT_DIR)
    print("\nRelease package:", str(zip_base) + ".zip", f"({Path(str(zip_base) + '.zip').stat().st_size / 1e6:.0f} MB)")
    print("Contents:", sorted(p.name for p in EXPORT_DIR.iterdir()))
    if SMOKE_TEST:
        print("\nThis was a SMOKE TEST: its metrics are meaningless. Set SMOKE_TEST = False and run again for the real training.")
    if ON_COLAB:
        try:
            from google.colab import files
            files.download(str(zip_base) + ".zip")
        except Exception:
            pass
    """,
    tags=["export"],
)

md(
    """
    ## Afterwards
    * Kaggle: open the notebook's **Output** tab and download `bb_detector_release.zip` (ONNX, best checkpoint, `training_summary.json`, `metrics.csv`, attribution, build report, manifest).
    * To continue later: *Output -> New Dataset* on `run/` (it contains `last.ckpt`), attach that dataset to a new session, rerun: the notebook resumes.
    * Next: run `python training/eval_detector.py --model <onnx> --video <your clip> --labels <your COCO labels>` on your own footage before trusting this detector in the app.
    """
)


# --------------------------------------------------------------------------------------
def build_with_nbformat():
    import nbformat

    nb = nbformat.v4.new_notebook()
    for kind, tags, src in CELLS:
        cell = nbformat.v4.new_markdown_cell(src) if kind == "markdown" else nbformat.v4.new_code_cell(src)
        if tags:
            cell.metadata["tags"] = tags
        nb.cells.append(cell)
    nb.metadata["kernelspec"] = {"display_name": "Python 3", "language": "python", "name": "python3"}
    nb.metadata["language_info"] = {"name": "python"}
    nbformat.validate(nb)
    nbformat.write(nb, str(OUT))
    return "nbformat"


def build_plain_json():
    cells = []
    for kind, tags, src in CELLS:
        meta = {"tags": tags} if tags else {}
        cell = {"cell_type": kind, "metadata": meta, "source": src.splitlines(True)}
        if kind == "code":
            cell.update({"execution_count": None, "outputs": []})
        cells.append(cell)
    nb = {
        "cells": cells,
        "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                     "language_info": {"name": "python"}},
        "nbformat": 4,
        "nbformat_minor": 4,
    }
    OUT.write_text(json.dumps(nb, indent=1), encoding="utf-8")
    return "plain json"


def main() -> int:
    try:
        import nbformat  # noqa: F401
        how = build_with_nbformat()
    except ImportError:
        how = build_plain_json()
    loaded = json.loads(OUT.read_text(encoding="utf-8"))
    assert loaded["nbformat"] == 4 and len(loaded["cells"]) == len(CELLS)
    for cell in loaded["cells"]:
        if cell["cell_type"] == "code":
            src = "".join(cell["source"]) if isinstance(cell["source"], list) else cell["source"]
            compile(src, "<notebook cell>", "exec")  # syntax check every code cell
    print(f"wrote {OUT} ({how}; {len(CELLS)} cells; build_dataset.py sha256 {BUILD_SHA[:12]})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
