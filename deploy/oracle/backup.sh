#!/usr/bin/env bash
# Writes one dated folder with the database, the photos and .env, and keeps the newest seven.
# These stay on the server: copy them somewhere else too.
set -euo pipefail
umask 077
cd "$(dirname "$0")/../.."
dest="${BACKUP_DIR:-/var/backups/wardrowbe}"
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$dest"
tmp="$(mktemp -d "$dest/.partial.XXXXXX")"
trap 'rm -rf "$tmp"' EXIT

# shellcheck disable=SC2016 # expanded inside the container
docker compose exec -T postgres sh -c 'pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DB"' > "$tmp/database.dump"
docker compose exec -T backend tar -C /data/uploads -czf - . > "$tmp/photos.tar.gz"
cp .env "$tmp/env"
mv "$tmp" "$dest/$stamp"
echo "Saved $dest/$stamp"

find "$dest" -mindepth 1 -maxdepth 1 -type d -name '20*' | sort -r | tail -n +8 | while IFS= read -r old; do
    rm -rf "$old"
done
