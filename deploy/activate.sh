#!/usr/bin/env bash
# Activate only an application image already built and validated by GitHub Actions.
set -Eeuo pipefail
[[ $EUID -eq 0 && $# -eq 1 && $1 =~ ^[0-9a-f]{40}$ ]] || exit 2
commit=$1
base=/data/docker/newapi-si
release=$base/releases/$commit
[[ $(readlink -f "$base") == "$base" && $(readlink -f "$release") == "$release" ]] || exit 2
test -s "$base/.env"
# The release snapshot and rollback below cover this local database only.
grep -Eq '^SQL_DSN=postgresql://newapi:[0-9a-f]{64}@postgres:5432/newapi\?sslmode=disable$' "$base/.env"
test "$(grep -c '^SQL_DSN=' "$base/.env")" = 1
unset SQL_DSN
umask 077
test "$(cat "$release/SOURCE_COMMIT")" = "$commit"
cd "$release"
registry=ghcr.io
expected_manifest_id=
verify_image_id() {
    local actual_id
    actual_id=$(docker image inspect --format '{{.Id}}' "$1")
    # Classic Docker reports the config digest; the containerd image store
    # reports the manifest digest. Both must match authenticated CI metadata.
    [[ $actual_id == "$expected_id" || ( -n $expected_manifest_id && $actual_id == "$expected_manifest_id" ) ]]
}
if test -s IMAGE_REFERENCE; then
    reference=$(cat IMAGE_REFERENCE)
    expected_id=$(cat IMAGE_ID)
    [[ $reference =~ ^ccr\.ccs\.tencentyun\.com/btcfoxman/newapi-si@sha256:[0-9a-f]{64}$ ]] || exit 2
    [[ $expected_id =~ ^sha256:[0-9a-f]{64}$ ]] || exit 2
    expected_manifest_id=${reference##*@}
    timeout 180 docker pull "$reference"
    verify_image_id "$reference"
    registry=ccr.ccs.tencentyun.com
    docker tag "$reference" "$registry/btcfoxman/newapi-si:$commit"
else
    sha256sum -c SHA256SUMS
    image_ids=$(python3 - "$commit" <<'PY'
import hashlib,json,sys,tarfile
with tarfile.open('newapi-si-image.tar.gz','r:gz') as archive:
    manifest=json.load(archive.extractfile('manifest.json'))
    assert len(manifest)==1
    assert manifest[0]['RepoTags']==['ghcr.io/btcfoxman/newapi-si:'+sys.argv[1]]
    config=archive.extractfile(manifest[0]['Config']).read()
    config_id='sha256:'+hashlib.sha256(config).hexdigest()
    manifest_id=''
    if 'index.json' in archive.getnames():
        index=json.load(archive.extractfile('index.json'))
        for descriptor in index.get('manifests',[]):
            digest=descriptor['digest']
            blob=archive.extractfile('blobs/'+digest.replace(':','/')).read()
            candidate=json.loads(blob)
            if candidate.get('config',{}).get('digest') == config_id:
                assert digest == 'sha256:'+hashlib.sha256(blob).hexdigest()
                manifest_id=digest
                break
    print(config_id,manifest_id)
PY
)
    read -r expected_id expected_manifest_id <<< "$image_ids"
    [[ $expected_id =~ ^sha256:[0-9a-f]{64}$ ]] || exit 2
    docker load --input newapi-si-image.tar.gz
fi
image=$registry/btcfoxman/newapi-si:$commit
verify_image_id "$image"
export IMAGE_REGISTRY=$registry IMAGE_NAMESPACE=btcfoxman IMAGE_NAME=newapi-si IMAGE_TAG=$commit
docker compose --project-directory "$base" -f "$release/docker-compose.yml" config --quiet
cd "$base"
previous=
previous_registry=ghcr.io
stamp=$(date -u +%Y%m%dT%H%M%SZ)
backup=$base/backups/$stamp
if docker container inspect newapi-si >/dev/null 2>&1; then
    test "$(docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}}' newapi-si)" = newapi-si
    previous=$(cat .current-release)
    [[ $previous =~ ^[0-9a-f]{40}$ ]] || exit 2
    if test -s .current-registry; then previous_registry=$(cat .current-registry); fi
    [[ $previous_registry == ghcr.io || $previous_registry == ccr.ccs.tencentyun.com ]] || exit 2
    printf '%s\n' "$previous_registry" > .current-registry
    install -d -m 700 "$backup"
    docker exec newapi-si-postgres pg_isready -U newapi -d newapi
    IMAGE_REGISTRY=$previous_registry IMAGE_TAG=$previous docker compose stop newapi-si
    if ! docker exec newapi-si-postgres pg_dump -U newapi -Fc newapi > "$backup/newapi.dump" ||
       ! docker exec -i newapi-si-postgres pg_restore --list < "$backup/newapi.dump" >/dev/null ||
       ! tar -czf "$backup/state.tar.gz" .env docker-compose.yml postgres-compose.yml .current-release .current-image-id .current-registry data; then
        IMAGE_REGISTRY=$previous_registry IMAGE_TAG=$previous docker compose up -d --no-build --pull never --wait --wait-timeout 180 newapi-si
        exit 1
    fi
    chmod 600 "$backup/state.tar.gz"
fi

rollback() {
    trap - ERR
    echo 'Activation failed; preserving logs and restoring the prior release.' >&2
    docker compose stop newapi-si || true
    if [[ -n $previous ]]; then
        bash "$release/restore-postgres.sh" newapi "$backup/newapi.dump"
        if [[ -d data ]]; then mv data "$backup/failed-data"; fi
        tar -xzf "$backup/state.tar.gz" -C "$base"
        IMAGE_REGISTRY=$previous_registry IMAGE_TAG=$previous docker compose up -d --no-build --pull never --wait --wait-timeout 180 newapi-si
    fi
    exit 1
}
trap rollback ERR
install -m 644 "$release/docker-compose.yml" docker-compose.yml
docker compose up -d --no-build --pull never --wait --wait-timeout 180 newapi-si
curl -q --noproxy '*' --fail --silent --show-error --max-time 10 http://127.0.0.1:3010/api/status |
    python3 -c 'import json,sys; assert json.load(sys.stdin)["success"] is True'
docker exec newapi-si-postgres psql -X -U newapi -d newapi -Atc \
    "SELECT EXISTS (SELECT FROM pg_stat_activity WHERE datname='newapi' AND usename='newapi' AND client_addr IS NOT NULL)" | grep -qx t
printf '%s\n' "$commit" > .current-release
printf '%s\n' "$expected_id" > .current-image-id
printf '%s\n' "$registry" > .current-registry
chmod 640 .current-release .current-image-id .current-registry
trap - ERR
echo "Activated newapi-si commit $commit"
