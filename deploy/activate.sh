#!/usr/bin/env bash
# Activate only an application image already built and validated by GitHub Actions.
set -Eeuo pipefail
[[ $EUID -eq 0 && $# -eq 1 && $1 =~ ^[0-9a-f]{40}$ ]] || exit 2
commit=$1
base=/data/docker/newapi-si
release=$base/releases/$commit
[[ $(readlink -f "$base") == "$base" && $(readlink -f "$release") == "$release" ]] || exit 2
test -s "$base/.env"
test "$(cat "$release/SOURCE_COMMIT")" = "$commit"
cd "$release"
sha256sum -c SHA256SUMS
expected_id=$(python3 - "$commit" <<'PY'
import hashlib,json,sys,tarfile
with tarfile.open('newapi-si-image.tar.gz','r:gz') as archive:
    manifest=json.load(archive.extractfile('manifest.json'))
    assert len(manifest)==1
    assert manifest[0]['RepoTags']==['ghcr.io/btcfoxman/newapi-si:'+sys.argv[1]]
    config=archive.extractfile(manifest[0]['Config']).read()
    print('sha256:'+hashlib.sha256(config).hexdigest())
PY
)
docker load --input newapi-si-image.tar.gz
image=ghcr.io/btcfoxman/newapi-si:$commit
test "$(docker image inspect --format '{{.Id}}' "$image")" = "$expected_id"
export IMAGE_REGISTRY=ghcr.io IMAGE_NAMESPACE=btcfoxman IMAGE_NAME=newapi-si IMAGE_TAG=$commit
docker compose --project-directory "$base" -f "$release/docker-compose.yml" config --quiet
cd "$base"
previous=
stamp=$(date -u +%Y%m%dT%H%M%SZ)
backup=$base/backups/$stamp
if docker container inspect newapi-si >/dev/null 2>&1; then
    test "$(docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}}' newapi-si)" = newapi-si
    previous=$(cat .current-release)
    [[ $previous =~ ^[0-9a-f]{40}$ ]] || exit 2
    install -d -m 700 "$backup"
    IMAGE_TAG=$previous docker compose stop newapi-si
    if ! tar -czf "$backup/state.tar.gz" .env docker-compose.yml .current-release .current-image-id data; then
        IMAGE_TAG=$previous docker compose up -d --no-build --pull never --wait --wait-timeout 180 newapi-si
        exit 1
    fi
    chmod 600 "$backup/state.tar.gz"
fi

rollback() {
    trap - ERR
    echo 'Activation failed; preserving logs and restoring the prior release.' >&2
    docker compose stop newapi-si || true
    if [[ -n $previous ]]; then
        if [[ -d data ]]; then mv data "$backup/failed-data"; fi
        tar -xzf "$backup/state.tar.gz" -C "$base"
        IMAGE_TAG=$previous docker compose up -d --no-build --pull never --wait --wait-timeout 180 newapi-si
    fi
    exit 1
}
trap rollback ERR
install -m 644 "$release/docker-compose.yml" docker-compose.yml
docker compose up -d --no-build --pull never --wait --wait-timeout 180 newapi-si
curl -q --noproxy '*' --fail --silent --show-error --max-time 10 http://127.0.0.1:3010/api/status |
    python3 -c 'import json,sys; assert json.load(sys.stdin)["success"] is True'
printf '%s\n' "$commit" > .current-release
printf '%s\n' "$expected_id" > .current-image-id
chmod 640 .current-release .current-image-id
trap - ERR
echo "Activated newapi-si commit $commit"
