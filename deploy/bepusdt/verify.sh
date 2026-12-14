#!/usr/bin/env bash
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
cd "$(dirname "$0")"
export POSTGRESQL_DSN="postgres://postgres:$(openssl rand -hex 20)@bep-ci-db:5432/postgres?sslmode=disable"
trap 'docker compose down; docker rm -f bep-ci-db; docker network rm newapi-si-database' EXIT
docker network create --internal newapi-si-database
db_image=$(docker compose -f ../postgres-compose.yml config --format json | jq -r '.services.postgres.image')
docker run -d --name bep-ci-db --network newapi-si-database \
  -e POSTGRES_PASSWORD="$(echo "$POSTGRESQL_DSN" | cut -d: -f3 | cut -d@ -f1)" "$db_image"
for i in {1..40}; do
  if docker exec bep-ci-db pg_isready -h 127.0.0.1 -U postgres; then break; fi
  sleep 1
done
docker compose up --pull never --no-build -d --wait --wait-timeout 90
python3 verify.py
docker compose restart
curl --retry-all-errors --retry 6 -fsS http://127.0.0.1:3088/checkout/official/assets/locales/en.json >/dev/null
test "$(docker exec bep-ci-db psql -U postgres -Atc 'SELECT count(*) FROM bep_order')" = 10
