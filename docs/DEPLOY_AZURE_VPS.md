# Panduan Deployment Azure VPS — MediFinder (`medifinder.cloud`)

Dokumen ini memandu deployment **MediFinder** (Web + API + Fuseki + Ekstraktor Obat 24/7 + Dashboard Laporan/Input) ke **Azure VPS Ubuntu 24.04 LTS** dengan domain **`medifinder.cloud`**, sambil berbagi kapasitas server secara aman dengan demo **SIAKAD Bintar (`sandbox`)**.

---

## 1. Spesifikasi Azure VPS (Budget Saldo Trial \$100 USD / 1 Bulan)

- **Region Rekomendasi:** `Southeast Asia` (Singapore) atau `Indonesia Central` (Jakarta).
- **OS Image:** `Ubuntu Server 24.04 LTS - x64 Gen2` (gratis).
- **Ukuran VM:**
  - **Ideal untuk 30 hari penuh nonstop (\~\$87–\$92/bln):** `Standard_D2as_v5` (2 vCPU dedicated, 8 GiB RAM, x64) + Standard SSD E6/E10 (64–128 GiB) + Static Public IP.
  - **Alternatif kencang bila tersedia (\~\$114+/bln):** `Standard_D2ds_v7` (2 vCPU Xeon 6, 8 GiB RAM, 110 GiB NVMe lokal) — cocok untuk performa maksimal (perhatikan saldo \$100 akan terpakai penuh sebelum akhir hari ke-30 bila menyala 24 jam).
- **Inbound Ports:** `22` (SSH), `80` (HTTP), `443` (HTTPS).
- **Swap Wajib:** **4 GiB Swapfile** (`vm.swappiness=10`) dibuat otomatis oleh `deploy/vps-bootstrap.sh`.

---

## 2. Pembagian Resource Server (Total 8 GiB RAM / 2 vCPU)

| Zona Layanan | Container | Batas RAM | Batas CPU | Keterangan |
| :--- | :--- | :---: | :---: | :--- |
| **Shared Edge** | `medifinder-caddy` | 128 MB | 0.25 | Pemilik tunggal port `:80/:443` via network `vps-edge-net` |
| **MediFinder** | `medifinder-fuseki` (`-Xmx2g`) | 2.4 GB | 0.65 | Triplestore RDF/OWL |
| **MediFinder** | `medifinder-backend` (2 workers) | 600 MB | 0.45 | FastAPI + GraphRAG + Admin API |
| **MediFinder** | `medifinder-frontend` | 64 MB | 0.10 | Nginx SPA + Dashboard `/admin` |
| **MediFinder 24/7** | `medifinder-ingestor` | 1.2 GB | 0.50 | Ekstraktor 24/7 + Auto-Publish (bisa dijeda 1 klik saat presentasi) |
| **SIAKAD Bintar Demo (`sandbox`)** | Postgres + Redis + Backend + Web + PDF Worker | \~1.8 GB total | 0.60 | Terisolasi di folder terpisah, menempel ke `vps-edge-net` & `deploy/caddy-sites/*.caddy` |

> **Tips Presentasi:** Sebelum demo presentasi di depan penguji/klien, buka `https://ops.medifinder.cloud` (atau `/admin`) lalu klik **Mode Presentasi (Jeda)** agar worker 24/7 berhenti sementara dan 100% CPU bebas melayani demo SIAKAD Bintar maupun MediFinder.

---

## 3. Pengaturan DNS `medifinder.cloud`

Tambahkan DNS `A` Record berikut ke Public IP Azure VM Anda:

| Type | Host / Name | Value | Proxy (jika Cloudflare) |
| :---: | :--- | :--- | :--- |
| `A` | `@` (`medifinder.cloud`) | `<PUBLIC_IP_AZURE_VM>` | DNS Only atau Proxied (SSL mode **Full (Strict)**) |
| `A` | `www` | `<PUBLIC_IP_AZURE_VM>` | DNS Only atau Proxied (SSL mode **Full (Strict)**) |
| `A` | `ops` (`ops.medifinder.cloud`) | `<PUBLIC_IP_AZURE_VM>` | DNS Only atau Proxied (SSL mode **Full (Strict)**) |
| `A` | `sandbox` *(untuk SIAKAD)* | `<PUBLIC_IP_AZURE_VM>` | DNS Only atau Proxied |

---

## 4. Langkah Deploy di Azure VPS

```bash
# 1. Login SSH ke VPS
ssh -i medifinder-azure.pem azureuser@<PUBLIC_IP_AZURE_VM>

# 2. Clone repo ke /opt/medifinder
sudo mkdir -p /opt/medifinder && sudo chown -R $USER:$USER /opt/medifinder
git clone https://github.com/DemonAITYX/MediFinder.git /opt/medifinder
cd /opt/medifinder

# 3. Jalankan bootstrap server (Swap 4GB, Docker, UFW, fail2ban, vps-edge-net)
sudo bash deploy/vps-bootstrap.sh

# 4. Siapkan .env produksi (isi FUSEKI_PASSWORD, ADMIN_DASHBOARD_TOKEN, LLM_*)
cp .env.example .env
nano .env

# 5. Jalankan semua layanan (Fuseki, Backend, Ingestor 24/7, Frontend, Caddy)
docker compose up -d --build

# 6. Publish awal Knowledge Graph ke Fuseki
docker compose exec -T ingestor python scripts/publish_to_web.py \
  --reasoning fast --skip-named-graphs --fuseki-url http://fuseki:3030
```

## 5. Akses & Verifikasi

- **Aplikasi Publik:** `https://medifinder.cloud`
- **Dashboard Laporan & Input 24/7:** `https://ops.medifinder.cloud` atau `https://medifinder.cloud/admin`
- **Cek Kesehatan API:** `curl -sf https://medifinder.cloud/api/health`
- **Cek Penggunaan Memori & Swap:** `free -h && docker stats --no-stream`
