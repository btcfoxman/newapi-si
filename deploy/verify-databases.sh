#!/usr/bin/env bash
# Isolated test databases on an ephemeral GitHub-hosted runner.
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test ! -e .env
umask 077
image=ghcr.io/btcfoxman/newapi-si:$IMAGE_TAG
mysql_password=$(openssl rand -hex 32)
echo "::add-mask::$mysql_password"
printf 'SESSION_SECRET=%s\n' "$(openssl rand -hex 32)" > .env
mysql_image=mysql:8.4@sha256:32e5836cf9530d670b55a27114f647c7d6bca27efacb87b47f83b41e7362c378
for dependency in "$(docker compose -f postgres-compose.yml config --images)" "$mysql_image"; do
    for attempt in 1 2 3; do
        if timeout 120 docker pull -q "$dependency"; then break; fi
        sleep "$((attempt * 3))"
    done
    docker image inspect "$dependency" > /dev/null
done
bash init-postgres.sh
cat .secrets/postgres.env >> .env
docker compose config --quiet
docker compose up -d --no-build --pull never --wait --wait-timeout 120
url=http://127.0.0.1:3010/api/setup
curl -fsS "$url" | jq -e '.data.status == false and .data.database_type == "postgres"'
docker compose stop newapi-si
pg=(docker exec -i newapi-si-postgres)
"${pg[@]}" psql -U newapi -Atc 'SHOW server_version'
"${pg[@]}" pg_dump -U newapi -s -O -x newapi > ../postgres-schema.sql
"${pg[@]}" createdb -U postgres -O newapi rehearsal
"${pg[@]}" psql -Xq -U newapi -d rehearsal -v ON_ERROR_STOP=1 < ../postgres-schema.sql

docker network create ci-databases
docker run -d --name ci-mysql --network ci-databases -e MYSQL_DATABASE=newapi \
    -e MYSQL_ROOT_PASSWORD="$mysql_password" -e MYSQL_USER=newapi -e MYSQL_PASSWORD="$mysql_password" \
    "$mysql_image"
for engine in sqlite mysql; do
    dsn=local
    if [[ $engine == mysql ]]; then
        for attempt in {1..60}; do
            if docker exec -e MYSQL_PWD="$mysql_password" ci-mysql mysql -h127.0.0.1 -unewapi -Nse 'SELECT VERSION()' newapi 2>/dev/null; then break; fi
            sleep 2
        done
        dsn="newapi:$mysql_password@tcp(ci-mysql:3306)/newapi?charset=utf8mb4&parseTime=true"
    fi
    docker run -d --name "ci-$engine-app" --network ci-databases -p 127.0.0.1:3010:3000 \
        -e SQL_DSN="$dsn" -e SQLITE_PATH=/data/source.db -e SESSION_SECRET="$(openssl rand -hex 32)" \
        -e GENERATE_DEFAULT_TOKEN=false -e CRITICAL_RATE_LIMIT=1 "$image"
    curl --retry 12 --retry-delay 2 --retry-all-errors -fsS "$url" | jq -e --arg engine "$engine" '.data.database_type == $engine and .data.status == false'
    pw="Aa1!$(openssl rand -hex 12)"
    jq -nc --arg pw "$pw" '{username:"ciadmin", password:$pw, confirmPassword:$pw}' |
        curl -fsS -H 'Content-Type: application/json' --data-binary @- "$url" | jq -e '.success'
    docker restart "ci-$engine-app"
    curl --retry 12 --retry-delay 2 --retry-all-errors -fsS "$url" | jq -e '.data.status'
    # The disposable user's login consumes the one IP slot. Payment must reach
    # validation once and retain its own account limit. No order is created.
    CI_PASSWORD="$pw" python3 - <<'PY'
import os
import requests

base = 'http://127.0.0.1:3010/api'
login = requests.post(base + '/user/login', timeout=10, json={
    'username': 'ciadmin', 'password': os.environ['CI_PASSWORD'],
})
assert login.status_code == 200 and login.json()['success']
session = login.json()['data']
headers = {'Authorization': 'Bearer ' + session['access_token'],
           'New-Api-User': str(session['user']['id'])}
