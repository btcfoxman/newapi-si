#!/usr/bin/env bash
# Renew with the upstream prebuilt ACME client; never build on this server.
set -euo pipefail
base=/data/docker/newapi-si
image=neilpang/acme.sh@sha256:a4970c06a7412a91216539ef5a4d92be86c0659a2f209ed4fd5d287cf3002585
before=$(sha256sum "$base/ssl/fullchain.pem")
docker run --rm --network host \
    -v "$base/acme-state:/acme.sh" \
    -v "$base/acme:/acme-webroot" \
    -v "$base/ssl:/ssl" \
    "$image" --cron --home /acme.sh
after=$(sha256sum "$base/ssl/fullchain.pem")
if [[ $before != "$after" ]]; then
    docker exec newapi-si-nginx nginx -c /etc/nginx/newapi-si/nginx.conf -t
    docker exec newapi-si-nginx nginx -c /etc/nginx/newapi-si/nginx.conf -s reload
fi
