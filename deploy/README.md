# iapi.si deployment

This repository mirrors QuantumNous/new-api main, including upstream history and attribution. Only the main branch is published. Site deployment files are maintained separately under `deploy/`.

- Cloudflare Pages serves `https://iapi.si` from `si-iapi`. The same worker runs on `si-newapi`. The worker redirects `www.iapi.si`, `newapi.si` and `www.newapi.si` to the HTTPS canonical origin with 308, keeping the original path and query. Keep Pages routes on `/*` so assets, login and API paths all pass through the worker.
- Each zone has a Cloudflare Single Redirect to send HTTP and HTTPS visitors directly to the canonical site. Use the dynamic target `concat("https://iapi.si", http.request.uri.path)`, status 308 and query preservation. Match only `http.host in {"newapi.si" "www.newapi.si"}`, `http.host in {"www.iapi.si"}` or `http.host in {"overseasapi.com" "www.overseasapi.com"}` in the respective zone. Keep the existing proxied DNS records for the two overseasapi.com hosts.
- API DNS uses a proxied CNAME for `api.iapi.si` pointing to the dedicated `iapi-si` Cloudflare Tunnel.
- The old API hostname `api.newapi.si` is a proxied CNAME to `si-newapi.pages.dev` and a custom domain on `si-newapi`. The Pages worker forwards supported API paths to the new API without redirecting clients across origins. Keep the old API host out of the website redirect rules.
- Backend: `/data/docker/newapi-si`, container `newapi-si`, loopback port `3010`, PostgreSQL 17 in the independent `newapi-si-postgres` container. Database `newapi` uses role `newapi` over the internal `newapi-si-database` network. No database port is published. Main data and logs share PostgreSQL.
- Ingress: `newapi-si-tunnel` connects outbound to Cloudflare and verifies the certificate of `https://127.0.0.1:8444` with origin server name `api.iapi.si`. The separate `newapi-si-nginx` container listens only on that loopback address.
- The upstream frontend makes same-origin requests. The Pages worker forwards backend paths to `https://api.iapi.si`, preserving cookies, authorization, Origin, and streaming responses.

## Build and release

`.github/workflows/production-docker.yml` builds the upstream Dockerfile on a GitHub-hosted runner, validates fresh startup and unauthenticated API rejection, then pushes `ghcr.io/btcfoxman/newapi-si:<full-commit-sha>`. It also exports an image archive, checksum, source commit, and Pages artifact. All application builds and full application validation run in GitHub Actions. Never build or install application dependencies on the production server.

