#!/usr/bin/env bash
# The checks CI runs, in Docker, on the tree this script lives in. Used by atelier's run-tests.sh
# (COMMANDE_TESTS) and by hand.
#
#   scripts/tests.sh                     backend, frontend and mobile
#   scripts/tests.sh backend frontend    a subset
#   TESTS_SELECTION='tests/x/test_y.py -k z' scripts/tests.sh backend
#                                        pytest on that selection only, paths from backend/: no ruff,
#                                        import-linter, mypy, ty nor coverage floor, so a pass is NOT
#                                        a green suite
#
# backend   ruff, import-linter, pytest (with a disposable PostgreSQL), mypy, ty
# frontend  npm run check (type-check, lint, format, unit tests)
# mobile    type-check and build of the app's web layer, then its Playwright checks
#
# Exit: 0 every check passed · 1 a check failed · 2 usage · 4 a tool could not start, or the
#       selection collected no test
set -uo pipefail

TREE=$(cd "$(dirname "$0")/.." && pwd)
MAIN=$(cd "$(git -C "$TREE" rev-parse --git-common-dir)/.." && pwd)   # the main checkout, for what git does not hold
SUITES=("$@")
[ ${#SUITES[@]} -gt 0 ] || SUITES=(backend frontend mobile)
SELECTION="${TESTS_SELECTION:-}"
if [ -n "$SELECTION" ] && [ "${SUITES[*]}" != backend ]; then
  printf 'TESTS_SELECTION is for the backend suite alone, not: %s\n' "${SUITES[*]}" >&2; exit 2
fi
FAILED=()

say() { printf '\n== %s\n' "$*"; }
unusable() { printf '⛔ %s\n' "$*" >&2; exit 4; }

backend() {
  local image=endurain-tests:1 net="endurain-tests-$$" db="endurain-tests-pg-$$"
  docker image inspect "$image" >/dev/null 2>&1 ||
    docker build -q -t "$image" -f "$TREE/scripts/tests.Dockerfile" "$TREE/scripts" >/dev/null ||
    unusable "cannot build $image"
  docker network create "$net" >/dev/null || unusable "cannot create network $net"
  docker run -d --rm --name "$db" --network "$net" -e POSTGRES_USER=endurain -e POSTGRES_PASSWORD=test \
    -e POSTGRES_DB=endurain_test postgres:18 >/dev/null || { docker network rm "$net" >/dev/null; unusable "cannot start PostgreSQL"; }
  for _ in $(seq 1 30); do docker exec "$db" pg_isready -q -U endurain -d endurain_test && break; sleep 1; done
  # frozen real recordings, kept out of git in the main checkout; their tests skip without them
  local fixtures="${TS_FIXTURES:-$MAIN/research/audit/fixtures}" mounts=()
  [ -d "$fixtures" ] && mounts=(-v "$fixtures":/fixtures:ro -e TS_FIXTURES=/fixtures)
  # as the calling user: tests of unreadable folders mean nothing to root
  docker run --rm -v endurain-tests-cache:/cache "$image" chown -R "$(id -u):$(id -g)" /cache ||
    unusable "cannot prepare endurain-tests-cache"
  # the whole tree: some backend tests read docker/
  docker run --rm --network "$net" -u "$(id -u):$(id -g)" -e HOME=/tmp \
    -v endurain-tests-cache:/cache -v "$TREE":/repo:ro -w /repo/backend \
    -e TEST_DATABASE_URL="postgresql+psycopg://endurain:test@$db:5432/endurain_test" \
    -e RUFF_CACHE_DIR=/cache/ruff -e MYPY_CACHE_DIR=/cache/mypy -e COVERAGE_FILE=/cache/coverage "${mounts[@]}" \
    -e TESTS_SELECTION="$SELECTION" "$image" sh -c '
      uv sync --frozen -q || exit 4
      if [ -n "$TESTS_SELECTION" ]; then
        # split into pytest arguments, never globbed nor evaluated
        set -f; echo "-- pytest $TESTS_SELECTION"
        uv run --no-sync pytest -q -p no:cacheprovider --no-cov $TESTS_SELECTION
        case $? in
          0) exit 0 ;;
          1|2) exit 1 ;;   # a failing test, or one that does not even import: a red
          *) echo "-- the selection ran no test (wrong path, nothing collected)"; exit 4 ;;
        esac
      fi
      failed=""
      step() { name=$1; shift; echo "-- $name"; "$@" || failed="$failed $name"; }
      step format uv run --no-sync ruff format --check .
      step lint uv run --no-sync ruff check --no-cache .
      step imports env PYTHONPATH=app uv run --no-sync lint-imports --no-cache
      step pytest uv run --no-sync pytest -n 5 -q -p no:cacheprovider
      step mypy uv run --no-sync mypy
      step ty uv run --no-sync ty check
      [ -z "$failed" ] || { echo "-- failed:$failed"; exit 1; }'
  local code=$?
  docker rm -fv "$db" >/dev/null 2>&1; docker network rm "$net" >/dev/null 2>&1
  return $code
}

frontend() {
  # node_modules in a volume named after the lock file: one install per lock, none in the tree
  local modules="endurain-fe-$(sha256sum "$TREE/frontend/package-lock.json" | cut -c1-12)"
  docker run --rm -v "$modules":/app/node_modules node:24-slim chown "$(id -u):$(id -g)" /app/node_modules ||
    unusable "cannot prepare $modules"
  docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -v "$TREE/frontend":/app -v "$modules":/app/node_modules \
    -w /app node:24-slim sh -c '
      set -e
      npm ls >/dev/null 2>&1 || npm ci --no-audit --no-fund
      npm run check'
}

mobile() {
  local web="$TREE/mobile/web"
  # its node_modules were assembled offline: a fresh tree borrows the main checkout's
  if [ ! -d "$web/node_modules" ]; then
    [ -d "$MAIN/mobile/web/node_modules" ] || unusable "no node_modules for mobile/web"
    cp -a "$MAIN/mobile/web/node_modules" "$web/node_modules" || unusable "cannot copy mobile/web/node_modules"
  fi
  local fixture="${TRAINING_STATUS_FIXTURE:-$MAIN/research/coach_status.json}"
  [ -f "$fixture" ] || unusable "no training status fixture at $fixture"
  "$web/scripts/dx.sh" npm run type-check &&
    "$web/scripts/dx.sh" npm run build &&
    TRAINING_STATUS_FIXTURE="$fixture" "$web/scripts/e2e.sh"
}

for suite in "${SUITES[@]}"; do
  case "$suite" in
    backend|frontend|mobile) ;;
    *) printf 'unknown suite: %s (backend, frontend, mobile)\n' "$suite" >&2; exit 2 ;;
  esac
  say "$suite"
  "$suite"; code=$?
  [ "$code" = 4 ] && { say "$suite: could not run"; exit 4; }   # not a red: no verdict at all
  if [ "$code" = 0 ]; then say "$suite: passed"; else say "$suite: FAILED"; FAILED+=("$suite"); fi
done

if [ ${#FAILED[@]} -gt 0 ]; then
  printf '\n⛔ failed: %s\n' "${FAILED[*]}"
  exit 1
fi
if [ -n "$SELECTION" ]; then
  printf '\n✅ passed: backend selection only (%s), not the suite\n' "$SELECTION"
  exit 0
fi
printf '\n✅ passed: %s\n' "${SUITES[*]}"
