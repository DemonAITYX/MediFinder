#!/usr/bin/env bash
set -euo pipefail

# Provisioning awal Azure VPS Ubuntu 24.04 LTS untuk MediFinder (+ slot SIAKAD Bintar sandbox).
# Jalankan sebagai user dengan akses sudo: sudo bash deploy/vps-bootstrap.sh

echo "=== [1/6] Update paket dasar & pasang dependensi OS ==="
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y --no-install-recommends \
  ca-certificates curl gnupg lsb-release git ufw fail2ban python3 python3-venv jq

echo "=== [2/6] Buat Swapfile 4 GiB (swappiness=10) ==="
if [ ! -f /swapfile ]; then
  fallocate -l 4G /swapfile || dd if=/dev/zero of=/swapfile bs=1M count=4096 status=progress
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  if ! grep -q '^/swapfile ' /etc/fstab; then
    echo '/swapfile none swap sw 0 0' >> /etc/fstab
  fi
fi
sysctl -w vm.swappiness=10 >/dev/null
if ! grep -q '^vm.swappiness=' /etc/sysctl.conf; then
  echo 'vm.swappiness=10' >> /etc/sysctl.conf
fi

echo "=== [3/6] Pasang Docker Engine & Docker Compose Plugin ==="
if ! command -v docker >/dev/null 2>&1; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  ARCH="$(dpkg --print-architecture)"
  CODENAME="$(. /etc/os-release && echo "$VERSION_CODENAME")"
  echo "deb [arch=${ARCH} signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${CODENAME} stable" > /etc/apt/sources.list.d/docker.list
  apt-get update -y
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
systemctl enable --now docker

if [ -n "${SUDO_USER:-}" ] && ! id -nG "$SUDO_USER" | grep -qw docker; then
  usermod -aG docker "$SUDO_USER"
fi

echo "=== [4/6] Konfigurasi Firewall UFW (SSH 22, HTTP 80, HTTPS 443) & Fail2ban ==="
ufw allow 22/tcp
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable
systemctl enable --now fail2ban

echo "=== [5/6] Buat Docker External Network vps-edge-net & Folder Runtime ==="
docker network inspect vps-edge-net >/dev/null 2>&1 || docker network create vps-edge-net

APP_DIR="${VPS_APP_DIR:-/opt/medifinder}"
mkdir -p "${APP_DIR}/runtime/contributions" "${APP_DIR}/runtime/uploads" "${APP_DIR}/runtime/cache" "${APP_DIR}/runtime/logs" "${APP_DIR}/deploy/caddy-sites"
if [ -n "${SUDO_USER:-}" ]; then
  chown -R "${SUDO_USER}:${SUDO_USER}" "${APP_DIR}"
fi

echo "=== [6/6] Informasi Kapasitas Server ==="
free -h
df -h /
echo "BOOTSTRAP AZURE VPS SELESAI! Langkah selanjutnya: isi ${APP_DIR}/.env dan jalankan docker compose up -d --build"
