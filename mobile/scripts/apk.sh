#!/usr/bin/env bash
# Builds the app inside its build image (mobile/docker/Dockerfile), from mobile/: the web layer,
# the Capacitor sync, then the APK.
#
#   scripts/apk.sh debug              -> android/app/build/outputs/apk/debug/app-debug.apk
#   scripts/apk.sh release <keydir>   -> dist/endurain-<version>.apk, signed with
#                                        <keydir>/release.jks and <keydir>/release.pass
#
# The web build mirrors ENDURAIN_FRONTEND, by default ../frontend of this repository.
# mobile/build-apk.sh runs the release in Docker; atelier's install-test.sh runs the debug build
# in its build service (COMMANDE_APK).
set -euo pipefail

VARIANT=${1:-}
KEYDIR=${2:-}
KEY_ALIAS=endurain
case "$VARIANT" in
  debug) ;;
  release) [ -f "$KEYDIR/release.jks" ] && [ -f "$KEYDIR/release.pass" ] ||
    { echo "apk.sh: release needs <keydir> holding release.jks and release.pass" >&2; exit 2; } ;;
  *) echo "usage: apk.sh debug | apk.sh release <keydir>" >&2; exit 2 ;;
esac

cd "$(dirname "$0")/.."
step() { printf '\n== %s\n' "$*"; }

step "Building the web app"
(cd web && { [ -d node_modules ] || npm ci --no-audit --no-fund; } && npm run build)

step "Syncing the web build into the Android project"
{ [ -d node_modules ] && [ ! package-lock.json -nt node_modules/.package-lock.json ]; } || npm ci --no-audit --no-fund
npx cap sync android

if [ "$VARIANT" = debug ]; then
  step "Building the debug APK"
  (cd android && ./gradlew --no-daemon assembleDebug)
  exit 0
fi

step "Building the release APK"
(cd android && ./gradlew --no-daemon assembleRelease)
OUTPUTS=android/app/build/outputs/apk/release
[ -f "$OUTPUTS/app-release-unsigned.apk" ] || { echo "gradle did not produce app-release-unsigned.apk" >&2; exit 1; }

step "Signing"
VERSION=$(sed -n 's/^ *"version": *"\(.*\)",\{0,1\}$/\1/p' package.json | head -n 1)
mkdir -p dist
OUT=dist/endurain-$VERSION.apk
zipalign -f -p 4 "$OUTPUTS/app-release-unsigned.apk" "$OUTPUTS/app-release-aligned.apk"
apksigner sign --ks "$KEYDIR/release.jks" --ks-key-alias "$KEY_ALIAS" --ks-pass "file:$KEYDIR/release.pass" \
  --v1-signing-enabled false --v2-signing-enabled true --v3-signing-enabled true \
  --out "$OUT" "$OUTPUTS/app-release-aligned.apk"
rm -f "$OUT.idsig"
apksigner verify --verbose --print-certs "$OUT" | grep -E 'Verified using v[0-9]|certificate (DN|SHA-256)'
