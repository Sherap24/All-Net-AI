#!/usr/bin/env bash
# Rebuilds the simulated practice footage in mobile/assets/sample (32 clips, 32 thumbnails, 2 stills).
#
#   bash mobile/scripts/sample-film/make.sh            # everything, about two hours on 4 cores, no GPU
#   WORK=/tmp/film bash .../make.sh                    # where layers and downloads go (default /tmp/film)
#
# Needs ffmpeg, network access to PyPI, and Python 3.13 (the version Blender's `bpy` wheel supports).
# Nothing here is real footage. Everything is modelled and simulated by these scripts:
#   plan.py      picks launches from src/sample/shots.json; physics.py flies the ball into rim, board and net
#   body.py      poses the shooter; wardrobe.py dresses him (Blender cloth)
#   scene.py     court, hoop and lamps; render.py path-traces the plate once and the moving parts as crops
#   compose.py   layers, grade (grade.py), H.264; stills.py thumbnails and stills; check.py verifies
# The body mesh is MakeHuman's CC0 base mesh, taken from the `anny` wheel (anny/data/mpfb2, CC0 1.0).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; OUT="$(cd "$HERE/../.." && pwd)/assets/sample"
WORK="${WORK:-/tmp/film}"; mkdir -p "$WORK" "$OUT"
export PYTHONDONTWRITEBYTECODE=1
[ -x "$WORK/venv/bin/python" ] || { python3.13 -m venv "$WORK/venv"
  "$WORK/venv/bin/pip" install -q bpy==5.3.1 numpy scipy opencv-python-headless OpenEXR; }
if [ ! -d "$WORK/dl/ax" ]; then
  mkdir -p "$WORK/dl/anny" "$WORK/dl/ax"
  "$WORK/venv/bin/pip" download -q anny==0.6.2 --no-deps -d "$WORK/dl/anny"
  unzip -qo "$WORK"/dl/anny/*.whl -d "$WORK/dl/ax"
fi
export ANNY_DATA="$WORK/dl/ax/anny/data/mpfb2"
PY="$WORK/venv/bin/python"; cd "$HERE"
"$PY" plan.py "$WORK/plan"
TAKES="00 01 02 10 11 12 20 21 22"
for t in $TAKES; do "$PY" render.py "$WORK" sim "$t"; done
"$PY" render.py "$WORK" plate
for t in $TAKES; do "$PY" render.py "$WORK" perf "$t"; done
for i in $(seq 1 32); do "$PY" render.py "$WORK" shot "$i"; done
"$PY" compose.py "$WORK" "$OUT" $(seq 1 32)
"$PY" stills.py "$WORK" "$OUT" thumbs
"$PY" stills.py "$WORK" "$OUT" frame
"$PY" stills.py "$WORK" "$OUT" court
"$PY" check.py "$WORK" "$OUT"
