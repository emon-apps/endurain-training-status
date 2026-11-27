#!/usr/bin/env bash
# Builds the signed release APK in Docker: scripts/apk.sh release, in the build image, with the
# signing key mounted. The result is dist/endurain-<version>.apk
#
#   ./build-apk.sh
#
# An existing node_modules is never deleted: `npm ci` only runs where there is
# none (or, at the root, when the lock file is newer than the installed tree).
#
# Environment:
#   ENDURAIN_FRONTEND      Endurain frontend sources, read by the web build
#                          (default: ../frontend, this repository's)
#   ENDURAIN_KEYSTORE_DIR  where the signing key lives
#                          (default: ~/.config/endurain-android)
#   ENDURAIN_BUILD_IMAGE   build image (default: endurain-android-build:1,
#                          built from docker/Dockerfile when missing)
#   ENDURAIN_NPM_CACHE     volume or directory for the npm cache
#   ENDURAIN_BUILD_LOCK    file to flock around the build (shared machines)
set -euo pipefail

ROOT=$(cd "$(dirname "$0")" && pwd)
IMAGE=${ENDURAIN_BUILD_IMAGE:-endurain-android-build:1}
KEYDIR=${ENDURAIN_KEYSTORE_DIR:-$HOME/.config/endurain-android}
FRONTEND=${ENDURAIN_FRONTEND:-$ROOT/../frontend}
NPM_CACHE=${ENDURAIN_NPM_CACHE:-endurain-android-npm}
LOCK=${ENDURAIN_BUILD_LOCK:-}
KEY_ALIAS=endurain

[ $# -eq 0 ] || { echo "usage: build-apk.sh (no options)" >&2; exit 2; }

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
if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  step "Building the build image $IMAGE"
  heavy docker build -t "$IMAGE" docker/
fi
[ -d "$FRONTEND" ] || { echo "Endurain frontend not found at $FRONTEND (set ENDURAIN_FRONTEND)" >&2; exit 1; }

mkdir -p "$KEYDIR"
chmod 700 "$KEYDIR"
if [ ! -f "$KEYDIR/release.jks" ]; then
  # created once and never overwritten: updates need the same key
  step "No signing key yet, creating $KEYDIR/release.jks"
  (umask 077; head -c 32 /dev/urandom | base64 | tr -d '\n=+/' > "$KEYDIR/release.pass")
  EXTRA_MOUNTS=(-v "$KEYDIR":/keys)
  in_image keytool -genkeypair -keystore /keys/release.jks -storetype PKCS12 \
    -alias "$KEY_ALIAS" -keyalg RSA -keysize 4096 -validity 10950 \
    -dname "CN=Endurain Android (unofficial), O=self-built" \
    -storepass:file /keys/release.pass
  chmod 600 "$KEYDIR/release.jks" "$KEYDIR/release.pass"
fi

EXTRA_MOUNTS=(-v "$KEYDIR":/keys:ro -v "$(cd "$FRONTEND" && pwd)":/upstream-frontend:ro -e ENDURAIN_FRONTEND=/upstream-frontend)
heavy in_image scripts/apk.sh release /keys

VERSION=$(sed -n 's/^ *"version": *"\(.*\)",\{0,1\}$/\1/p' package.json | head -n 1)
step "Done"
ls -l "dist/endurain-$VERSION.apk"
sha256sum "dist/endurain-$VERSION.apk"
