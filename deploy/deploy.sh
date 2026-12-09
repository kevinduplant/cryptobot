#!/usr/bin/env bash
# Deploy the latest master branch on the EC2 host (Amazon Linux 2023). Called by GitHub Actions
# on each push, or manually:  bash deploy/deploy.sh
set -euo pipefail

cd "$(dirname "$0")/.."
BRANCH="${DEPLOY_BRANCH:-master}"

echo "==> Fetch $BRANCH"
git fetch --prune origin "$BRANCH"
git checkout -q "$BRANCH"
git reset --hard "origin/$BRANCH"

if [ ! -f .env ]; then
  echo "WARNING: no .env on host, freqtrade will use defaults" >&2
fi

echo "==> Pull image and restart"
docker compose pull freqtrade
docker compose up -d --remove-orphans

echo "==> Prune old images (protect the disk)"
docker image prune -f >/dev/null

echo "==> Status"
docker compose ps
