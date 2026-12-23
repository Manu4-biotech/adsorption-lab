#!/usr/bin/env bash
# Installs or updates Adsorption Lab on a fresh Ubuntu server. Safe to run again: it keeps .env and your data.
#   sudo bash deploy/install.sh [your-domain.org]
set -euo pipefail
cd "$(dirname "$0")/.."
say() { printf '\n== %s\n' "$*"; }
[ "$(id -u)" = 0 ] || { echo "Run this as root: sudo bash deploy/install.sh"; exit 1; }

if ! docker compose version >/dev/null 2>&1; then
  say "Installing Docker"
  curl -fsSL https://get.docker.com -o /tmp/get-docker.sh
  sh /tmp/get-docker.sh
fi

if [ "$(awk '/MemTotal/{print int($2/1024)}' /proc/meminfo)" -lt 7000 ] && [ -z "$(swapon --show)" ]; then
  say "Adding 4 GB of swap for the build"
  fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

secret() { openssl rand -hex "$1"; }
if [ ! -f .env ]; then
  say "Creating settings"
  host="${1:-}"
  if [ -z "$host" ]; then
    ip="$(curl -4fsS https://api.ipify.org)"
    [[ "$ip" =~ ^[0-9.]+$ ]] || { echo "Could not find this server's public address. Run again with your domain name."; exit 1; }
    host="${ip//./-}.sslip.io"
  fi
  umask 077
  cat > .env <<EOF
COMPOSE_FILE=docker-compose.yml:docker-compose.prod.yml
SITE_HOST=$host
ENVIRONMENT=production
SECRET_KEY=$(secret 32)
POSTGRES_PASSWORD=$(secret 24)
SIGNUP_CODE=$(secret 5)
MAX_UPLOAD_MB=25
ANTHROPIC_API_KEY=
ANTHROPIC_MODEL=claude-sonnet-5-6
EOF
elif [ -n "${1:-}" ]; then
  sed -i "s/^SITE_HOST=.*/SITE_HOST=$1/" .env
fi
get() { grep "^$1=" .env | cut -d= -f2-; }

say "Building and starting. The first time takes several minutes"
docker compose up --build -d

say "Setting up a daily backup in /var/backups/adsorption-lab"
printf '#!/bin/sh\nexec bash "%s/deploy/backup.sh"\n' "$PWD" > /etc/cron.daily/adsorption-lab
chmod 755 /etc/cron.daily/adsorption-lab

say "Waiting for the site"
for _ in $(seq 60); do
  if curl -fsS "https://$(get SITE_HOST)/api/health" >/dev/null 2>&1; then
    printf '\nReady.\n  Address:      https://%s\n  Sign-up code: %s\n\nCreate your account now: the first one becomes the administrator.\n' "$(get SITE_HOST)" "$(get SIGNUP_CODE)"
    exit 0
  fi
  sleep 5
done
echo "The site did not answer within five minutes. Current state:"
docker compose ps
docker compose logs --tail 15
exit 1
