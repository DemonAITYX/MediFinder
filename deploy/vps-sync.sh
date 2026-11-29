#!/usr/bin/env bash
set -euo pipefail

# Skrip sinkronisasi & auto-publish MediFinder untuk VPS Ubuntu.
# Dipanggil otomatis oleh .github/workflows/deploy-vps.yml setiap kali PR di-merge ke main,
# atau dapat dijalankan manual di VPS: bash deploy/vps-sync.sh

APP_DIR="${VPS_APP_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
cd "$APP_DIR"

echo "=== [1/6] Pastikan folder runtime & network vps-edge-net tersedia ==="
mkdir -p runtime/contributions runtime/uploads runtime/cache runtime/logs deploy/caddy-sites
docker network inspect vps-edge-net >/dev/null 2>&1 || docker network create vps-edge-net

echo "=== [2/6] Pull perubahan terbaru dari origin/main (tanpa menghapus runtime/) ==="
git fetch origin main
git checkout main
# Pastikan file turunan yang di-generate lokal tidak memblokir pull (runtime/ berada di .gitignore)
git reset --hard origin/main

echo "=== [3/6] Pastikan Docker Compose (Fuseki, Backend, Ingestor, Frontend, Caddy) berjalan ==="
docker compose up -d --build

echo "=== [4/6] Tunggu Fuseki siap ==="
for i in $(seq 1 30); do
  if curl -sf http://127.0.0.1:3030/\$/ping >/dev/null 2>&1; then
    echo "Fuseki siap!"
    break
  fi
  echo "Menunggu Fuseki... ($i/30)"
  sleep 2
done

echo "=== [5/6] Jalankan publish_to_web.py (data Git + runtime/contributions) ==="
docker compose exec -T ingestor python scripts/publish_to_web.py \
  --reasoning fast \
  --skip-named-graphs \
  --fuseki-url http://fuseki:3030 \
  --extra-contributions-dir /app/runtime/contributions

echo "=== [6/6] Verifikasi kesehatan Backend ==="
sleep 2
curl -sf http://127.0.0.1:8000/api/health
echo ""
echo "DEPLOY & AUTO-SYNC VPS SELESAI!"
