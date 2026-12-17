"""Plumbing self-test for the training kit (synthetic data, no GPU, no network except weights).

Builds a tiny fake "Roboflow export" of synthetic images (orange disc = ball, rectangles = rim and
backboard, plus unrelated classes), then exercises:

  1. build_dataset.py   class remap, near-duplicate drop, group split, holdout sessions, leakage check
  2. rfdetr training    1 epoch on CPU, checkpoint files, resume from last.ckpt   (--train)
  3. ONNX export        output tensor names and class-slot layout                 (--train)
  4. eval_detector.py   ONNX and HSV baseline paths                               (--train)

Nothing here measures detector quality: the images are synthetic and the model sees one epoch.
Run steps 2-4 only inside an environment with ``pip install "rfdetr[train,onnx]==1.13.2"``.

    python training/selftest_pipeline.py --work tmp/selftest            # build_dataset checks only
    tmp/rfdetr_venv/Scripts/python training/selftest_pipeline.py --work tmp/selftest --train
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent


def make_image(rng: np.random.Generator, size=(384, 384)):
    h, w = size
    bg = np.full((h, w, 3), rng.integers(60, 200, size=3), dtype=np.uint8)
    noise = rng.integers(0, 30, size=(h, w, 3), dtype=np.uint8)
    img = cv2.add(bg, noise)
    boxes = {}
    bx, by = int(rng.integers(120, 260)), int(rng.integers(20, 70))
    cv2.rectangle(img, (bx, by), (bx + 110, by + 80), (235, 235, 235), -1)
    boxes["backboard"] = [bx, by, 110, 80]
    cv2.rectangle(img, (bx + 30, by + 85), (bx + 80, by + 95), (30, 90, 230), -1)
    boxes["hoop"] = [bx + 30, by + 85, 50, 10]
    r = int(rng.integers(9, 18))
    cx, cy = int(rng.integers(40, 340)), int(rng.integers(150, 340))
    cv2.circle(img, (cx, cy), r, (20, 110, 240), -1)
    boxes["ball"] = [cx - r, cy - r, 2 * r, 2 * r]
    px, py = int(rng.integers(10, 250)), int(rng.integers(200, 280))
    cv2.rectangle(img, (px, py), (px + 40, py + 90), (120, 60, 60), -1)
    boxes["person"] = [px, py, 40, 90]
    return img, boxes


def write_split(root: Path, split: str, n: int, rng, group_prefix: str, cats) -> None:
    d = root / split
    d.mkdir(parents=True, exist_ok=True)
    cat_ids = {name: i + 1 for i, name in enumerate(cats)}
    images, anns = [], []
    aid = 1
    for i in range(n):
        img, boxes = make_image(rng)
        name = f"{group_prefix}{i // 4}_mp4-{i:04d}_jpg.rf.{rng.integers(1<<30):08x}.jpg"
        cv2.imwrite(str(d / name), img)
        images.append({"id": i + 1, "file_name": name, "width": 384, "height": 384})
        for cname, box in boxes.items():
            anns.append({"id": aid, "image_id": i + 1, "category_id": cat_ids[cname], "bbox": box,
                         "area": box[2] * box[3], "iscrowd": 0})
            aid += 1
    categories = [{"id": 0, "name": "root", "supercategory": "none"}] + [
        {"id": cid, "name": name, "supercategory": "root"} for name, cid in cat_ids.items()
    ]
    (d / "_annotations.coco.json").write_text(json.dumps({"images": images, "annotations": anns, "categories": categories}))


def make_owner(root: Path, rng) -> None:
    (root / "images").mkdir(parents=True, exist_ok=True)
    rows = ["file_name,session_id,video_sha256,frame_index"]
    images, anns, aid = [], [], 1
    k = 0
    for sha_char, session in (("a", "courtA_2026_12_20"), ("b", "park_2027_01_03")):
        for j in range(8):
            img, boxes = make_image(rng)
            name = f"{session}__abcdef012345__f{j * 10:07d}.jpg"
            cv2.imwrite(str(root / "images" / name), img)
            k += 1
            images.append({"id": k, "file_name": name, "width": 384, "height": 384})
            rows.append(f"{name},{session},{sha_char * 64},{j * 10}")
            for cname, cid in (("basketball", 1), ("rim", 2), ("backboard", 3)):
                src = {"basketball": "ball", "rim": "hoop", "backboard": "backboard"}[cname]
                anns.append({"id": aid, "image_id": k, "category_id": cid, "bbox": boxes[src],
                             "area": 1, "iscrowd": 0})
                aid += 1
    cats = [{"id": 1, "name": "basketball"}, {"id": 2, "name": "rim"}, {"id": 3, "name": "backboard"}]
    (root / "instances_default.json").write_text(json.dumps({"images": images, "annotations": anns, "categories": cats}))
    (root / "frames_manifest.csv").write_text("\n".join(rows) + "\n")


def run(cmd, **kw):
    print("$", " ".join(str(c) for c in cmd))
    return subprocess.run([str(c) for c in cmd], check=True, **kw)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", type=Path, default=Path("tmp/selftest"))
    ap.add_argument("--train", action="store_true", help="Also run a 1-epoch CPU rfdetr train/resume/export/eval.")
    ap.add_argument("--resolution", type=int, default=384)
    args = ap.parse_args()
    if args.work.exists():
        shutil.rmtree(args.work, ignore_errors=True)
        if args.work.exists() and any(args.work.iterdir()):
            raise SystemExit(f"{args.work} could not be cleared (files locked?); choose another --work directory")
    rng = np.random.default_rng(0)

    fake = args.work / "fake_public"
    cats = ["ball", "hoop", "backboard", "person", "made"]
    write_split(fake, "train", 24, rng, "vidA", cats)
    write_split(fake, "valid", 8, rng, "vidB", cats)
    # exact duplicate of a train image inside valid must be dropped as a near-duplicate
    first = sorted((fake / "train").glob("*.jpg"))[0]
    shutil.copy(first, fake / "valid" / "dup_of_train_mp4-0000_jpg.rf.deadbeef.jpg")
    cj = fake / "valid" / "_annotations.coco.json"
    coco = json.loads(cj.read_text())
    train_coco = json.loads((fake / "train" / "_annotations.coco.json").read_text())
    src_id = next(i["id"] for i in train_coco["images"] if i["file_name"] == first.name)
    new_id = max(i["id"] for i in coco["images"]) + 1
    coco["images"].append({"id": new_id, "file_name": "dup_of_train_mp4-0000_jpg.rf.deadbeef.jpg", "width": 384, "height": 384})
    for a in [a for a in train_coco["annotations"] if a["image_id"] == src_id]:
        coco["annotations"].append(dict(a, id=10_000 + a["id"], image_id=new_id))
    cj.write_text(json.dumps(coco))
    make_owner(args.work / "owner", rng)

    out = args.work / "merged"
    run([sys.executable, HERE / "build_dataset.py", "--out", out, "--local-source", f"fake_public={fake}",
         "--sources", "fake_public", "--owner-dir", args.work / "owner", "--holdout-sessions", "park_2027_01_03",
         "--owner-valid-sessions", "courtA_2026_12_20", "--public-test-frac", "0.25", "--max-group-frac", "0.9",
         "--audit-sheet", "12"])
    assert (out / "audit" / "audit_00.jpg").exists(), "audit sheet not written"
    report = json.loads((out / "build_report.json").read_text())
    counts = report["counts_by_split"]
    assert report["leakage"]["ok"], report["leakage"]
    assert counts["test"]["images"] >= 8 and counts["valid"]["images"] >= 8, counts
    mapping = (out / "class_mapping_report.csv").read_text()
    assert "person,DROP" in mapping and "hoop,rim" in mapping and "ball,basketball" in mapping, mapping
    dropped = (out / "dropped_images.csv").read_text()
    assert "near_duplicate_of" in dropped, "duplicate was not removed"
    assert report["counts_by_split"]["test"].get("basketball", 0) > 0
    run([sys.executable, HERE / "build_dataset.py", "--check-only", out])
    # The leakage checker must also catch a deliberate violation.
    bad = out / "manifest.csv"
    text = bad.read_text()
    broken = [l.replace(",test,", ",train,", 1) if "park_2027_01_03" in l else l for l in text.splitlines()]
    bad_dir = args.work / "merged_broken"
    shutil.copytree(out, bad_dir)
    (bad_dir / "manifest.csv").write_text("\n".join(broken) + "\n")
    rc = subprocess.run([sys.executable, str(HERE / "build_dataset.py"), "--check-only", str(bad_dir)],
                        capture_output=True, text=True).returncode
    assert rc == 1, "leakage checker failed to flag a holdout frame moved out of test"
    print("build_dataset self-test OK:", json.dumps(counts))

    if not args.train:
        return 0
    py = sys.executable
    run([py, HERE / "_selftest_train_step.py", out, args.work / "run", str(args.resolution)])
    onnx = next((args.work / "run").rglob("*.onnx"))
    run([py, HERE / "eval_detector.py", "--model", onnx, "--frames", out / "test", "--labels",
         out / "test" / "_annotations.coco.json", "--out-dir", args.work / "eval", "--max-frames", "12",
         "--conf-floor", "0.01", "--conf-thresholds", "0.05"])
    print("selftest complete. Metrics here are plumbing checks on synthetic data, NOT detector quality.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
