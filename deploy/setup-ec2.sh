#!/usr/bin/env bash
# Bootstrap a fresh EC2 instance running Amazon Linux 2023 (t3.micro / t4g.micro, 1 GB RAM).
# Run once as ec2-user:  bash setup-ec2.sh <git-repo-url>
# Example: bash setup-ec2.sh git@github.com:kevinduplant/cryptobot.git
# Firewall: rely on the EC2 security group (allow only TCP 22). No local firewall needed.
set -euo pipefail

REPO_URL="${1:?usage: setup-ec2.sh <git-repo-url>}"
APP_DIR="$HOME/cryptobot"

echo "==> Swap 2 GB (1 GB RAM is tight for Docker + freqtrade)"
if [ ! -f /swapfile ]; then
  sudo fallocate -l 2G /swapfile
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile
  sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi
echo 'vm.swappiness=10' | sudo tee /etc/sysctl.d/99-swappiness.conf >/dev/null
sudo sysctl -p /etc/sysctl.d/99-swappiness.conf >/dev/null

echo "==> Packages (chrony is preinstalled on AL2023 and keeps the clock in sync for Binance)"
sudo dnf install -y git docker
sudo systemctl enable --now chronyd
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER"

echo "==> Docker Compose v2 plugin (not in AL2023 repos, installed from GitHub)"
ARCH="$(uname -m)"   # x86_64 or aarch64
sudo mkdir -p /usr/local/lib/docker/cli-plugins
sudo curl -fsSL "https://github.com/docker/compose/releases/latest/download/docker-compose-linux-${ARCH}" \
  -o /usr/local/lib/docker/cli-plugins/docker-compose
sudo chmod +x /usr/local/lib/docker/cli-plugins/docker-compose

echo "==> Docker log rotation"
if [ ! -f /etc/docker/daemon.json ]; then
  echo '{"log-driver":"json-file","log-opts":{"max-size":"10m","max-file":"3"}}' | sudo tee /etc/docker/daemon.json >/dev/null
  sudo systemctl restart docker
fi

echo "==> Clone repo"
if [ ! -d "$APP_DIR/.git" ]; then
  git clone "$REPO_URL" "$APP_DIR"
fi

echo "==> Done. Next:"
echo "  cd $APP_DIR && cp .env.example .env && nano .env"
echo "  log out/in once so the docker group applies"
echo "  bash deploy/deploy.sh"
