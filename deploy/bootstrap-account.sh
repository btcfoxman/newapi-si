#!/usr/bin/env bash
# Run as root with the deployment public key as the only argument.
# No images, packages, source code or application dependencies are built here.
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo 'Run with sudo bash.' >&2; exit 1; }
[[ $# -eq 1 && $1 == ssh-ed25519\ * && $1 != *$'\n'* ]] || { echo 'Supply one Ed25519 public key.' >&2; exit 1; }
command -v visudo >/dev/null
account=newapi-si-deploy
if ! id "$account" >/dev/null 2>&1; then
    useradd --create-home --shell /bin/bash "$account"
fi
account_home=$(getent passwd "$account" | cut -d: -f6)
[[ "$account_home" == /home/newapi-si-deploy ]] || { echo 'Unexpected account home; no changes made.' >&2; exit 1; }
install -d -m 700 -o "$account" -g "$account" "$account_home/.ssh"
authorized_keys="$account_home/.ssh/authorized_keys"
touch "$authorized_keys"
if ! grep -qF -- "$1" "$authorized_keys"; then
    printf 'no-agent-forwarding,no-port-forwarding,no-X11-forwarding %s\n' "$1" >> "$authorized_keys"
fi
chown "$account:$account" "$authorized_keys"
chmod 600 "$authorized_keys"
# This dedicated key account needs administrative access for Docker, TLS and
# Nginx configuration. Password login is not enabled.
sudo_file=$(mktemp)
trap 'rm -f "$sudo_file"' EXIT
printf '%s ALL=(ALL) NOPASSWD: ALL\n' "$account" > "$sudo_file"
visudo -cf "$sudo_file"
install -m 440 "$sudo_file" /etc/sudoers.d/newapi-si-deploy
if [[ ! -e /data/docker/newapi-si ]]; then
    install -d -m 750 -o "$account" -g "$account" /data/docker/newapi-si
fi
echo 'READY: newapi-si-deploy; existing applications and Nginx configuration were not changed.'
