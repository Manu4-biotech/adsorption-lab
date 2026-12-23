#!/usr/bin/env bash
# Database and files together, kept for 7 days. Copy them off this server too.
set -euo pipefail
cd "$(dirname "$0")/.."
out=/var/backups/adsorption-lab/$(date +%F)
umask 077
mkdir -p "$out"
docker compose exec -T db pg_dump -U adslab -Fc adslab > "$out/adslab.dump.part"
mv "$out/adslab.dump.part" "$out/adslab.dump"
docker compose exec -T api tar -C /data -cf - . > "$out/files.tar"
find /var/backups/adsorption-lab -mindepth 1 -maxdepth 1 -type d -mtime +7 -exec rm -rf {} +
