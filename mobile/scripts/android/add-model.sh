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
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/$DIR"
cp "$MODEL" "$TMP/$DIR/ball-finder.onnx" # the name BallFinder.kt looks for
cp "$IN" "$TMP/app.zip"
# Stored as it is (-0), so the phone can read it in place.
(cd "$TMP" && zip -q -0 -X app.zip "$DIR/ball-finder.onnx")
mv "$TMP/app.zip" "$OUT"