Only `ci.yml` (pull-request checks) and `production-docker.yml` (this site's release) are retained. The five unrelated upstream Docker, branch-image, Electron, release and GitCode synchronization workflows have been removed. Set `BACKEND_DEPLOY_ENABLED=true` and `PAGES_DEPLOY_ENABLED=true` after initial setup. Full releases require backend activation before the matching Pages artifact is published. The workflow checks API health, website health and canonical redirects afterward.

The upstream `.github/dependabot.yml` has been removed to disable scheduled dependency-update pull requests and their automatic CI runs. Keep it excluded when synchronizing upstream changes.

For frontend-only changes, run `gh workflow run production-docker.yml --repo btcfoxman/newapi-si -f deploy_scope=pages`. The GitHub runner validates and builds the frontend, publishes Pages, and checks the public endpoints without rebuilding or restarting the backend.

The canonical redirect uses a fixed HTTPS destination and never issues a session cookie on an alias. Its focused regression checks cover paths, query strings, POST redirects, frontend routing, and the existing authenticated streaming proxy. Session handling follows the applicable HTTPS and restricted cookie-scope guidance in the [OWASP Authentication Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html) and [Session Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html); this deployment change does not constitute a full ASVS audit.

With `REGISTRY_TARGET=tcr`, the runner additionally publishes the validated image to `ccr.ccs.tencentyun.com/btcfoxman/newapi-si`. Only small release metadata and deployment scripts travel over SSH. The server pulls the exact registry digest with a three-minute timeout and checks its image content ID. Configure repository secrets `TCR_REGISTRY`, `TCR_NAMESPACE`, `TCR_REPOSITORY`, `TCR_USERNAME`, and `TCR_PASSWORD`; the server uses its existing Docker registry login.

The CI archive remains available as an alternate transfer path, with SHA-256, source commit, Docker tag and image content ID validation. `activate.sh` accepts the verified config digest returned by classic Docker or the verified manifest digest returned by Docker's containerd image store. It contains no build or dependency installation commands. It stops only `newapi-si`, saves a consistent database/configuration snapshot, and automatically restores that snapshot and the previous image if startup fails. `.current-release`, `.current-registry`, and `.current-image-id` record the active version outside application `.env`.

Set the repository secrets `CF_API_TOKEN` and `CF_ACCOUNT_ID` with Pages Edit access to both projects. Use `CF_PAGES_PROJECT=si-iapi` and `CF_REDIRECT_PAGES_PROJECT=si-newapi`. The canonical site must pass its status check before the original project is published. DNS, tunnel and redirect rules are managed separately in Cloudflare.

SSH deployment uses `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`, `DEPLOY_PORT`, `DEPLOY_PATH`, and `DEPLOY_SERVICE`. `DEPLOY_KNOWN_HOSTS` pins the server's verified SSH host keys. Bootstrap the dedicated key account with `bootstrap-account.sh`. This account has administrative sudo privileges for Docker, Nginx and certificate management.

## USDT checkout

BEpusdt runs separately on `127.0.0.1:3088`. Only the signed Epay form, checkout page, order status and checkout assets pass through `nginx-tunnel.conf`. Keep setup, management and wallet routes private. Keep the gateway administrative credentials, secure path and signing token out of Git and logs.

1. Dispatch `production-docker.yml` with `deploy_scope=bepusdt`. The runner applies the IAPI patch to the pinned upstream revision, validates orders on temporary PostgreSQL and publishes the image. Dispatch `deploy_scope=transfer_gateway` with the successful run ID as `gateway_run` to stage the checked archive. This step does not activate it.
2. For first installation only, run `deploy/bepusdt/init-postgres.sh` as root after PostgreSQL is ready. It creates the separate database and login named `bepusdt` and writes a private connection string to `/data/docker/newapi-si/bepusdt/.env`. For upgrades, back up this database separately with `pg_dump -Fc`, save the private configuration and retain the previous image. The main application backup covers only `newapi`.
3. Validate the archive against the runner checksum, load it with `docker load` and compare the immutable image identifiers with the release. Place the matching `deploy/bepusdt/compose.yml` in the gateway directory and run `GATEWAY_IMAGE=<verified-image> docker compose up -d --no-build --pull never --wait` there. Complete the private setup before publishing checkout routes and set the gateway public URL to `https://api.iapi.si`. Check Nginx before reloading. For rollback, stop accepting orders, reconcile existing orders and restore the previous compatible image and configuration.
4. For browser administration use an authorized operator SSH account that permits local forwarding. The CI key created by `bootstrap-account.sh` disallows forwarding. Run `ssh -N -o ExitOnForwardFailure=yes -o StrictHostKeyChecking=yes -L 127.0.0.1:13088:127.0.0.1:3088 operator@host` with the verified host and operator identity. Append the private setup path to `http://127.0.0.1:13088` and close the tunnel when finished.
5. In IAPI use USD display, price 1, group factors 1 and no discounts. Set the Epay base and callback origin to `https://api.iapi.si`, merchant ID to `1000`, signature type to MD5 and the private key to the gateway API token. Keep `PayMethods` at `[]` until approved receiving addresses are configured. Never import wallet private keys or seed phrases.
6. Register each public address on its exact network and verify the chain monitor. Enable only the matching entries from [networks.json](bepusdt/networks.json) after the site owner has confirmed payment compliance. Check a controlled payment, the signed notification and a single balance credit before opening a network to users. One USD of credit costs exactly one USDT. If another pending order occupies that amount on every available address, the gateway rejects the new order without adjusting the amount.

## Server migration

The origin change follows [OWASP ASVS 5.0.0 V3.5.1](https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x12-V3-Web-Frontend-Security.md) and the [CSRF prevention guidance](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html). The runner verifies that a refresh without credentials returns 401 for both trusted HTTPS origins and 403 for all five aliases and insecure HTTP. The worker tests verify that redirects set no cookies. After cutover, verify login, refresh and logout through the public site and check that no alias issues a session.

Use `deploy_scope=prepare` on the release branch to build and validate both artifacts without deploying them. Check the new host key and ports before changing the SSH secrets. Keep the existing deployment and its release metadata available for rollback. Stop writes on the previous server before transferring the final PostgreSQL custom-format dump and private environment over SSH. Verify the archive checksum and database integrity before starting the new instance. Never run two writable copies.

Read back live options through the authenticated admin API and change only the website and API addresses. Preview the Passkey RP change before applying it. Keep the documentation and SMTP domains unchanged. Verify setup, certificate validation and API health before publishing the canonical frontend and enabling the redirects. If returning to the previous server after writes have resumed, reconcile those writes first.

## Initial deployment order for a fresh instance

1. Confirm SSH access and free loopback ports 3010, 8444 and 20241. Keep existing application/proxy listeners unchanged.
2. Create a private `.env` containing a newly generated `SESSION_SECRET`; never commit it. Copy `docker-compose.yml`, `postgres-compose.yml` and `init-postgres.sh` to the deployment directory. Pull the pinned PostgreSQL image using `docker compose -f postgres-compose.yml pull postgres`. Run `bash init-postgres.sh` once as root, then append `.secrets/postgres.env` to the private `.env`. Keep both files and `.secrets/postgres-admin` private. The database persists in `postgres-data/`. Do not reuse another instance's database or session secret.
3. Pull the validated CI image by its immutable Tencent registry digest, or transfer the verified archive over SSH. Measure direct and the server's configured 10809 proxy route when available, use the faster available route, and bound retries. Never assume the workstation's proxy address is usable from the server.
4. Run with an explicit immutable image tag: `IMAGE_TAG=<full-commit-sha> docker compose up -d --no-build`. Initialize the administrator over loopback before exposing setup to the internet; store the generated credentials outside Git.
5. Provision the isolated ingress described below, verify its origin certificate and four tunnel connections, then switch the API CNAME to the tunnel. Issue/renew the origin certificate through its public ACME webroot and enable the renewal timer.
6. Verify API HTTPS, publish the exact CI Pages artifact, and check all website aliases, login, and API authentication.

Public IAPI branding, content and configuration are documented under `site-settings/`. They are persisted in the application's independent database, not overwritten by normal releases. Private mail credentials and configuration backups are excluded from Git.

## Isolated ingress

`ingress-compose.yml` uses pinned upstream Nginx and cloudflared image digests. Copy it to the deployment directory and `nginx-tunnel.conf` to `nginx/nginx.conf`. Persist the origin certificate under `ssl/` and ACME challenges under `acme/`. The original `nginx-api.conf` is a direct-origin template and is not active on this server.

Store the connector token in `.secrets/tunnel-token`, mode `0400`, owned by UID/GID `65532`. The parent directory is root-only. The token is mounted as a file, not placed in command arguments, application `.env`, CI logs, or Git. The connector's readiness endpoint is bound to `127.0.0.1:20241`.

The remotely managed tunnel has one ingress rule: hostname `api.iapi.si`, service `https://127.0.0.1:8444`, `originServerName=api.iapi.si`, `httpHostHeader=api.iapi.si`, and `noTLSVerify=false`. Its catch-all returns 404. Creating/configuring it requires Cloudflare Tunnel Write; running it needs only its dedicated connector token. The API DNS record points to `<tunnel-id>.cfargotunnel.com` with proxying enabled.

Start ingress with `docker compose -f ingress-compose.yml up -d --no-build --pull never` after pulling the pinned images. Application releases do not restart the ingress containers. For later Nginx configuration changes, validate and reload with `docker exec newapi-si-nginx nginx -c /etc/nginx/newapi-si/nginx.conf -t` and the corresponding `-s reload` command.

## TLS renewal

The origin uses a Let's Encrypt ECC certificate. The pinned upstream ACME client image in `renew-cert.sh` stores its account/domain state under `acme-state/`, validates through the public `/.well-known/acme-challenge/` path, and installs the key and chain to `/ssl/privkey.pem` and `/ssl/fullchain.pem` inside its bind mount. Preserve the corresponding Nginx challenge location and the `acme/` directory.

Install `renew-cert.sh` at the deployment root and the supplied service/timer under `/etc/systemd/system/`. Enable `newapi-si-cert-renew.timer` for daily checks. The script reloads only the new Nginx container when the installed certificate changes. Both the public Cloudflare connection and the connector-to-Nginx connection use verified TLS. Certificate renewal on the former server is removed only after the new server's renewal configuration is verified.

## Database migration and rollback

The runner exercises actual SQLite, MySQL and PostgreSQL instances and publishes a schema-only PostgreSQL dump for the tested image. Keep production data on the target server. For a one-time SQLite conversion, restore the matching schema into an empty database, stop application writes, save the original data and environment, and run `python3 import-sqlite.py /path/to/offline.db newapi`. The importer checks schema parity, preserves sequence high-water marks and compares all rows after import. Do not start serving traffic if validation fails.

Every application activation saves `newapi.dump` alongside `state.tar.gz` in a private timestamped backup directory. To roll back, stop application writes, run `bash restore-postgres.sh newapi /path/to/newapi.dump` from the corresponding release, and restore the matching configuration, application data and image. The restore script switches database names in a transaction and retains the displaced database. Protect the PostgreSQL credentials separately from the application backup.

Retain the previous image and commit, Compose configuration, Nginx configuration, certificate files and private environment. Cloudflare Pages retains deployment history for frontend rollback.
