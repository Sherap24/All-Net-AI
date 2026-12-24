#!/usr/bin/env bash
# Puts a ball detector into a built app. The result still has to be signed.
#   add-model.sh <in.apk or in.aab> <model> <out>
set -euo pipefail
IN=$1
MODEL=$2
OUT=$3
case $IN in
  *.apk) DIR=assets ;;
  *.aab) DIR=base/assets ;;
  *) echo "Not an .apk or .aab: $IN" >&2; exit 2 ;;
esac
cp "$IN" "$OUT"
# Stored as it is and starting on a multiple of four, so the phone can read it in place. The extra field says so
# to the signing tool, which moves files around.
python3 -I - "$OUT" "$MODEL" "$DIR/ball-finder.onnx" <<'PY' # the name BallFinder.kt looks for
import struct, sys, zipfile
out, model, name = sys.argv[1:]
with open(model, "rb") as f, zipfile.ZipFile(out, "a") as z:
    if name in z.namelist():
        sys.exit("There already is a ball detector in " + out)
    pad = -(z.start_dir + 30 + len(name) + 6) % 4
    info = zipfile.ZipInfo(name, (1981, 1, 1, 1, 1, 2))
    info.extra = struct.pack("<HHH", 0xD935, 2 + pad, 4) + bytes(pad)
    z.writestr(info, f.read(), zipfile.ZIP_STORED)
PY
