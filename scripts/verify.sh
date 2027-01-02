#!/bin/bash
# Runs every check, then lists what failed. Needs the app running:
#   docker compose up --build --detach --wait
set -uo pipefail
cd "$(dirname "$0")/.."
failed=()

check() {
  local name=$1
  shift
  echo "==> $name"
  "$@" || failed+=("$name")
}
in_api() { docker compose exec -T api "$@"; }
in_web() { docker compose exec -T web "$@"; }

# The web container installs its packages when it starts, so "started" is not "ready".
wait_for_web() {
  local end=$((SECONDS + 300))
  while ((SECONDS < end)); do
    in_web node -e 'fetch("http://localhost:3000/").then(() => process.exit(0), () => process.exit(1))' \
      2>/dev/null && return 0
    sleep 2
  done
  return 1
}

# R14: no address is written in code.
no_addresses() {
  local found
  found=$(grep -rnE --exclude-dir=__pycache__ 'localhost|127\.0\.0\.1' api/app web/src)
  case $? in
    0) echo "$found"; return 1 ;;
    1) return 0 ;;
    *) return 1 ;;
  esac
}

if ! wait_for_web; then
  echo "The web app is not answering. Start everything with: docker compose up --build" >&2
  exit 1
fi

check "no addresses in code (R14)" no_addresses
check "ruff" in_api ruff check .
check "ruff format" in_api ruff format --check .
check "mypy" in_api mypy
check "pytest" in_api pytest --cov
check "API types are up to date" ./scripts/gen-api-types.sh --check
check "eslint" in_web npm run lint
check "next typegen" in_web npx --no-install next typegen
check "tsc" in_web npx --no-install tsc --noEmit
check "vitest" in_web npx --no-install vitest run --allowOnly=false
check "next build" docker compose exec -T -e NODE_ENV=production web npm run build

echo
if ((${#failed[@]})); then
  echo "FAILED:"
  printf '  - %s\n' "${failed[@]}"
  exit 1
fi
echo "All checks passed"
