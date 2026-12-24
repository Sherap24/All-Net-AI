#!/usr/bin/env bash
# Signs CI's APK and AAB with the private upload key. Run it on a private machine, never in CI.
#   sign.sh <folder with allnet-ci.apk and allnet-ci.aab> <output folder>
# The key lives in ALLNET_SIGNING_DIR and is created on first use only. Losing it means the
# installed app can no longer be updated, so keep a backup of that folder.
# The trained ball detector goes in here too, because it is private: BALL_MODEL, made with
# training/shrink_for_phone.py. Set BALL_MODEL=none for an app in which the player calls every shot.
# Needs: a JDK 17+, zip, and `apt-get install apksigner` (for Google's apksig library).
set -euo pipefail
umask 077
HERE=$(cd "$(dirname "$0")" && pwd)
IN=$1
OUT=$2
KEYS=${ALLNET_SIGNING_DIR:-/mnt/project-files/android-signing}
MODEL=${BALL_MODEL:-/mnt/project-files/phone-calls/model/ball-finder.onnx}
APKSIG=${APKSIG_JAR:-/usr/share/java/apksig.jar}
KS=$KEYS/allnet-upload.jks
PROPS=$KEYS/keystore.properties
[ -z "${CI:-}" ] || { echo "Refusing to use the private key in CI" >&2; exit 1; }
[ -f "$APKSIG" ] || { echo "Missing $APKSIG: apt-get install apksigner" >&2; exit 1; }

[ "$MODEL" = none ] || [ -s "$MODEL" ] || { echo "Missing the ball detector $MODEL (or set BALL_MODEL=none)" >&2; exit 1; }

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

if [ ! -e "$KS" ] && [ ! -e "$PROPS" ]; then
  mkdir -p "$KEYS"
  openssl rand -hex 32 > "$TMP/new"
  keytool -genkeypair -keystore "$TMP/new.jks" -storetype PKCS12 -alias allnet-upload \
    -keyalg RSA -keysize 4096 -validity 10957 -dname "CN=All Net AI" \
    -storepass:file "$TMP/new" -keypass:file "$TMP/new" 2>/dev/null
  { echo "storePassword=$(cat "$TMP/new")"; echo "keyPassword=$(cat "$TMP/new")"; echo "keyAlias=allnet-upload"; } > "$TMP/new.props"
  # The password is stored first: a key whose password was lost would be useless.
  (set -C; cat "$TMP/new.props" > "$PROPS"; cat "$TMP/new.jks" > "$KS") # -C: never overwrite
  cmp -s "$TMP/new.jks" "$KS" && cmp -s "$TMP/new.props" "$PROPS" || { echo "The new key was not stored correctly in $KEYS" >&2; exit 1; }
  echo "Created a new upload key in $KEYS"
fi
[ -s "$KS" ] && [ -s "$PROPS" ] || { echo "Only one of the key files exists in $KEYS: restore the other. Nothing was changed." >&2; exit 1; }

sed -n 's/^storePassword=//p' "$PROPS" > "$TMP/pw"
ALIAS=$(sed -n 's/^keyAlias=//p' "$PROPS")
CERT=$(keytool -exportcert -keystore "$KS" -alias "$ALIAS" -storepass:file "$TMP/pw" 2>/dev/null | sha256sum | cut -d' ' -f1)
mkdir -p "$OUT"
tool() { java -cp "$APKSIG" "$HERE/ApkTool.java" "$@" 2> >(grep -v '^Picked up ' >&2); }

# The app as built, with the ball detector in it.
with_model() {
  if [ "$MODEL" = none ]; then cp "$1" "$2"; else "$HERE/add-model.sh" "$1" "$MODEL" "$2"; fi
}

echo "== APK"
with_model "$IN/allnet-ci.apk" "$TMP/in.apk"
tool sign "$TMP/in.apk" "$TMP/app.apk" "$KS" "$PROPS"
tool verify "$TMP/app.apk" "$CERT"

echo "== AAB"
with_model "$IN/allnet-ci.aab" "$TMP/app.aab"
# Play accepts one signer only, so CI's debug signature goes first.
zip -q -d "$TMP/app.aab" 'META-INF/MANIFEST.MF' 'META-INF/*.SF' 'META-INF/*.RSA' 'META-INF/*.DSA' 'META-INF/*.EC' || [ $? = 12 ]
jarsigner -keystore "$KS" -storepass:file "$TMP/pw" -sigalg SHA256withRSA -digestalg SHA-256 \
  "$TMP/app.aab" "$ALIAS" > "$TMP/jarsigner.log" 2>&1 || { echo "jarsigner failed" >&2; exit 1; }
jarsigner -verify "$TMP/app.aab" 2>/dev/null | grep -q '^jar verified' || { echo "The AAB signature does not verify" >&2; exit 1; }
AABCERT=$(keytool -printcert -jarfile "$TMP/app.aab" 2>/dev/null | sed -n 's/.*SHA256: //p' | tr -d ':' | tr 'A-F' 'a-f')
[ "$AABCERT" = "$CERT" ] || { echo "The AAB has an unexpected signer" >&2; exit 1; }
echo "verified, one signer, certificate SHA-256 $AABCERT"

cp "$TMP/app.apk" "$OUT/allnet.apk"
cp "$TMP/app.aab" "$OUT/allnet.aab"
[ ! -f "$IN/build-info.txt" ] || cp "$IN/build-info.txt" "$OUT/ci-build-info.txt"
(cd "$OUT" && sha256sum allnet.apk allnet.aab | tee SHA256SUMS && ls -l allnet.apk allnet.aab)
