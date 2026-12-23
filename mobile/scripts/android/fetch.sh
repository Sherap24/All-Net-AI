#!/usr/bin/env bash
# Downloads the newest CI build (APK, AAB, build-info.txt, emulator.zip) from its draft release.
#   fetch.sh <output folder> [run id]
# Needs `gh` signed in with write access to the repository, because drafts are hidden from others.
set -euo pipefail
OUT=$1
RUN=${2:-}
REPO=${ALLNET_REPO:-Sherap24/All-Net-AI}
mkdir -p "$OUT"
LIST=$(mktemp)
trap 'rm -f "$LIST"' EXIT
gh api "repos/$REPO/releases?per_page=100" > "$LIST"
python3 -I - "$LIST" "$RUN" <<'PY' | while read -r id size name; do
import json, sys
found = [r for r in json.load(open(sys.argv[1])) if r["draft"] and r["tag_name"].startswith("ci-android-" + sys.argv[2])]
if not found:
    sys.exit("No CI draft release found")
r = max(found, key=lambda r: int(r["tag_name"].rsplit("-", 1)[1]))
print(r["tag_name"], "commit", r["target_commitish"], file=sys.stderr)
for a in r["assets"]:
    if a["name"] in ("allnet-ci.apk", "allnet-ci.aab", "build-info.txt", "emulator.zip"):
        print(a["id"], a["size"], a["name"])
PY
  gh api -H "Accept: application/octet-stream" "repos/$REPO/releases/assets/$id" > "$OUT/$name"
  [ "$(stat -c %s "$OUT/$name")" = "$size" ] || { echo "$name did not download completely" >&2; exit 1; }
done
cat "$OUT/build-info.txt"
(cd "$OUT" && grep -E '  out/allnet-ci\.(apk|aab)$' build-info.txt | sed 's#  out/#  #' | sha256sum -c -)
