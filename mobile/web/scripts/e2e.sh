#!/bin/sh
# Runs tests/run.mjs in the Playwright image against the built web/dist.
# Real backend: E2E_SCRIPT=tests/real.mjs BACKEND=http://name:8080 E2E_NETWORK=<docker network> E2E_USER=.. E2E_PASSWORD=..
# PLAYWRIGHT_MODULES: a node_modules folder that holds playwright-core (not a dependency of web/).
WEB="$(cd "$(dirname "$0")/.." && pwd)"
APP_PACKAGE="$(cd "$WEB/.." && pwd)/package.json"
PW="${PLAYWRIGHT_MODULES:-/home/pi/projects/memories/node_modules}"
FIXTURE="${TRAINING_STATUS_FIXTURE:-$WEB/tests/fixtures/status.json}"
# the same athlete without a level, beside it; the mock server answers with it on /__mock/level?known=0
UNKNOWN="${FIXTURE%.json}-unknown.json"
[ -f "$UNKNOWN" ] || UNKNOWN=
LOCK="flock /tmp/claude-1000/heavy-build.lock"
# set HEAVY_LOCK_HELD=1 when the caller already holds the build lock
[ -n "$HEAVY_LOCK_HELD" ] && LOCK=""
exec $LOCK docker run --rm --ipc=host \
  -u "$(id -u):$(id -g)" -e HOME=/tmp \
  -e PLAYWRIGHT_MODULE=/pw/playwright-core \
  -e CHROMIUM_PATH=/ms-playwright/chromium-1148/chrome-linux/chrome \
  -e TRAINING_STATUS_FIXTURE=/fixtures/status.json \
  -v "$WEB:$WEB" -v "$PW:/pw:ro" -v "$FIXTURE:/fixtures/status.json:ro" \
  -v "$APP_PACKAGE:$APP_PACKAGE:ro" \
  ${UNKNOWN:+-v "$UNKNOWN:/fixtures/status-unknown.json:ro"} \
  ${E2E_NETWORK:+--network "$E2E_NETWORK"} \
  ${ENDURAIN_TESTS_LABEL:+--label "$ENDURAIN_TESTS_LABEL"} \
  -e BACKEND="${BACKEND:-}" -e E2E_USER="${E2E_USER:-}" -e E2E_PASSWORD="${E2E_PASSWORD:-}" \
  -e TESTS_SELECTION="${TESTS_SELECTION:-}" \
  -w "$WEB" mcr.microsoft.com/playwright:v1.49.0-noble node "${E2E_SCRIPT:-tests/run.mjs}"
