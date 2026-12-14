#!/usr/bin/env bash
# Stop the app first. Restore into a fresh database and preserve the old copy.
set -euo pipefail
[[ $# == 2 && ($1 == newapi || $1 == rehearsal) && -s $2 ]] || exit 2
stamp=$(date -u +%Y%m%dT%H%M%SZ)
docker exec newapi-si-postgres createdb -U postgres -O newapi "restore_$stamp"
docker exec -i newapi-si-postgres pg_restore -U newapi -d "restore_$stamp" \
    --exit-on-error --single-transaction --no-owner --no-privileges < "$2"
docker exec -i newapi-si-postgres psql -X -U postgres -v ON_ERROR_STOP=1 <<SQL
BEGIN;
REVOKE CONNECT ON DATABASE "restore_$stamp" FROM PUBLIC;
ALTER DATABASE "$1" RENAME TO "failed_$stamp";
ALTER DATABASE "restore_$stamp" RENAME TO "$1";
COMMIT;
SQL
