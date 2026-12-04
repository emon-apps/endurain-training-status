#!/usr/bin/env bash
# The checks CI runs, in Docker, on the tree this script lives in. Used by atelier's run-tests.sh
# (COMMANDE_TESTS) and by hand.
#
#   scripts/tests.sh                     backend, frontend and mobile
#   scripts/tests.sh backend frontend    a subset
#   TESTS_SELECTION='tests/x/test_y.py -k z' scripts/tests.sh backend
#                                        pytest on that selection only, paths from backend/: no ruff,
#                                        import-linter, mypy, ty nor coverage floor
#   TESTS_SELECTION='src/__tests__/x.spec.ts -t z' scripts/tests.sh frontend
#                                        vitest on that selection only, paths from frontend/: no
#                                        type-check, lint nor format
#   TS_WRITE_EXPECTED=1 TESTS_SELECTION='tests/training_status' scripts/tests.sh backend
#                                        writes the frozen outputs into a new set, stores it and points
#                                        frozen.lock at it; backend alone, never over TS_FIXTURES
#   TESTS_SELECTION='^week page: ' scripts/tests.sh mobile
#                                        the Playwright checks whose name matches that JavaScript
#                                        regular expression, after the three login ones: no
#                                        type-check; the build still runs
#
# A selection names exactly one suite. Its pass is not a green suite.
#
# backend   ruff, import-linter, pytest (with a disposable PostgreSQL), mypy, ty
# frontend  npm run check (type-check, lint, format, unit tests)
# mobile    type-check and build of the app's web layer, then its Playwright checks
#
# The training status tests compare against frozen outputs of real recordings, out of git. Each set
# is a full folder in the main checkout's research/audit/fixtures-sets/<id>/, never modified once
# stored. <id> is set_id below: the first 16 hex of the sha256 of `sha256sum` over every file, by
# relative name sorted under LC_ALL=C; names and bytes only, no mtime. backend/tests/training_status/
# frozen.lock names the set a tree is checked against, so a branch that freezes new outputs reddens
# no other. TS_FIXTURES set by hand overrides it. Without research/audit those tests skip; with it, a
# pointer that names no stored set is exit 4, never a skip.
#
# An ordinary pass mounts the set read-only; writing is the explicit TS_WRITE_EXPECTED. It works on a copy
# of the current set made inside the store (same file system, so storing it is one rename), keeps it only
# on a green pass, and rewrites frozen.lock last: a red or interrupted write leaves the pointer as it was.
# Two branches that change the outputs collide on frozen.lock at rebase. Resolve it by writing a set again
# on the rebased code and explaining the differences, never by taking one side: either side names a set
# the other's code does not produce.
#
# Exit: 0 every check passed · 1 a check failed · 2 usage · 4 a tool could not start, the frozen
#       set cannot be found, or the selection ran no test
set -uo pipefail

TREE=$(cd "$(dirname "$0")/.." && pwd)
MAIN=$(cd "$(git -C "$TREE" rev-parse --git-common-dir)/.." && pwd)   # the main checkout, for what git does not hold
SELECTION="${TESTS_SELECTION:-}"
if [ -n "$SELECTION" ]; then
  [ $# -eq 1 ] || {
    printf 'TESTS_SELECTION needs exactly one suite (backend, frontend or mobile), not: %s\n' "${*:-all three}" >&2; exit 2; }
