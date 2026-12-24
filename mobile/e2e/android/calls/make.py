"""Makes the two small files the Android walk uses to check the app's own calls. Needs onnx, numpy, opencv and ffmpeg.

    python make.py        writes finder.bin, shots.mp4 and moving.mp4 beside this file

The trained ball detector is private, so the walk puts finder.bin in its place. It takes and gives the same shapes, but
only knows one trick: finding something bright pink. shots.mp4 has a pink ball that goes in, misses, and is out of sight
at the rim, which is at 81%, 24% of the picture, as wide as the ring the app offers. moving.mp4 is the same, filmed by hand: the
picture sways, and the rim starts at that place. Reading the video, running a model and the
rules are therefore all tested on Android; how good the real detector is, is not.
"""
import subprocess
from pathlib import Path

import cv2
import numpy as np
import onnx
from onnx import TensorProto, helper as h, numpy_helper as nh

HERE = Path(__file__).parent
SIDE, TILE = 640, 320


def finder():
    const = {
        "mean": np.array([0.485, 0.456, 0.406], np.float32).reshape(1, 3, 1, 1),
        "std": np.array([0.229, 0.224, 0.225], np.float32).reshape(1, 3, 1, 1),
        "least": np.array(0.25, np.float32),
        "tiny": np.array(1e-6, np.float32),
        "enough": np.array(2e-5, np.float32),
        "across": ((np.arange(SIDE) + 0.5) / SIDE).astype(np.float32).reshape(1, 1, 1, SIDE),
        "down": ((np.arange(SIDE) + 0.5) / SIDE).astype(np.float32).reshape(1, 1, SIDE, 1),
        "parts": np.array([1, 1, 1], np.int64),
        "list": np.array([1, 4, 1], np.int64),
        "size": np.full((1, 4, 2), 0.04, np.float32),
        "yes": np.array(4, np.float32),
        "no": np.array(-9, np.float32),
        "others": np.full((1, 4, 3), -9, np.float32),
    }
    pool = dict(kernel_shape=[TILE, TILE], strides=[TILE, TILE])
    n = h.make_node
    nodes = [
        n("Mul", ["input", "std"], ["a"]), n("Add", ["a", "mean"], ["rgb"]),
        n("Split", ["rgb", "parts"], ["r", "g", "b"], axis=1),
        n("Min", ["r", "b"], ["rb"]), n("Sub", ["rb", "g"], ["pink"]), n("Sub", ["pink", "least"], ["p"]), n("Relu", ["p"], ["m"]),
        n("AveragePool", ["m"], ["mass"], **pool), n("Add", ["mass", "tiny"], ["safe"]),
        n("Mul", ["m", "across"], ["mx"]), n("AveragePool", ["mx"], ["sx"], **pool), n("Div", ["sx", "safe"], ["cx"]), n("Reshape", ["cx", "list"], ["x"]),
        n("Mul", ["m", "down"], ["my"]), n("AveragePool", ["my"], ["sy"], **pool), n("Div", ["sy", "safe"], ["cy"]), n("Reshape", ["cy", "list"], ["y"]),
        n("Concat", ["x", "y", "size"], ["dets"], axis=2),
        n("Greater", ["mass", "enough"], ["there"]), n("Where", ["there", "yes", "no"], ["s"]), n("Reshape", ["s", "list"], ["sure"]),
        n("Concat", ["sure", "others"], ["labels"], axis=2),
    ]
    f = TensorProto.FLOAT
    g = h.make_graph(nodes, "pink", [h.make_tensor_value_info("input", f, [1, 3, SIDE, SIDE])],
                     [h.make_tensor_value_info("dets", f, [1, 4, 4]), h.make_tensor_value_info("labels", f, [1, 4, 4])],
                     [nh.from_array(v, k) for k, v in const.items()])
    m = h.make_model(g, opset_imports=[h.make_opsetid("", 17)], ir_version=8)
    onnx.checker.check_model(m)
    onnx.save(m, HERE / "finder.bin")


def shots(name, sway):
    w, hh, fps = 360, 640, 30
    rim, cx, cy = 0.07 * w, 0.81 * w, 0.24 * hh
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{hh}", "-r", str(fps), "-i", "-",
                          "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-movflags", "+faststart", str(HERE / name)], stdin=subprocess.PIPE)
    for i in range(14 * fps):
        im = np.full((hh, w, 3), (120, 90, 70), np.uint8)
        im[int(hh * 0.8):] = (90, 120, 90)
        if sway:
            # Something for the app to follow: a board, and bricks.
            for y in range(0, int(hh * 0.8), 24):
                for x in range(-(y // 24 % 2) * 20 - 200, w + 200, 40):
                    cv2.rectangle(im, (x, y), (x + 37, y + 21), tuple(int(v * (0.75 + 0.5 * ((x * 7 + y * 13) % 97) / 97)) for v in (70, 50, 40)), -1)
            cv2.rectangle(im, (int(cx - 1.9 * rim), int(cy - 2.3 * rim)), (int(cx + 1.9 * rim), int(cy + 0.2 * rim)), (215, 215, 210), 3)
        cv2.rectangle(im, (int(cx - rim / 2), int(cy) - 1), (int(cx + rim / 2), int(cy) + 1), (60, 60, 60), -1)
        for at, side in ((2, 0.0), (6, 0.85 if sway else 1.0), (10, 0.0)):
            t = i / fps - at
            y = -4 + 2 * t + 10.5 * t * t
            if at == 10 and -0.3 < y < 6:
                continue
            if t >= 0 and cy + y * rim < hh * 0.78:
                cv2.circle(im, (int((cx + side * rim) * 16), int((cy + y * rim) * 16)), int(rim * 0.26 * 16), (230, 40, 250), -1, cv2.LINE_AA, 4)
        if sway:
            t = i / fps
            dx, dy = -28 * np.sin(t * 1.1) - 5 * np.sin(t * 5), 22 * np.sin(t * 0.8) + 4 * np.sin(t * 4.3)
            turn = cv2.getRotationMatrix2D((cx, cy), 2 * np.sin(t * 0.9), 1 + 0.06 * np.sin(t * 0.7))
            turn[:, 2] += dx, dy
            im = cv2.warpAffine(im, turn, (w, hh), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        p.stdin.write(im.tobytes())
    p.stdin.close()
    if p.wait():
        raise SystemExit("ffmpeg failed")


finder()
shots("shots.mp4", False)
shots("moving.mp4", True)
