#!/usr/bin/env bash
# Installs or updates Wardrowbe on an Ubuntu 24.04 server. Safe to run again.
#   sudo deploy/oracle/setup.sh
# APP_URL=http://localhost:8080 skips Tailscale, for testing only.
set -euo pipefail

[ "$(id -u)" = 0 ] || { echo "Run with sudo." >&2; exit 1; }
cd "$(dirname "$0")/../.."
root="$PWD"
say() { printf '\n== %s\n' "$*"; }

if ! docker compose version >/dev/null 2>&1; then
    say "Installing Docker"
    apt-get update -q
    DEBIAN_FRONTEND=noninteractive apt-get install -yq docker.io docker-buildx docker-compose-v2
fi

# Building the web app needs more memory than running it.
if [ -z "$(swapon --noheadings --show)" ]; then
    say "Adding 4 GB of swap"
    [ -f /swapfile ] || { fallocate -l 4G /swapfile; chmod 600 /swapfile; mkswap /swapfile >/dev/null; }
    swapon /swapfile
    grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

use_tailscale=
if [ -z "${APP_URL:-}" ]; then
    use_tailscale=1
    if ! command -v tailscale >/dev/null; then
        say "Installing Tailscale"
        # shellcheck source=/dev/null
        . /etc/os-release
        base="https://pkgs.tailscale.com/stable/ubuntu/$VERSION_CODENAME"
        curl -fsSL "$base.noarmor.gpg" -o /usr/share/keyrings/tailscale-archive-keyring.gpg
        curl -fsSL "$base.tailscale-keyring.list" -o /etc/apt/sources.list.d/tailscale.list
        apt-get update -q
        DEBIAN_FRONTEND=noninteractive apt-get install -yq tailscale
    fi
    if ! tailscale status >/dev/null 2>&1; then
        say "Open the link below to add this server to your Tailscale network"
        tailscale up --hostname=wardrowbe
    fi
    name="$(tailscale status --json | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))')"
    [ -n "$name" ] || { echo "Turn on MagicDNS in the Tailscale admin console, then run this again." >&2; exit 1; }
    APP_URL="https://$name"
fi

if [ ! -f .env ]; then
    say "Creating .env with new secrets"
    (
        umask 077
        cat > .env <<ENV
COMPOSE_PROJECT_NAME=wardrowbe
COMPOSE_FILE=docker-compose.prod.yml:deploy/oracle/compose.yml
APP_URL=$APP_URL
NEXTAUTH_URL=$APP_URL
POSTGRES_PASSWORD=$(openssl rand -hex 32)
SECRET_KEY=$(openssl rand -hex 32)
NEXTAUTH_SECRET=$(openssl rand -hex 32)
FORWARD_AUTH_SECRET=$(openssl rand -hex 32)
# tailscale serve and nginx
TRUSTED_PROXY_COUNT=2

# AI is off until you fill these in, set AI_INTERNAL_ENABLED=true and run setup.sh again.
# Any OpenAI-compatible service works.
AI_INTERNAL_ENABLED=false
AI_BASE_URL=
AI_API_KEY=
AI_VISION_MODEL=
AI_TEXT_MODEL=

# Online item lookup: searxng (needs ITEM_LOOKUP_URL) or brave (needs ITEM_LOOKUP_API_KEY)
ITEM_LOOKUP_PROVIDER=
ITEM_LOOKUP_URL=
ITEM_LOOKUP_API_KEY=
ENV
    )
fi

if docker compose ps --status running --services 2>/dev/null | grep -qx postgres; then
    say "Backing up before the update"
    deploy/oracle/backup.sh
fi

say "Building (the first time takes a while)"
docker compose build

say "Starting"
docker compose up -d --remove-orphans
for _ in $(seq 60); do
    docker compose exec -T backend curl -fsS http://localhost:8000/api/v1/health >/dev/null 2>&1 && break
    sleep 5
done
docker compose exec -T backend alembic upgrade head
docker image prune -f >/dev/null

say "Scheduling a nightly backup"
cat > /etc/cron.d/wardrowbe-backup <<CRON
SHELL=/bin/bash
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
30 3 * * * root "$root/deploy/oracle/backup.sh" >/var/log/wardrowbe-backup.log 2>&1
CRON

if [ -n "$use_tailscale" ]; then
    say "Publishing to your Tailscale network"
    tailscale serve --bg 8080
fi
say "Ready: $APP_URL"
