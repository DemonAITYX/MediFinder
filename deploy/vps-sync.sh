#!/usr/bin/env bash
set -euo pipefail

# Skrip sinkronisasi & auto-publish MediFinder untuk VPS Ubuntu.
# Dipanggil otomatis oleh .github/workflows/deploy-vps.yml setiap kali PR di-merge ke main,
# atau dapat dijalankan manual di VPS: bash deploy/vps-sync.sh

APP_DIR="${VPS_APP_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
cd "$APP_DIR"

echo "=== [1/5] Pull perubahan terbaru dari origin/main ==="
git fetch origin main
git checkout main
# Pastikan file turunan yang di-generate lokal tidak memblokir pull
git reset --hard origin/main

echo "=== [2/5] Pastikan Docker Compose (Fuseki, Backend, Frontend, Caddy) berjalan ==="
docker compose up -d --build

echo "=== [3/5] Siapkan environment Python backend (uv) ==="
if command -v uv >/dev/null 2>&1; then
  (cd backend && uv sync --frozen || uv sync)
elif [ ! -d "backend/.venv" ]; then
  echo "WARNING: uv belum terpasang; membuat venv standar di backend/.venv..."
  python3 -m venv backend/.venv
  backend/.venv/bin/pip install --upgrade pip
  backend/.venv/bin/pip install httpx rdflib owlrl lxml xmlschema python-dotenv openai
fi

echo "=== [4/5] Tunggu Fuseki siap & jalankan publish_to_web.py ==="
for i in $(seq 1 30); do
  if curl -sf http://127.0.0.1:3030/\$/ping >/dev/null 2>&1; then
    echo "Fuseki siap!"
    break
  fi
  echo "Menunggu Fuseki... ($i/30)"
  sleep 2
done

# Jalankan pipeline lengkap: merge data/contributions/*.jsonl -> XML/XSD -> SKOS -> KG -> upload Fuseki
python3 scripts/publish_to_web.py --reasoning fast --skip-named-graphs --fuseki-url http://127.0.0.1:3030

echo "=== [5/5] Verifikasi kesehatan Backend & jumlah obat di Web ==="
sleep 2
curl -sf http://127.0.0.1:8000/api/health
echo ""
echo "DEPLOY & AUTO-SYNC VPS SELESAI!"
