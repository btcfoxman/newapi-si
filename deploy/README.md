# newapi.si deployment

This repository mirrors QuantumNous/new-api main, including upstream history and attribution. Only the main branch is published. Site deployment files are maintained separately under `deploy/`.

- Frontend: the existing Cloudflare Pages project `si-newapi`, serving `newapi.si` and `www.newapi.si`.
- API DNS: `api.newapi.si` is a DNS-only CNAME to `api.kuaxixing.com`. Nginx must match the original `api.newapi.si` host and use its own valid public TLS certificate.
- Backend: `/data/docker/newapi-si`, container `newapi-si`, loopback port `3010`, isolated SQLite database in `data/new-api.db`.
- The upstream frontend makes same-origin requests. The Pages worker forwards backend paths to `https://api.newapi.si`, preserving cookies, authorization, Origin, and streaming responses.

## Build and release

`.github/workflows/production-docker.yml` builds the upstream Dockerfile on a GitHub-hosted runner, validates fresh startup and unauthenticated API rejection, then pushes `ghcr.io/btcfoxman/newapi-si:<full-commit-sha>`. It also exports an image archive, checksum, source commit, and Pages artifact. All application builds and full application validation run in GitHub Actions. Never build or install application dependencies on the production server.

The upstream release workflows are retained in source but disabled in this deployment repository. The deployment workflow is enabled. Pages publication is held until `PAGES_DEPLOY_ENABLED=true` and the initialized backend is healthy.

Required Pages settings: repository secrets `CF_API_TOKEN`, `CF_ACCOUNT_ID`; repository variable `CF_PAGES_PROJECT=si-newapi`. The token needs Cloudflare Pages Edit in the target account. DNS changes separately require Zone Read and DNS Edit for `newapi.si`.

SSH deployment uses `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`, `DEPLOY_PORT`, `DEPLOY_PATH`, and `DEPLOY_SERVICE`. Bootstrap the dedicated key account with `bootstrap-account.sh`. This account has administrative sudo privileges for Docker, Nginx and certificate management.

## Initial deployment order

1. Confirm SSH access, existing Nginx/certificate conventions, free loopback port 3010, and the state of the reference service. Keep the old service's files and data untouched.
2. Create a private `.env` containing a newly generated `SESSION_SECRET`; never commit it. Copy `docker-compose.yml` to the deployment directory. Do not reuse another instance's database or session secret.
3. Pull or transfer the validated CI image, retaining its source commit and checksum/digest. For server downloads, measure both direct and the server's configured 10809 proxy route, use the faster available route, and bound retries. Never assume the workstation's proxy address is usable from the server.
4. Run with an explicit immutable image tag: `IMAGE_TAG=<full-commit-sha> docker compose up -d --no-build`. Initialize the administrator over loopback before exposing setup to the internet; store the generated credentials outside Git.
5. Add the API CNAME, issue a public certificate, configure renewal, validate `nginx -t`, and reload Nginx with only the new virtual host added.
6. Verify API HTTPS, publish the exact CI Pages artifact, and check both frontend domains, login, and API authentication.

This is an empty independent station. No users, balances, tokens, or provider channels are imported. Real model generation requires configuring a provider channel afterward.

## Rollback

Retain the previous image and commit, Compose configuration, Nginx configuration, certificate files and private environment. Stop the isolated service before taking a consistent SQLite data-directory backup for upgrades; keep the backup before running a version with database migrations. Restore the corresponding database snapshot together with the prior image if a migration prevents image-only rollback. Cloudflare Pages retains deployment history for frontend rollback.
