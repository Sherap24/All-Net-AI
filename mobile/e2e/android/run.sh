#!/usr/bin/env bash
# Installs the release APK on a running emulator or phone, turns the network off, and checks that
# it starts on its own (no Metro, no server). If the welcome screen offers the sample workout it
# also walks through it with Maestro. Usage: run.sh <apk> <output folder>
#
# CALLS=1 also checks the app's own calls. The APK must have calls/finder.bin in it as its ball detector.
# FEEDBACK=1 is for an APK that was built with the address feedback goes to.
# REQUIRE_SAMPLE=1 fails when the sample button is missing instead of stopping after the cold start.
set -euo pipefail
APK=$1
OUT=$2
PKG=com.airballhoops.app
FLOWS=$(cd "$(dirname "$0")/flows" && pwd)
export MAESTRO_CLI_NO_ANALYTICS=1 MAESTRO_CLI_ANALYSIS_NOTIFICATION_DISABLED=true
mkdir -p "$OUT"

step() { echo "== $*"; }
shot() { adb exec-out screencap -p > "$OUT/$1.png"; }
start() { adb shell am start -W -n "$PKG/.MainActivity" | tee -a "$OUT/launch.txt"; }
flow() { maestro test --debug-output "$OUT/maestro" "$FLOWS/$1.yaml"; }
check_logs() {
  adb logcat -d > "$OUT/logcat.txt"
  if grep -E "FATAL EXCEPTION|Fatal signal|ANR in $PKG|ReactNativeJS: .*(Error|Invariant)" "$OUT/logcat.txt"; then
    echo "The app crashed or reported an error" >&2
    return 1
  fi
}
finish() {
  code=$?
  trap - EXIT
  shot 99-last || true
  adb logcat -d > "$OUT/logcat.txt" || true
  adb shell settings put system font_scale 1.0 || true
  adb shell settings put system user_rotation 0 || true
  adb shell svc wifi enable || true
  adb shell svc data enable || true
  exit "$code"
}
trap finish EXIT

step "Install"
adb install -r "$APK"
adb shell svc wifi disable
adb shell svc data disable
sleep 3
if adb shell ping -c 1 -W 2 8.8.8.8 > /dev/null 2>&1; then
  echo "The device is still online, so this would not be an offline test" >&2
  exit 1
fi

step "Cold start, offline"
adb logcat -c
start
sleep 12
shot 01-cold-start
check_logs
adb shell pidof "$PKG"

maestro hierarchy > "$OUT/hierarchy.json"
if ! grep -q 'welcome-sample' "$OUT/hierarchy.json"; then
  grep -q 'screen-welcome' "$OUT/hierarchy.json" || { echo "Neither welcome screen nor sample button on screen" >&2; exit 1; }
  if [ "${REQUIRE_SAMPLE:-0}" = 1 ]; then echo "The sample button is missing" >&2; exit 1; fi
  echo "This build has no sample workout yet: only the cold start was checked."
  exit 0
fi

step "Open the sample: 32 attempts, 60% of 20 judged"
flow open-sample
shot 02-today
flow today-start

step "Review: 12 pending"
flow open-review
flow pending-12
shot 03-review

step "Android Back leaves the review, not the app"
adb shell input keyevent KEYCODE_BACK
flow on-today
shot 04-back

step "Undo restores 12"
flow open-review
flow call-make
flow pending-11
shot 05-make
flow undo
flow pending-12
shot 06-undo

step "One Make: 13 of 21, 62%, 11 pending"
flow call-make
flow pending-11
flow recap-after-make
shot 07-recap

step "The call survives a force stop"
adb shell am force-stop "$PKG"
start
flow open-sample
shot 08-relaunch
flow open-review
flow pending-11
shot 09-relaunch-review

step "Rotate"
adb shell settings put system accelerometer_rotation 0
adb shell settings put system user_rotation 1
sleep 3
flow on-review
shot 10-landscape
adb shell settings put system user_rotation 0
sleep 3
flow pending-11

