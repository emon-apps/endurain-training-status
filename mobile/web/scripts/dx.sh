#!/bin/sh
# Runs a command for web/ inside node:24 (the host has no node).
# Usage: scripts/dx.sh npm ci | scripts/dx.sh npm run build
WEB="$(cd "$(dirname "$0")/.." && pwd)"
APP_PACKAGE="$(cd "$WEB/.." && pwd)/package.json"
FE="${ENDURAIN_FRONTEND:-$(cd "$WEB/../../frontend" && pwd)}"
CACHE="${NPM_CACHE_DIR:-/tmp/claude-1000/npm-cache}"
mkdir -p "$CACHE"
LOCK="flock /tmp/claude-1000/heavy-build.lock"
# set HEAVY_LOCK_HELD=1 when the caller already holds the build lock
[ -n "$HEAVY_LOCK_HELD" ] && LOCK=""
exec $LOCK docker run --rm \
  -u "$(id -u):$(id -g)" -e HOME=/tmp -e npm_config_cache=/npmcache \
  ${ENDURAIN_TESTS_LABEL:+--label "$ENDURAIN_TESTS_LABEL"} \
  -e ENDURAIN_FRONTEND="$FE" \
  -v "$WEB:$WEB" -v "$FE:$FE:ro" -v "$CACHE:/npmcache" \
  -v "$APP_PACKAGE:$APP_PACKAGE:ro" \
  -w "$WEB" node:24-slim "$@"
