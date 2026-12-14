#!/usr/bin/env bash
# Run once from the deployment directory, with the pinned image already pulled.
set -euo pipefail
umask 077
test ! -e postgres-data
test ! -e .secrets/postgres-admin
test ! -e .secrets/postgres.env
mkdir -p .secrets
chmod 700 .secrets
openssl rand -hex 32 > .secrets/postgres-admin
# The entrypoint re-reads this single mounted file as the postgres UID.
chmod 444 .secrets/postgres-admin
password=$(openssl rand -hex 32)
printf 'SQL_DSN=postgresql://newapi:%s@postgres:5432/newapi?sslmode=disable\n' "$password" > .secrets/postgres.env
docker compose -f postgres-compose.yml up -d --no-build --pull never --wait --wait-timeout 120
docker exec -i newapi-si-postgres psql -X -v ON_ERROR_STOP=1 -U postgres <<SQL
CREATE ROLE newapi LOGIN PASSWORD '$password';
CREATE DATABASE newapi OWNER newapi;
REVOKE CONNECT ON DATABASE newapi FROM PUBLIC;
GRANT CONNECT ON DATABASE newapi TO newapi;
SQL
