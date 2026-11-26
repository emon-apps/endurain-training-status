#!/bin/sh
# Runs tests/run.mjs in the Playwright image against the built web/dist.
# PLAYWRIGHT_MODULES: a node_modules folder that holds playwright-core (not a dependency of web/).
WEB="$(cd "$(dirname "$0")/.." && pwd)"
PW="${PLAYWRIGHT_MODULES:-/home/pi/projects/memories/node_modules}"
FIXTURE="${TRAINING_STATUS_FIXTURE:-/home/pi/projects/endurain/research/coach_status.json}"
LOCK="flock /tmp/claude-1000/heavy-build.lock"
# set HEAVY_LOCK_HELD=1 when the caller already holds the build lock
[ -n "$HEAVY_LOCK_HELD" ] && LOCK=""
exec $LOCK docker run --rm --ipc=host \
  -u "$(id -u):$(id -g)" -e HOME=/tmp \
  -e PLAYWRIGHT_MODULE=/pw/playwright-core \
  -e CHROMIUM_PATH=/ms-playwright/chromium-1148/chrome-linux/chrome \
  -e TRAINING_STATUS_FIXTURE=/fixtures/status.json \
  -v "$WEB:$WEB" -v "$PW:/pw:ro" -v "$FIXTURE:/fixtures/status.json:ro" \
  -w "$WEB" mcr.microsoft.com/playwright:v1.49.0-noble node tests/run.mjs