step "Background and resume"
adb shell input keyevent KEYCODE_HOME
sleep 3
start
flow pending-11
shot 11-resumed

step "Record a video, slow it down, mark a make"
adb push "$(dirname "$0")/../../assets/sample/shot-04.mp4" /sdcard/Movies/clip.mp4
adb shell content call --uri content://media --method scan_volume --arg external_primary > /dev/null
adb shell am force-stop "$PKG"
start
flow film-open
shot 20-film-home
flow film-record-start
sleep 6
shot 21-film-recording
flow film-record-stop
sleep 2
shot 22-film-rim
flow film-rim-skip
flow film-watch
shot 24-film-marked
flow film-back
shot 25-film-list

step "The video and its mark survive a force stop"
adb shell am force-stop "$PKG"
start
flow film-open
flow film-kept

step "Send feedback: the share screen, or a clear message when this build sends by itself and is offline"
maestro test --debug-output "$OUT/maestro" -e FEEDBACK="${FEEDBACK:-0}" "$FLOWS/film-send.yaml"
mv feedback-typing.png "$OUT/25-feedback-typing.png" || true
mv feedback-sent.png "$OUT/25-feedback-sent.png" || true
if [ "${FEEDBACK:-0}" != 1 ]; then
  adb logcat -d | grep "Displayed .*ChooserActivity" || { echo "The share screen did not open" >&2; exit 1; }
fi
flow film-kept

step "Choose a video from the gallery, find its shot, and call it"
flow film-pick
sleep 2
shot 26-film-picked
flow film-rim-find
shot 27-film-shot-found
flow film-call
sleep 1
shot 28-film-recap
flow film-save-clip
shot 28-film-clip-saved
adb shell ls -l /sdcard/Movies/Airball
adb pull /sdcard/Movies/Airball "$OUT/clips"
python3 "$(dirname "$0")/check-clips.py" "$OUT/clips"
# Out of the way of the picker, which must hold one video.
adb shell rm -r /sdcard/Movies/Airball
adb shell content call --uri content://media --method scan_volume --arg external_primary > /dev/null
flow film-recap-shot
shot 29-film-home-two

step "Delete the video, keep its results"
flow film-free-up
shot 29-film-freed

if [ "${CALLS:-0}" = 1 ]; then
  step "The app calls a make and a miss, and asks about the one it could not see"
  adb shell rm /sdcard/Movies/clip.mp4
  adb push "$(dirname "$0")/calls/shots.mp4" /sdcard/Movies/shots.mp4
  adb shell content call --uri content://media --method scan_volume --arg external_primary > /dev/null
  adb shell am force-stop "$PKG"
  start
  flow film-open
  flow film-pick
  sleep 2
  flow film-rim-calls
  shot 30-film-unsure
  flow film-calls-recap
  sleep 1
  shot 31-film-calls-recap
  flow film-recap-close

  step "The same with the camera in the hand"
  adb shell rm /sdcard/Movies/shots.mp4
  adb push "$(dirname "$0")/calls/moving.mp4" /sdcard/Movies/moving.mp4
  adb shell content call --uri content://media --method scan_volume --arg external_primary > /dev/null
  adb shell am force-stop "$PKG"
  start
  flow film-open
  flow film-pick
  sleep 2
  flow film-rim-calls
  shot 34-film-moving
  flow film-calls-recap
  flow film-recap-close
fi
check_logs

step "A recording survives the app being killed halfway"
flow film-record-again
sleep 25
adb shell am force-stop "$PKG"
start
flow film-open
shot 32-film-after-kill
flow film-killed-kept
sleep 2
shot 33-film-killed-video
check_logs
adb shell am force-stop "$PKG"
start

step "Large text"
adb shell settings put system font_scale 1.3
sleep 4
start
shot 12-large-text-restart
adb shell am force-stop "$PKG"
start
flow open-sample
shot 13-large-text-today
flow open-review
flow pending-11
shot 14-large-text-review

check_logs
adb shell pidof "$PKG"
step "Full walk passed"