fi
SUITES=("$@")
[ ${#SUITES[@]} -gt 0 ] || SUITES=(backend frontend mobile)
FAILED=()

say() { printf '\n== %s\n' "$*"; }
unusable() { printf '⛔ %s\n' "$*" >&2; exit 4; }

# Field 22 of /proc/<pid>/stat, counted after the last ")": the command name may hold spaces and parentheses.
starttime() {
  local stat fields
  { read -r stat < "/proc/$1/stat"; } 2>/dev/null || return 1
  read -r -a fields <<< "${stat##*) }"
  printf '%s' "${fields[19]}"
}

# Everything the pass starts carries this label; pid and start time, so a reused pid is not this pass.
export ENDURAIN_TESTS_LABEL="endurain-tests.owner=$$:$(starttime $$)"
NET="endurain-tests-$$"
CLIENT=
WRITE="${TS_WRITE_EXPECTED:+1}"
STORE="$MAIN/research/audit/fixtures-sets"
LOCK="$TREE/backend/tests/training_status/frozen.lock"
DRAFT=        # the set being written, removed on any exit that did not store it
LOCK_DRAFT=

# Bash runs a trap only once the foreground command returns: each client runs in the background and is
# waited on, so a signal does not wait for a client to finish. setsid makes it a group, killed whole: dx.sh
# and e2e.sh may still be queued on flock, and would start their container after this script is gone.
run() {
  setsid "$@" & CLIENT=$!
  wait "$CLIENT"; local code=$?
  CLIENT=
  return $code
}

# Until two readings a second apart find nothing: a killed client's create request may still land, and a
# --rm container still being removed holds the network.
release() {
  local ids empty=0
  for _ in $(seq 1 30); do
    ids=$(docker ps -aq --filter "label=$ENDURAIN_TESTS_LABEL")
    if [ -z "$ids" ]; then
      empty=$((empty + 1)); [ "$empty" -ge 2 ] && break
    else
      empty=0
      docker rm -fv $ids   # -v: postgres leaves an anonymous volume behind otherwise
    fi
    sleep 1
  done
  docker network rm "$NET"
} >/dev/null 2>&1

# Never writes to stdout: a closed window has killed the tee downstream.
on_exit() {
  local code=$?
  trap '' TERM INT HUP PIPE
  [ -z "$CLIENT" ] || kill -KILL -- "-$CLIENT" 2>/dev/null
  release
  # after release: the container writes into the draft until it is gone; sealed before its rename, hence u+w
  { [ -z "$DRAFT" ] || { chmod -R u+w "$DRAFT"; rm -rf -- "$DRAFT"; }
    [ -z "$LOCK_DRAFT" ] || rm -f -- "$LOCK_DRAFT"; } >/dev/null 2>&1
  exit $code
}
trap on_exit EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 141' PIPE
trap 'exit 143' TERM

# A pass killed outright (SIGKILL) ran no trap: the next one removes what it left, by label only. An owner
# still alive with the same start time is not touched (a pass started by hand, outside the lock, or this one).
sweep() {
  local kind id name owner gone=()
  # by id: a pass that reused the pid may have recreated the same names, under its own label, since the listing
  while read -r kind id name owner; do
    [[ $owner =~ ^([0-9]+):([0-9]+)$ ]] || continue   # not a label this script wrote
    [ "$(starttime "${BASH_REMATCH[1]}")" = "${BASH_REMATCH[2]}" ] && continue
    if [ "$kind" = container ]; then docker rm -fv "$id"; else docker network rm "$id"; fi >/dev/null 2>&1 &&
      gone+=("$name")
  done < <(
    docker ps -a --filter label=endurain-tests.owner \
      --format 'container {{.ID}} {{.Names}} {{.Label "endurain-tests.owner"}}'
    docker network ls --filter label=endurain-tests.owner \
      --format 'network {{.ID}} {{.Name}} {{.Label "endurain-tests.owner"}}'
  )
  [ ${#gone[@]} -eq 0 ] || say "removed what a killed pass left: ${gone[*]}"
}

set_id() {
  (cd "$1" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum) | sha256sum | cut -c1-16
}

# Leaves FIXTURES empty for no mount. Called before any container: a missing set is exit 4 with nothing started.
resolve_fixtures() {
  if [ -n "${TS_FIXTURES:-}" ]; then
    [ -d "$TS_FIXTURES" ] && FIXTURES=$TS_FIXTURES
    return 0
  fi
  [ -d "$MAIN/research/audit" ] || return 0
  local lock=$LOCK id=
  [ -f "$lock" ] || unusable "no frozen set pointer at $lock"
  id=$(<"$lock")
  # the pattern also keeps an empty id from mounting the whole store
  [[ $id =~ ^[0-9a-f]{16}$ ]] || unusable "$lock does not hold one 16-hex set id: '$id'"
  local set="$STORE/$id"
  [ -d "$set" ] || unusable "frozen set $id not found at $set"
  [ "$(set_id "$set")" = "$id" ] || unusable "frozen set $id at $set no longer matches its id: it was modified"
  FIXTURES=$set
}

# The current set, copied into a writable draft that FIXTURES then names.
open_draft() {
  DRAFT=$(mktemp -d "$STORE/.tmp-$$-XXXXXX") || unusable "cannot create a draft set in $STORE"
  chmod 755 "$DRAFT" && cp -a "$FIXTURES/." "$DRAFT/" && chmod -R u+w "$DRAFT" ||
    unusable "cannot copy $FIXTURES into $DRAFT"
  BASE_SET=$FIXTURES
  FIXTURES=$DRAFT
}

# Names only: the files hold health data.
changed_files() {
  (cd "$1" && find . -type f; cd "$2" && find . -type f) | LC_ALL=C sort -u | while read -r name; do
    cmp -s "$1/$name" "$2/$name" || printf '  %s\n' "${name#./}"
  done
}

# A stored set is never modified: an id already in the store keeps its folder and the draft is dropped.
store_draft() {
  local old new
  old=$(basename "$BASE_SET")
  new=$(set_id "$DRAFT")
  say "frozen set: $old -> $new"
  if [ "$new" = "$old" ]; then
    printf '  no output changed\n'
  else
    printf '  changed:\n'; changed_files "$BASE_SET" "$DRAFT"
  fi
  if [ -d "$STORE/$new" ]; then
    # the pointer would name outputs this code did not produce; the draft goes with on_exit
    [ "$(set_id "$STORE/$new")" = "$new" ] ||
      unusable "stored set $new at $STORE/$new no longer matches its id: it was modified"
    chmod -R u+w "$DRAFT" && rm -rf -- "$DRAFT" && DRAFT=
    printf '  %s already stored, kept as it is\n' "$new"
  else
    # sealed first: renaming a read-only folder within its parent is allowed. -T: never into an existing set.
    chmod -R a-w "$DRAFT" && mv -T "$DRAFT" "$STORE/$new" || unusable "cannot store the set as $STORE/$new"
    DRAFT=
    printf '  stored as %s\n' "$STORE/$new"
  fi
  [ "$new" = "$(<"$LOCK")" ] && return 0
  LOCK_DRAFT="$LOCK.tmp-$$"
  printf '%s\n' "$new" > "$LOCK_DRAFT" && mv -f "$LOCK_DRAFT" "$LOCK" || unusable "cannot rewrite $LOCK"
  LOCK_DRAFT=
  printf '  %s now names %s\n' "${LOCK#"$TREE"/}" "$new"
}

backend() {
  local image=endurain-tests:1 db="endurain-tests-pg-$$"
  docker image inspect "$image" >/dev/null 2>&1 ||
    docker build -q -t "$image" -f "$TREE/scripts/tests.Dockerfile" "$TREE/scripts" >/dev/null ||
    unusable "cannot build $image"
  docker network create --label "$ENDURAIN_TESTS_LABEL" "$NET" >/dev/null || unusable "cannot create network $NET"
  run docker run -d --rm --label "$ENDURAIN_TESTS_LABEL" --name "$db" --network "$NET" -e POSTGRES_USER=endurain \
    -e POSTGRES_PASSWORD=test -e POSTGRES_DB=endurain_test postgres:18 >/dev/null || unusable "cannot start PostgreSQL"
  for _ in $(seq 1 30); do docker exec "$db" pg_isready -q -U endurain -d endurain_test && break; sleep 1; done
  local mounts=()
  if [ -n "$WRITE" ]; then
    mounts=(-v "$FIXTURES":/fixtures -e TS_FIXTURES=/fixtures -e TS_WRITE_EXPECTED=1)
  elif [ -n "$FIXTURES" ]; then
    mounts=(-v "$FIXTURES":/fixtures:ro -e TS_FIXTURES=/fixtures)
  fi
  # as the calling user: tests of unreadable folders mean nothing to root
  run docker run --rm --label "$ENDURAIN_TESTS_LABEL" -v endurain-tests-cache:/cache "$image" \
    chown -R "$(id -u):$(id -g)" /cache ||
    unusable "cannot prepare endurain-tests-cache"
  # the whole tree: some backend tests read docker/
  run docker run --rm --label "$ENDURAIN_TESTS_LABEL" --network "$NET" -u "$(id -u):$(id -g)" -e HOME=/tmp \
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
  release
  return $code
}

frontend() {
  # node_modules in a volume named after the lock file: one install per lock, none in the tree
  local modules="endurain-fe-$(sha256sum "$TREE/frontend/package-lock.json" | cut -c1-12)"
  run docker run --rm --label "$ENDURAIN_TESTS_LABEL" -v "$modules":/app/node_modules node:24-slim \
    chown "$(id -u):$(id -g)" /app/node_modules ||
    unusable "cannot prepare $modules"
  run docker run --rm --label "$ENDURAIN_TESTS_LABEL" -u "$(id -u):$(id -g)" -e HOME=/tmp -v "$TREE/frontend":/app \
    -v "$modules":/app/node_modules -e TESTS_SELECTION="$SELECTION" -w /app node:24-slim sh -c '
      set -e
      npm ls >/dev/null 2>&1 || npm ci --no-audit --no-fund
      if [ -n "$TESTS_SELECTION" ]; then
        # split into vitest arguments, never globbed nor evaluated
        set +e -f; echo "-- vitest run $TESTS_SELECTION"
        report=/tmp/vitest-selection.json
        npx vitest run --passWithNoTests --reporter=default --reporter=json --outputFile.json="$report" \
          $TESTS_SELECTION
        code=$?
        # --passWithNoTests turns "no file matched" into exit 0: only the report tells it from a pass
        [ -f "$report" ] || { echo "-- vitest wrote no report (exit $code)"; exit 4; }
        ran=$(node -p "r = require(process.argv.at(-1));
          r.numFailedTestSuites + r.numFailedTests > 0 ? 1 : r.numPassedTests === 0 ? 4 : 0" "$report") || exit 4
        case $ran in
          1) exit 1 ;;
          4) echo "-- the selection ran no test (wrong path, nothing matched)"; exit 4 ;;
          *) [ "$code" = 0 ] || exit 1; exit 0 ;;
        esac
      fi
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
  if [ -z "$SELECTION" ]; then run "$web/scripts/dx.sh" npm run type-check || return 1; fi
  run "$web/scripts/dx.sh" npm run build &&
    run env TRAINING_STATUS_FIXTURE="$fixture" TESTS_SELECTION="$SELECTION" "$web/scripts/e2e.sh"
}

for suite in "${SUITES[@]}"; do
  case "$suite" in
    backend|frontend|mobile) ;;
    *) printf 'unknown suite: %s (backend, frontend, mobile)\n' "$suite" >&2; exit 2 ;;
  esac
