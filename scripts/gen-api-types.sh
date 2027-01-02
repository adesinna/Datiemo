#!/bin/bash
# Makes web/src/lib/api-types.ts from the API. With --check, only compares.
set -euo pipefail
cd "$(dirname "$0")/.."
out=web/src/lib/api-types.ts
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

docker compose exec -T api python -c \
  'import json; from app.main import app; print(json.dumps(app.openapi()))' > "$work/openapi.json"
docker compose exec -T web npx --no-install openapi-typescript < "$work/openapi.json" > "$work/api-types.ts"
[[ -s $work/api-types.ts ]] || { echo "No types were made" >&2; exit 1; }

if [[ ${1:-} == --check ]]; then
  diff -u "$out" "$work/api-types.ts" || { echo "API types are out of date. Run ./scripts/gen-api-types.sh" >&2; exit 1; }
else
  mkdir -p "$(dirname "$out")"
  cp "$work/api-types.ts" "$out"
  echo "Wrote $out"
fi
