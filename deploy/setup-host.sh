#!/usr/bin/env bash
# One-shot host setup for a Raspberry Pi (64-bit Raspberry Pi OS Lite) or a Debian/Ubuntu VPS.
# Run as a normal user with sudo:  bash deploy/setup-host.sh
set -euo pipefail

echo "==> Time sync (Binance rejects signed requests if the clock drifts > 1s)"
sudo timedatectl set-ntp true
sudo apt-get update -y
sudo apt-get install -y chrony curl git ufw
sudo systemctl enable --now chrony

echo "==> Docker"
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sudo sh
  sudo usermod -aG docker "$USER"
  echo "Log out and back in so the docker group applies, then re-run this script."
  exit 0
fi

echo "==> Firewall: SSH only. FreqUI stays bound to 127.0.0.1 (see docker-compose.yml)."
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow OpenSSH
sudo ufw --force enable

echo "==> Tailscale (private access to FreqUI without opening any port)"
if ! command -v tailscale >/dev/null; then
  curl -fsSL https://tailscale.com/install.sh | sh
fi
echo "Run:  sudo tailscale up"
echo "Then expose FreqUI on the tailnet only:  sudo tailscale serve --bg 8080"

echo "==> Docker log rotation (protect the SSD/SD card)"
sudo mkdir -p /etc/docker
if [ ! -f /etc/docker/daemon.json ]; then
  echo '{"log-driver":"json-file","log-opts":{"max-size":"10m","max-file":"3"}}' | sudo tee /etc/docker/daemon.json >/dev/null
  sudo systemctl restart docker
fi

echo "==> Daily sqlite backup (03:15)"
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
CRON_LINE="15 3 * * * $REPO_DIR/deploy/backup.sh >> $REPO_DIR/user_data/logs/backup.log 2>&1"
( crontab -l 2>/dev/null | grep -v 'deploy/backup.sh' ; echo "$CRON_LINE" ) | crontab -

echo "==> Done. Next:"
echo "  cp .env.example .env && nano .env"
echo "  docker compose up -d"