done
if [ -n "$WRITE" ]; then
  [ "${SUITES[*]}" = backend ] || { printf 'TS_WRITE_EXPECTED needs the backend suite alone, not: %s\n' "${SUITES[*]}" >&2; exit 2; }
  [ -z "${TS_FIXTURES:-}" ] || { printf 'TS_WRITE_EXPECTED writes a new set from frozen.lock; unset TS_FIXTURES\n' >&2; exit 2; }
  [ -d "$MAIN/research/audit" ] || unusable "TS_WRITE_EXPECTED: no $MAIN/research/audit to write a set into"
fi
FIXTURES=
[[ " ${SUITES[*]} " != *" backend "* ]] || resolve_fixtures
[ -z "$WRITE" ] || open_draft
sweep

for suite in "${SUITES[@]}"; do
  say "$suite"
  "$suite"; code=$?
  [ "$code" = 4 ] && { say "$suite: could not run"; exit 4; }   # not a red: no verdict at all
  if [ "$code" = 0 ]; then say "$suite: passed"; else say "$suite: FAILED"; FAILED+=("$suite"); fi
done

if [ ${#FAILED[@]} -gt 0 ]; then
  printf '\n⛔ failed: %s\n' "${FAILED[*]}"
  exit 1
fi
[ -z "$WRITE" ] || store_draft
if [ -n "$SELECTION" ]; then
  printf '\n✅ passed: %s selection only (%s), not the suite\n' "${SUITES[0]}" "$SELECTION"
  exit 0
fi
printf '\n✅ passed: %s\n' "${SUITES[*]}"
