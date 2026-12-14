#!/usr/bin/env bash
# One-time provisioning for a new payment database on the local PostgreSQL service.
set -euo pipefail
umask 077
cd /data/docker/newapi-si
test "$(id -u)" = 0
test ! -e bepusdt/.env
install -d -m 700 bepusdt
password=$(openssl rand -hex 32)
docker exec -i newapi-si-postgres psql -X -U postgres -v ON_ERROR_STOP=1 <<SQL
CREATE ROLE bepusdt LOGIN PASSWORD '$password';
CREATE DATABASE bepusdt OWNER bepusdt;
REVOKE CONNECT ON DATABASE bepusdt FROM PUBLIC;
GRANT CONNECT ON DATABASE bepusdt TO bepusdt;
SQL
printf 'POSTGRESQL_DSN=postgres://bepusdt:%s@postgres:5432/bepusdt?sslmode=disable&connect_timeout=5&timezone=UTC\n' "$password" > bepusdt/.env
