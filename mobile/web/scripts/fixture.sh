#!/bin/sh
# Writes tests/fixtures/status.json and status-unknown.json with tests/fixtures/gen_status.py, in the application
# image, against the backend of the tree that holds this script: that tree read-only, no network, dummy settings.
# Another output name, inside tests/fixtures: scripts/fixture.sh other.json (and other-unknown.json)
WEB="$(cd "$(dirname "$0")/.." && pwd)"
TREE="$(cd "$WEB/../.." && pwd)"
exec docker run --rm --network none -u "$(id -u):$(id -g)" \
  -v "$TREE:/work:ro" -v "$WEB/tests/fixtures:/out" \
  -e PYTHONPATH=/work/backend/app -e PYTHONDONTWRITEBYTECODE=1 -e HOME=/tmp \
  -e DB_PASSWORD=dummy -e SECRET_KEY=dummydummydummydummydummydummydummy \
  -e FERNET_KEY=ZHVtbXlkdW1teWR1bW15ZHVtbXlkdW1teWR1bW15ZHU= -e ENDURAIN_HOST=http://localhost \
  --entrypoint python endurain-local:dev /out/gen_status.py "/out/${1:-status.json}"
