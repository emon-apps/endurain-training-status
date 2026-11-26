#!/usr/bin/env bash
# Builds the web app, syncs it into the Android project, builds the release
# APK and signs it. Everything runs in Docker; the result is
# dist/endurain-<version>.apk
#
#   ./build-apk.sh                package web/dist if it exists, build it otherwise
#   ./build-apk.sh --rebuild-web  run the web build again first
#   ./build-apk.sh --skip-web     never touch web/, fail if web/dist is missing
#
# An existing node_modules is never deleted: `npm ci` only runs where there is
# none (or, at the root, when the lock file is newer than the installed tree).
#
# Environment:
#   ENDURAIN_FRONTEND      upstream Endurain frontend sources, read by the web
#                          build (default: ../endurain/frontend)
#   ENDURAIN_KEYSTORE_DIR  where the signing key lives
#                          (default: ~/.config/endurain-android)
#   ENDURAIN_BUILD_IMAGE   build image (default: endurain-android-build:1,
#                          built from docker/Dockerfile when missing)
#   ENDURAIN_NPM_CACHE     volume or directory for the npm cache
#   ENDURAIN_BUILD_LOCK    file to flock around each heavy step (shared machines)
set -euo pipefail

ROOT=$(cd "$(dirname "$0")" && pwd)
IMAGE=${ENDURAIN_BUILD_IMAGE:-endurain-android-build:1}
KEYDIR=${ENDURAIN_KEYSTORE_DIR:-$HOME/.config/endurain-android}
FRONTEND=${ENDURAIN_FRONTEND:-$ROOT/../endurain/frontend}
NPM_CACHE=${ENDURAIN_NPM_CACHE:-endurain-android-npm}
LOCK=${ENDURAIN_BUILD_LOCK:-}
KEY_ALIAS=endurain

WEB=auto
for arg in "$@"; do
  case "$arg" in
    --skip-web) WEB=skip ;;
    --rebuild-web) WEB=build ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

step() { printf '\n== %s\n' "$*"; }

heavy() {
  if [ -n "$LOCK" ]; then ( flock 9; "$@" ) 9>>"$LOCK"; else "$@"; fi
}

# run a command in the build image, as the calling user, from /work
in_image() {
  docker run --rm -u "$(id -u):$(id -g)" --memory 6g \
    -v endurain-android-gradle:/cache/gradle \
    -v "$NPM_CACHE":/cache/npm \
    -v "$ROOT":/work -w /work \
    "${EXTRA_MOUNTS[@]}" "$IMAGE" "$@"
}
EXTRA_MOUNTS=()

cd "$ROOT"
VERSION=$(sed -n 's/^ *"version": *"\(.*\)",\{0,1\}$/\1/p' package.json | head -n 1)
[ -n "$VERSION" ] || { echo "no version in package.json" >&2; exit 1; }

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  step "Building the build image $IMAGE"
  heavy docker build -t "$IMAGE" docker/
fi

if [ "$WEB" = auto ]; then
  if [ -f web/dist/index.html ]; then WEB=skip; else WEB=build; fi
fi
if [ "$WEB" = build ]; then
  step "Building the web app"
  [ -d "$FRONTEND" ] || { echo "Endurain frontend not found at $FRONTEND (set ENDURAIN_FRONTEND)" >&2; exit 1; }
  EXTRA_MOUNTS=(-v "$(cd "$FRONTEND" && pwd)":/upstream-frontend:ro -e ENDURAIN_FRONTEND=/upstream-frontend)
  heavy in_image sh -c 'cd web && { [ -d node_modules ] || npm ci --no-audit --no-fund; } && npm run build'
  EXTRA_MOUNTS=()
else
  step "Using the existing web/dist"
fi
[ -f web/dist/index.html ] || { echo "web/dist/index.html is missing: nothing to package" >&2; exit 1; }

step "Syncing the web build into the Android project"
heavy in_image sh -c '
  if [ ! -d node_modules ] || [ package-lock.json -nt node_modules/.package-lock.json ]; then
    npm ci --no-audit --no-fund
  fi
  npx cap sync android'

step "Building the release APK"
heavy in_image sh -c 'cd android && ./gradlew --no-daemon assembleRelease'
UNSIGNED=android/app/build/outputs/apk/release/app-release-unsigned.apk
[ -f "$UNSIGNED" ] || { echo "gradle did not produce $UNSIGNED" >&2; exit 1; }

step "Signing"
mkdir -p "$KEYDIR"
chmod 700 "$KEYDIR"
if [ ! -f "$KEYDIR/release.jks" ]; then
  # created once and never overwritten: updates need the same key
  echo "No signing key yet, creating $KEYDIR/release.jks"
  (umask 077; head -c 32 /dev/urandom | base64 | tr -d '\n=+/' > "$KEYDIR/release.pass")
  EXTRA_MOUNTS=(-v "$KEYDIR":/keys)
  in_image keytool -genkeypair -keystore /keys/release.jks -storetype PKCS12 \
    -alias "$KEY_ALIAS" -keyalg RSA -keysize 4096 -validity 10950 \
    -dname "CN=Endurain Android (unofficial), O=self-built" \
    -storepass:file /keys/release.pass
  chmod 600 "$KEYDIR/release.jks" "$KEYDIR/release.pass"
fi
mkdir -p dist
OUT=dist/endurain-$VERSION.apk
EXTRA_MOUNTS=(-v "$KEYDIR":/keys:ro)
in_image sh -c "
  set -e
  zipalign -f -p 4 '$UNSIGNED' android/app/build/outputs/apk/release/app-release-aligned.apk
  apksigner sign --ks /keys/release.jks --ks-key-alias '$KEY_ALIAS' --ks-pass file:/keys/release.pass \
    --v1-signing-enabled false --v2-signing-enabled true --v3-signing-enabled true \
    --out '$OUT' android/app/build/outputs/apk/release/app-release-aligned.apk
  rm -f '$OUT.idsig'
  apksigner verify --verbose --print-certs '$OUT' | grep -E 'Verified using v[0-9]|certificate (DN|SHA-256)'
"
EXTRA_MOUNTS=()

step "Done"
ls -l "$OUT"
sha256sum "$OUT"
