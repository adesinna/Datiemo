#!/bin/bash
# Builds the two production images and checks that they work together. It uses made-up
# settings and a throwaway database in memory, so it never touches your real data.
set -euo pipefail
cd "$(dirname "$0")/.."
name=datiemo-prod-check-$$
work=$(mktemp -d)

clean_up() {
  local status=$?
  if ((status)); then
    for part in api web; do docker logs --tail 50 "$name-$part" 2>&1 || true; done
  fi
  docker rm -f "$name-web" "$name-api" "$name-db" >/dev/null 2>&1 || true
  docker network rm "$name" >/dev/null 2>&1 || true
  docker image rm "$name-api" "$name-web" >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap clean_up EXIT

fail() { echo "FAILED: $1" >&2; exit 1; }

# retry <seconds> <command...>
retry() {
  local end=$((SECONDS + $1))
  shift
  until "$@"; do
    ((SECONDS < end)) || return 1
    sleep 1
  done
}

echo "==> build"
docker build --quiet --target prod --tag "$name-api" api >/dev/null
docker build --quiet --target prod --tag "$name-web" web >/dev/null

echo "==> start"
password=$(openssl rand -hex 24)
settings=(
  --env APP_ENV=production
  --env APP_BASE_URL=https://app.example.test
  --env LINK_SECRET="$(openssl rand -hex 24)"
  --env DATABASE_URL="postgresql+asyncpg://datiemo:$password@$name-db:5432/datiemo"
)
docker network create "$name" >/dev/null
docker run --detach --name "$name-db" --network "$name" --tmpfs /var/lib/postgresql/data \
  --env POSTGRES_USER=datiemo --env POSTGRES_PASSWORD="$password" --env POSTGRES_DB=datiemo \
  postgres:16 postgres -c log_error_verbosity=terse >/dev/null
# Over the network, because the image's own set-up step answers only on a local socket.
retry 60 docker exec "$name-db" pg_isready -q -h "$name-db" -U datiemo || fail "the database did not start"

docker run --rm --network "$name" "${settings[@]}" "$name-api" alembic upgrade head
docker run --detach --name "$name-api" --network "$name" "${settings[@]}" "$name-api" >/dev/null
docker run --detach --name "$name-web" --network "$name" --publish 127.0.0.1::3000 \
  --env APP_BASE_URL=https://app.example.test --env API_INTERNAL_URL="http://$name-api:8000" \
  --env API_AUTH_MODE=none --env CLIENT_IP_FROM_END=1 "$name-web" >/dev/null
url=http://$(docker port "$name-web" 3000/tcp | head -1)

page_says() { curl --silent --max-time 15 "$url/" > "$work/page" && grep -qF "$1" "$work/page"; }

echo "==> check"
retry 60 page_says "Everything is working" || fail "the page does not say that everything is working"
curl --silent --fail "$url/api/health" | grep -qF '"database":"ok"' || fail "/api/health"
curl --silent --head "$url/" | grep -qi '^content-security-policy:' || fail "the security headers are missing"
for part in api web; do
  uid=$(docker exec "$name-$part" id -u) || fail "cannot look inside $part"
  [[ $uid != 0 ]] || fail "$part runs as root"
done
docker exec "$name-api" python -c 'import importlib.util as i, sys; sys.exit(i.find_spec("pytest") is not None)' \
  || fail "test tools are in the API image"

docker stop "$name-db" >/dev/null
retry 20 page_says "The database is not answering" || fail "the page does not say that the database is down"
docker stop "$name-api" >/dev/null
retry 20 page_says "reach the server" || fail "the page does not say that the API is down"

echo "The production images work"