assert requests.get(base + '/ratio_config', timeout=10).status_code == 429
payment = base + '/user/pay'
invalid = {'amount': 0, 'payment_method': 'usdt.trc20'}
assert requests.post(payment, json=invalid, timeout=10).status_code == 401
first = requests.post(payment, headers=headers, json=invalid, timeout=10)
assert first.status_code == 200 and first.json()['message'] == 'error'
limited = requests.post(payment, headers=headers, json=invalid, timeout=10)
assert limited.status_code == 429 and int(limited.headers['Retry-After']) > 0
print('Login and payment limits are independent, with payment authentication enforced.')

# Verify the public catalog against the real option store without any upstream calls.
import json
catalog = {
    'data': [{'model_name': 'video', 'description': 'Video model', 'quota_type': 1,
              'model_price': 0.1, 'enable_groups': ['default', 'private'],
              'group_model_price': {'default': 0.2, 'private': 0.01},
              'group_pricing_rule': {'default': {'billing_mode': 'per_second'}, 'private': {}},
              'supported_endpoint_types': ['openai-video']},
             {'model_name': 'hidden', 'enable_groups': ['private']}],
    'supported_endpoint': {'openai-video': {'path': '/v1/videos', 'method': 'POST'}},
}
for key, value in [('IAPICatalogLocale_zh', {'descriptions': {'video': '视频模型'}}),
                   ('IAPIPublicCatalog', catalog)]:
    assert requests.put(base + '/option/', headers=headers, timeout=10,
                        json={'key': key, 'value': json.dumps(value)}).json()['success']
for query, description in [('', 'Video model'), ('?lang=zhCN', '视频模型'), ('?lang=xx', 'Video model')]:
    result = requests.get(base + '/pricing' + query, headers=headers, timeout=10).json()
    assert len(result['data']) == 1, result
    row = result['data'][0]
    assert row['description'] == description and row['available'] is False
    assert row['enable_groups'] == ['default'] and row['group_model_price'] == {'default': 0.2}
    assert list(row['group_pricing_rule']) == ['default']
assert not requests.get(base + '/pricing?scope=active', headers=headers, timeout=10).json()['data']
print('Catalog locale, group visibility and routing isolation passed.')
PY
    docker stop "ci-$engine-app"
done
docker cp ci-sqlite-app:/data/. ../sqlite-source
python3 - <<'PY'
import sqlite3
with sqlite3.connect("../sqlite-source/source.db") as db:
    db.execute("UPDATE sqlite_sequence SET seq=100 WHERE name='users'")
    db.execute("INSERT INTO tokens (user_id, key, name, deleted_at) VALUES (1, 'ci-deleted', 'archived', '2026-12-03 11:32:26.663872813+08:00')")
PY
python3 import-sqlite.py ../sqlite-source/source.db rehearsal
export SQL_DSN="$(sed 's/^SQL_DSN=//;s@/newapi?@/rehearsal?@' .secrets/postgres.env)"
for run in 1 2; do
    docker compose up -d --no-build --pull never --wait --wait-timeout 120
    curl -fsS "$url" | jq -e '.success and .data.status'
    test "$("${pg[@]}" psql -U newapi -d rehearsal -Atc "SELECT count(*) FROM users WHERE username='ciadmin' AND role=100")" = 1
    test "$("${pg[@]}" psql -U newapi -d rehearsal -Atc "SELECT count(*) FROM tokens WHERE name='archived' AND deleted_at='2026-12-03 03:32:26.663873+00'")" = 1
    test "$("${pg[@]}" psql -U newapi -d rehearsal -Atc "SELECT last_value >= 100 FROM users_id_seq")" = t
    docker compose stop newapi-si
    if [[ $run == 1 ]]; then
        "${pg[@]}" pg_dump -U newapi -Fc rehearsal > ../rehearsal.dump
        bash restore-postgres.sh rehearsal ../rehearsal.dump
    fi
done
unset SQL_DSN
docker compose up -d --no-build --pull never --wait --wait-timeout 120
