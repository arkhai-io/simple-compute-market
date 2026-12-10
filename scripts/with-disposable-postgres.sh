#!/usr/bin/env bash
# Run a command against a disposable PostgreSQL server, then remove the server.
#
# The server runs in a container of its own, published on a free loopback port,
# and the command finds it in ARKHAI_TEST_POSTGRES_URL. The container is removed
# however the command ends, and the command's exit status is this script's.
# POSTGRES_IMAGE names the server's image.
#
#   bash scripts/with-disposable-postgres.sh make test-registry-postgres
set -euo pipefail

if [ "$#" -eq 0 ]; then
  echo "usage: $0 <command> [args...]" >&2
  exit 2
fi

image="${POSTGRES_IMAGE:-postgres:16-alpine}"
name="arkhai-test-postgres-$$"

docker run --detach --rm --name "$name" \
  --env POSTGRES_USER=test --env POSTGRES_PASSWORD=test --env POSTGRES_DB=test \
  --publish 127.0.0.1::5432 "$image" >/dev/null
trap 'docker rm --force "$name" >/dev/null 2>&1 || true' EXIT

# The image's first start initialises the database on a server listening on its
# socket alone, then restarts it on TCP; only the restarted server answers here.
ready=0
for _ in $(seq 1 60); do
  if docker exec "$name" pg_isready --host 127.0.0.1 --username test --dbname test >/dev/null 2>&1; then
    ready=1
    break
  fi
  sleep 1
done
if [ "$ready" -ne 1 ]; then
  echo "the disposable PostgreSQL server in $name did not become ready" >&2
  docker logs "$name" >&2 || true
  exit 1
fi

port="$(docker port "$name" 5432/tcp | head -n 1 | sed 's/.*://')"
ARKHAI_TEST_POSTGRES_URL="postgresql://test:test@127.0.0.1:${port}/test" "$@"
