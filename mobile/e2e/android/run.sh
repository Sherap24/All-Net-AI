#!/usr/bin/env bash
# Installs the release APK on a running emulator or phone, turns the network off, and checks that
# it starts on its own (no Metro, no server). Usage: run.sh <apk> <output folder>
set -euo pipefail
APK=$1
OUT=$2
PKG=ai.allnet.app
mkdir -p "$OUT"
shot() { adb exec-out screencap -p > "$OUT/$1.png"; }

adb install -r "$APK"
adb shell svc wifi disable || true
adb shell svc data disable || true
adb logcat -c
adb shell am start -W -n "$PKG/.MainActivity" | tee "$OUT/launch.txt"
sleep 12
shot 01-cold-start
adb logcat -d > "$OUT/logcat.txt"
if grep -E "FATAL EXCEPTION|ReactNativeJS: .*(Error|Invariant)" "$OUT/logcat.txt"; then
  echo "The app crashed or reported an error on launch" >&2
  exit 1
fi
adb shell pidof "$PKG"
