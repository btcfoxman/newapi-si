# newapi.si deployment

This repository mirrors QuantumNous/new-api main, including upstream history and attribution. Only the main branch is published. Site deployment files are maintained separately under `deploy/`.

- Frontend: the existing Cloudflare Pages project `si-newapi`, serving `www.newapi.si`. Every `newapi.si` request receives a permanent 308 redirect to `https://www.newapi.si`, preserving its path and query before assets or API requests are served. Pages routes must include `/*` so login pages cannot bypass this redirect.
- API DNS: `api.newapi.si` is a proxied CNAME to the dedicated Cloudflare Tunnel. It no longer points at the old `api.kuaxixing.com` server.
- Backend: `/data/docker/newapi-si`, container `newapi-si`, loopback port `3010`, isolated SQLite database in `data/new-api.db`.
- Ingress: `newapi-si-tunnel` connects outbound to Cloudflare and verifies the certificate of `https://127.0.0.1:8444` with origin server name `api.newapi.si`. The separate `newapi-si-nginx` container listens only on that loopback address. The server's existing Xray listener on public port 443 is unchanged.
- The upstream frontend makes same-origin requests. The Pages worker forwards backend paths to `https://api.newapi.si`, preserving cookies, authorization, Origin, and streaming responses.

## Build and release

`.github/workflows/production-docker.yml` builds the upstream Dockerfile on a GitHub-hosted runner, validates fresh startup and unauthenticated API rejection, then pushes `ghcr.io/btcfoxman/newapi-si:<full-commit-sha>`. It also exports an image archive, checksum, source commit, and Pages artifact. All application builds and full application validation run in GitHub Actions. Never build or install application dependencies on the production server.

Only `ci.yml` (pull-request checks) and `production-docker.yml` (this site's release) are retained. The five unrelated upstream Docker, branch-image, Electron, release and GitCode synchronization workflows have been removed. Set `BACKEND_DEPLOY_ENABLED=true` and `PAGES_DEPLOY_ENABLED=true` after initial setup. Full releases require backend activation before the matching Pages artifact is published. The workflow checks API health, website health and canonical redirects afterward.

The upstream `.github/dependabot.yml` has been removed to disable scheduled dependency-update pull requests and their automatic CI runs. Keep it excluded when synchronizing upstream changes.

For frontend-only changes, run `gh workflow run production-docker.yml --repo btcfoxman/newapi-si -f deploy_scope=pages`. The GitHub runner validates and builds the frontend, publishes Pages, and checks the public endpoints without rebuilding or restarting the backend.

The canonical redirect uses a fixed HTTPS destination and never issues an apex session cookie. Its focused regression checks cover paths, query strings, POST redirects, frontend routing, and the existing authenticated streaming proxy. Session handling follows the applicable HTTPS and restricted cookie-scope guidance in the [OWASP Authentication Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html) and [Session Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html); this deployment change does not constitute a full ASVS audit.

With `REGISTRY_TARGET=tcr`, the runner additionally publishes the validated image to `ccr.ccs.tencentyun.com/btcfoxman/newapi-si`. Only small release metadata and deployment scripts travel over SSH. The server pulls the exact registry digest with a three-minute timeout and checks its image content ID. Configure repository secrets `TCR_REGISTRY`, `TCR_NAMESPACE`, `TCR_REPOSITORY`, `TCR_USERNAME`, and `TCR_PASSWORD`; the server uses its existing Docker registry login.

The CI archive remains available as an alternate transfer path, with SHA-256, source commit, Docker tag and image content ID validation. `activate.sh` accepts the verified config digest returned by classic Docker or the verified manifest digest returned by Docker's containerd image store. It contains no build or dependency installation commands. It stops only `newapi-si`, saves a consistent database/configuration snapshot, and automatically restores that snapshot and the previous image if startup fails. `.current-release`, `.current-registry`, and `.current-image-id` record the active version outside application `.env`.

Required Pages settings: repository secrets `CF_API_TOKEN`, `CF_ACCOUNT_ID`; repository variable `CF_PAGES_PROJECT=si-newapi`. The token needs Cloudflare Pages Edit in the target account. DNS changes separately require Zone Read and DNS Edit for `newapi.si`.

SSH deployment uses `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`, `DEPLOY_PORT`, `DEPLOY_PATH`, and `DEPLOY_SERVICE`. `DEPLOY_KNOWN_HOSTS` pins the server's verified SSH host keys. Bootstrap the dedicated key account with `bootstrap-account.sh`. This account has administrative sudo privileges for Docker, Nginx and certificate management.

## Initial deployment order

1. Confirm SSH access and free loopback ports 3010, 8444 and 20241. Keep existing application/proxy listeners unchanged.
2. Create a private `.env` containing a newly generated `SESSION_SECRET`; never commit it. Copy `docker-compose.yml` to the deployment directory. Do not reuse another instance's database or session secret.
3. Pull the validated CI image by its immutable Tencent registry digest, or transfer the verified archive over SSH. Measure direct and the server's configured 10809 proxy route when available, use the faster available route, and bound retries. Never assume the workstation's proxy address is usable from the server. The new server had no 10809 listener; its direct Tencent registry image pull completed in under ten seconds.
4. Run with an explicit immutable image tag: `IMAGE_TAG=<full-commit-sha> docker compose up -d --no-build`. Initialize the administrator over loopback before exposing setup to the internet; store the generated credentials outside Git.
5. Provision the isolated ingress described below, verify its origin certificate and four tunnel connections, then switch the API CNAME to the tunnel. Issue/renew the origin certificate through its public ACME webroot and enable the renewal timer.
6. Verify API HTTPS, publish the exact CI Pages artifact, and check both frontend domains, login, and API authentication.

This is an empty independent station. No users, balances, tokens, or provider channels are imported. Real model generation requires configuring a provider channel afterward.

Public NewAPIs branding, content and configuration are documented under `site-settings/`. They are persisted in the application's independent database, not overwritten by normal releases. Private mail credentials and configuration backups are excluded from Git.

## Isolated ingress

`ingress-compose.yml` uses pinned upstream Nginx and cloudflared image digests. Copy it to the deployment directory and `nginx-tunnel.conf` to `nginx/nginx.conf`. Persist the origin certificate under `ssl/` and ACME challenges under `acme/`. The original `nginx-api.conf` is a direct-origin template and is not active on this server.

Store the connector token in `.secrets/tunnel-token`, mode `0400`, owned by UID/GID `65532`. The parent directory is root-only. The token is mounted as a file, not placed in command arguments, application `.env`, CI logs, or Git. The connector's readiness endpoint is bound to `127.0.0.1:20241`.

The remotely managed tunnel has one ingress rule: hostname `api.newapi.si`, service `https://127.0.0.1:8444`, `originServerName=api.newapi.si`, `httpHostHeader=api.newapi.si`, and `noTLSVerify=false`. Its catch-all returns 404. Creating/configuring it requires Cloudflare Tunnel Write; running it needs only its dedicated connector token. The API DNS record points to `<tunnel-id>.cfargotunnel.com` with proxying enabled.

Start ingress with `docker compose -f ingress-compose.yml up -d --no-build --pull never` after pulling the pinned images. Application releases do not restart the ingress containers. For later Nginx configuration changes, validate and reload with `docker exec newapi-si-nginx nginx -c /etc/nginx/newapi-si/nginx.conf -t` and the corresponding `-s reload` command.

## TLS renewal

The origin uses a Let's Encrypt ECC certificate. The pinned upstream ACME client image in `renew-cert.sh` stores its account/domain state under `acme-state/`, validates through the public `/.well-known/acme-challenge/` path, and installs the key and chain to `/ssl/privkey.pem` and `/ssl/fullchain.pem` inside its bind mount. Preserve the corresponding Nginx challenge location and the `acme/` directory.

Install `renew-cert.sh` at the deployment root and the supplied service/timer under `/etc/systemd/system/`. Enable `newapi-si-cert-renew.timer` for daily checks. The script reloads only the new Nginx container when the installed certificate changes. Both the public Cloudflare connection and the connector-to-Nginx connection use verified TLS. Certificate renewal on the former server is removed only after the new server's renewal configuration is verified.

## Rollback

Retain the previous image and commit, Compose configuration, Nginx configuration, certificate files and private environment. Stop the isolated service before taking a consistent SQLite data-directory backup for upgrades; keep the backup before running a version with database migrations. Restore the corresponding database snapshot together with the prior image if a migration prevents image-only rollback. Cloudflare Pages retains deployment history for frontend rollback.
