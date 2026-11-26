# Tutorial Pecah Tugas Data OpenFDA & Auto-Sync ke Web MediFinder (Opsi A)

Panduan ini menjelaskan cara membagi pekerjaan input data obat dari **US FDA (OpenFDA)** ke seluruh anggota tim **tanpa konflik Git**, serta cara membuat data baru **otomatis masuk ke web MediFinder** baik di **laptop lokal (`localhost`)** maupun **VPS produksi**.

---

## Arsitektur Alur Kerja (Anti-Konflik Git)

Kunci agar 5 orang bisa memasukkan data secara paralel tanpa konflik:
1. **Jangan pernah mengedit `data/processed/drugs.json`, `drugs.xml`, atau `ontology/obat_inferred.ttl` secara manual di PR data.**
2. Setiap anggota hanya membuat **1 file miliknya sendiri** di folder `data/contributions/` (format `.jsonl`, contoh: `bayu_part01.jsonl`).
3. File mentah OpenFDA (`.json.zip` 125–145 MB) disimpan di folder `../DATA/` **di luar repo Git** (tidak pernah di-push ke GitHub).
4. Setelah PR disetujui & di-merge oleh `@DemonAITYX`, pipeline otomatis menggabungkan seluruh file `data/contributions/*.jsonl` (deduplikasi otomatis berdasarkan kode unik **FDA UNII**), memvalidasi XSD, membangun Knowledge Graph OWL/RDF, dan mengunggahnya ke **Apache Jena Fuseki** hingga langsung tampil di web.

```mermaid
flowchart LR
    A["Tiap Anggota (Part 01..13)"] --> B["Jalankan ingest_fda_partition.py"]
    B --> C["File Shard Unik (data/contributions/*.jsonl)"]
    C --> D["Pull Request ke main (CI Validasi)"]
    D --> E["PM Merge ke main"]
    E --> F["VPS Auto-Deploy (GitHub Actions SSH)"]
    E --> G["Laptop Lokal (git pull + publish_to_web.py)"]
    F --> H["Web MediFinder LIVE (Fuseki + XML + Chatbot)"]
    G --> H
```

---

## 1. Link Sumber Resmi OpenFDA & Linked Open Data

Semua tautan di bawah adalah sumber resmi berlisensi **Public Domain / CC0** yang diverifikasi langsung dari manifest resmi OpenFDA (`export_date: 2026-11-26`):

### A. Portal & Manifest Resmi OpenFDA
| Sumber | Kegunaan | Link Resmi |
| :--- | :--- | :--- |
| **OpenFDA Downloads Portal** | Halaman indeks resmi seluruh dataset bulk FDA | https://open.fda.gov/apis/downloads/ |
| **OpenFDA Master Manifest JSON** | Daftar link `.json.zip` terbaru (dibaca otomatis oleh skrip kita) | https://api.fda.gov/download.json |
| **Dokumentasi `/drug/label`** | Dokumentasi skema monograf obat SPL | https://open.fda.gov/apis/drug/label/download/ |
| **Dokumentasi `/drug/event` (FAERS)** | Dokumentasi laporan efek samping empiris pasien | https://open.fda.gov/apis/drug/event/download/ |
| **Lisensi OpenFDA** | Syarat penggunaan (CC0 1.0 Public Domain) | https://open.fda.gov/license/ |

### B. 14 Link Download Langsung OpenFDA Drug Labeling (`/drug/label` — 265.067 Label SPL)
> **Catatan:** Anda **tidak wajib download manual lewat browser**, karena skrip `ingest_fda_partition.py --part <N>` otomatis mengunduh file yang sesuai. Tautan langsung di bawah disediakan bila Anda ingin mengunduh manual menggunakan IDM / browser lalu menaruhnya di folder `../DATA/`.

| Partisi | Ukuran ZIP | Jumlah Label | Status Saat Ini | Link Download Resmi (`.json.zip`) |
| :---: | :---: | :---: | :---: | :--- |
| **Part 01** | 130,50 MB | 20.000 | Belum diproses | https://download.open.fda.gov/drug/label/drug-label-0001-of-0014.json.zip |
| **Part 02** | 143,93 MB | 20.000 | Belum diproses | https://download.open.fda.gov/drug/label/drug-label-0002-of-0014.json.zip |
| **Part 03** | 135,95 MB | 20.000 | Belum diproses | https://download.open.fda.gov/drug/label/drug-label-0003-of-0014.json.zip |
| **Part 04** | 136,89 MB | 20.000 | Belum diproses | https://download.open.fda.gov/drug/label/drug-label-0004-of-0014.json.zip |
| **Part 05** | 125,32 MB | 20.000 | Belum diproses | https://download.open.fda.gov/drug/label/drug-label-0005-of-0014.json.zip |
| **Part 06** | 137,50 MB | 20.000 | Belum diproses | https://download.open.fda.gov/drug/label/drug-label-0006-of-0014.json.zip |
| **Part 07** | 140,19 MB | 20.000 | Belum diproses | https://download.open.fda.gov/drug/label/drug-label-0007-of-0014.json.zip |
| **Part 08** | 137,55 MB | 20.000 | Belum diproses | https://download.open.fda.gov/drug/label/drug-label-0008-of-0014.json.zip |
| **Part 09** | 126,07 MB | 20.000 | Belum diproses | https://download.open.fda.gov/drug/label/drug-label-0009-of-0014.json.zip |
| **Part 10** | 133,55 MB | 20.000 | Belum diproses | https://download.open.fda.gov/drug/label/drug-label-0010-of-0014.json.zip |
| **Part 11** | 140,15 MB | 20.000 | Belum diproses | https://download.open.fda.gov/drug/label/drug-label-0011-of-0014.json.zip |
| **Part 12** | 135,40 MB | 20.000 | Belum diproses | https://download.open.fda.gov/drug/label/drug-label-0012-of-0014.json.zip |
| **Part 13** | 126,39 MB | 20.000 | Belum diproses | https://download.open.fda.gov/drug/label/drug-label-0013-of-0014.json.zip |
| **Part 14** | 40,11 MB | 5.067 | **Sudah dipakai (v4)** | https://download.open.fda.gov/drug/label/drug-label-0014-of-0014.json.zip |

### C. Sumber Pendukung Resmi (Otomatis Dipanggil oleh Skrip)
| Sumber | Data yang Diambil | Link Resmi |
| :--- | :--- | :--- |
| **OpenFDA NDC Directory** | Direktori produk & sediaan (138.688 record, 26,89 MB) | https://download.open.fda.gov/drug/ndc/drug-ndc-0001-of-0001.json.zip |
| **OpenFDA Drugs@FDA** | Daftar obat disetujui FDA (29.481 record, 8,99 MB) | https://download.open.fda.gov/drug/drugsfda/drug-drugsfda-0001-of-0001.json.zip |
| **OpenFDA FAERS (2026 Q1)** | Contoh partisi terbaru laporan efek samping pasien | https://download.open.fda.gov/drug/event/2026q1/drug-event-0031-of-0031.json.zip |
| **Wikidata SPARQL (CC0)** | DrugBank ID (`P715`), WHO ATC (`P267`), CAS (`P231`), DBpedia URI | https://query.wikidata.org/ |
| **NIH RxClass API** | Klasifikasi WHO ATC & kelas farmakologi FDA (EPC/MoA) | https://rxnav.nlm.nih.gov/RxClassAPIs.html |
| **DailyMed (US NLM)** | Tautan resmi monograf SPL berdasarkan `setid` | https://dailymed.nlm.nih.gov/dailymed/ |

---

## 2. Saran Pembagian Tugas Tim (5 Anggota)

Karena **Part 14** sudah dipakai untuk 1.000 obat pertama, sisa **Part 01–13** bisa dibagi rata seperti ini:

| Anggota Tim | Jatah Partisi OpenFDA | Nama File Output (Otomatis) | Contoh Perintah Cepat |
| :--- | :---: | :--- | :--- |
| **`@byuubub`** | Part 01, 02, 03 | `bayu_part01.jsonl`, dst. | `... --part 1 --contributor bayu --limit 150` |
| **`@vshndrr-code`** | Part 04, 05, 06 | `vshndrr_part04.jsonl`, dst. | `... --part 4 --contributor vshndrr --limit 150` |
| **`@albariqitarigan`** | Part 07, 08, 09 | `albariqi_part07.jsonl`, dst. | `... --part 7 --contributor albariqi --limit 150` |
| **`@yopalll`** | Part 10, 11 | `yopal_part10.jsonl`, dst. | `... --part 10 --contributor yopal --limit 150` |
| **`@DemonAITYX`** | Part 12, 13 *(+ Reviewer/Merger)* | `nabil_part12.jsonl`, dst. | `... --part 12 --contributor nabil --limit 150` |

> **Tips:** Tiap anggota bisa mengerjakan **1 partisi per Pull Request** (misal `--limit 100` atau `--limit 150` obat baru per sesi) supaya PR cepat selesai, mudah direview, dan tidak menunggu semua partisi rampung sekaligus!

---

## 3. Tutorial Step-by-Step untuk Tiap Anggota di Laptop

### Langkah 1 — Persiapan Awal (Cukup Sekali)
Buka terminal (PowerShell di Windows / Terminal di Mac & Linux) di dalam folder repository `MediFinder`:

```bash
# 1. Pastikan repo terbaru dari main
git checkout main
git pull origin main

# 2. Pasang dependensi Python di backend/.venv menggunakan uv
cd backend
uv sync
cd ..

# 3. Salin .env.example menjadi .env lalu isi API key LLM Anda sendiri
cp .env.example .env
```

Isi konfigurasi LLM di file `.env` (file `.env` otomatis diabaikan Git sehingga API key Anda aman):
```env
LLM_BASE_URL=https://...    # atau router lokal / DeepSeek / OpenAI-compatible Anda
LLM_API_KEY=sk-...
LLM_MODEL=deepseek-chat
```

### Langkah 2 — Buat Branch Fitur Baru
Ikuti aturan `CONTRIBUTING.md` (dilarang keras commit langsung ke `main`):

```bash
git checkout main
git pull origin main
git checkout -b feat/fda-part01-bayu
```
*(Ganti `part01-bayu` dengan nomor partisi dan nama Anda.)*

### Langkah 3 — Jalankan 1 Perintah Ingest & Lokalisasi
Jalankan skrip `data/scripts/ingest_fda_partition.py` menggunakan interpreter `backend/.venv`:

**Windows (PowerShell):**
```powershell
backend\.venv\Scripts\python.exe data\scripts\ingest_fda_partition.py `
  --part 1 `
  --contributor bayu `
  --limit 150
```

**Mac / Linux:**
```bash
backend/.venv/bin/python data/scripts/ingest_fda_partition.py \
  --part 1 \
  --contributor bayu \
  --limit 150
```

**Apa yang dikerjakan skrip ini secara otomatis?**
1. Mengecek manifest `https://api.fda.gov/download.json` dan mengunduh `drug-label-0001-of-0014.json.zip` ke folder `../DATA/` di luar repo Git *(skip download jika sudah ada)*.
2. Memindai langsung isi arsip `.zip` tanpa perlu unzip manual, memilih zat aktif tunggal terkaya yang **belum ada** di `drugs.json` maupun di file kontribusi anggota lain.
3. Otomatis mengambil **DrugBank ID, WHO ATC, CAS, DBpedia** dari Wikidata & NIH RxClass, serta mengekstrak interaksi antar-obat dari label SPL.
4. Melokalisasi deskripsi, indikasi, mekanisme kerja, dosis, efek samping, dan interaksi ke **Bahasa Indonesia klinis** melalui LLM secara paralel (anti-halusinasi).
5. Menyimpan hasilnya per gelombang ke `data/contributions/bayu_part01.jsonl` (jika terhenti di tengah jalan, cukup jalankan ulang perintah yang sama untuk **melanjutkan otomatis**!).
6. Memvalidasi seluruh isi file `bayu_part01.jsonl` sebelum selesai.

> **Cek daftar link terbaru kapan saja lewat terminal:**
> ```bash
> backend/.venv/bin/python data/scripts/ingest_fda_partition.py --list-parts
> ```
>
> **Jika 2 orang ingin membagi 1 partisi yang sama:** tambahkan `--shard 1/2` (orang pertama) dan `--shard 2/2` (orang kedua).
>
> **Jika sudah download manual via browser/IDM:** simpan file `.json.zip` atau `.json` di `../DATA/` lalu jalankan dengan `--input ../DATA/drug-label-0001-of-0014.json.zip`.

### Langkah 4 — Validasi & (Opsional) Preview di Web Laptop Lokal
Cek validasi file kontribusi Anda (harus keluar `VALIDASI KONTRIBUSI SUKSES`):

```bash
# Windows: ganti backend/.venv/bin/python menjadi backend\.venv\Scripts\python.exe
backend/.venv/bin/python data/scripts/merge_contributions.py --validate-only
```

Jika Anda ingin **langsung melihat obat baru di web `http://localhost` laptop Anda** (pastikan `docker compose up -d` sedang menyala):
```bash
python scripts/publish_to_web.py
```
> **PENTING sebelum commit PR:** Jika Anda baru saja menjalankan `publish_to_web.py` di laptop, file turunan seperti `drugs.json`, `drugs.xml`, `obat_inferred.ttl` ikut berubah secara lokal. **Jangan ikutkan file turunan tersebut ke commit PR Anda** — cukup commit file kontribusi Anda di `data/contributions/` saja!

### Langkah 5 — Commit & Buka Pull Request (0% Konflik!)
Pastikan Anda **hanya melakukan `git add` pada file `.jsonl` Anda sendiri**:

```bash
git add data/contributions/bayu_part01.jsonl
git commit -m "feat(data): tambah 150 obat OpenFDA part 01 oleh bayu"
git push -u origin feat/fda-part01-bayu
```

Buka GitHub -> buat **Pull Request** ke `main` -> tunggu **4 CI check hijau** (termasuk validasi otomatis `data/contributions/*.jsonl`) -> `@DemonAITYX` klik **Merge**!

*(Jika sebelumnya Anda sempat menjalankan `publish_to_web.py` di laptop, kembalikan file turunan lokal dengan `git checkout -- data/processed ontology` setelah commit agar working tree bersih.)*

---

## 4. Cara Sinkronisasi ke Web di Laptop Lokal (Setelah Ada PR yang Di-merge)

Setiap kali ada anggota tim yang PR-nya sudah di-merge ke `main`, siapa pun yang menjalankan web di laptop cukup lakukan **2 perintah ini**:

```bash
git checkout main
git pull origin main
python scripts/publish_to_web.py
```

Skrip `scripts/publish_to_web.py` otomatis menjalankan seluruh 5 tahap:
1. Merge semua `data/contributions/*.jsonl` ke `data/processed/drugs.json` (deduplikasi by `UNII`)
2. Validasi JSON & generate ulang `drugs.csv`, `drugs.xml`, `drugs_drugbank.xml` (+ validasi XSD)
3. Sinkronisasi taksonomi SKOS & sinonim penyakit ke `ontology/obat_schema.owl`
4. Build ulang RDF Knowledge Graph (`ontology/obat_inferred.ttl`)
5. Upload langsung ke **Apache Jena Fuseki** lokal (`http://localhost:3030/obat`) -> refresh browser `http://localhost` dan data baru langsung muncul!

---

## 5. Tutorial Setup VPS Sekali Saja (Agar Merge PR = Otomatis Live!)

Workflow `.github/workflows/deploy-vps.yml` dan skrip `deploy/vps-sync.sh` sudah disiapkan di repo ini. Anda hanya perlu mengonfigurasi VPS **satu kali saja**:

### Langkah A — Setup Awal di VPS Ubuntu
Login SSH ke VPS Anda, lalu jalankan:

```bash
# 1. Pastikan Docker, Docker Compose plugin, Git, curl, dan uv sudah terpasang
sudo apt update && sudo apt install -y git curl python3-venv
curl -LsSf https://astral.sh/uv/install.sh | sh
source ~/.bashrc

# 2. Clone repository MediFinder di VPS
git clone https://github.com/DemonAITYX/MediFinder.git ~/MediFinder
cd ~/MediFinder

# 3. Buat file .env khusus produksi VPS
cp .env.example .env
nano .env
```

Isi `.env` di VPS (pastikan password Fuseki kuat dan naikkan RAM Fuseki jika target data >3.000 obat):
```env
FUSEKI_URL=http://localhost:3030
FUSEKI_DATASET=obat
FUSEKI_USER=admin
FUSEKI_PASSWORD=ganti_password_kuat_anda
FUSEKI_JVM_ARGS=-Xmx2g

LLM_BASE_URL=https://...
LLM_API_KEY=sk-...
LLM_MODEL=deepseek-chat
```

*(Opsional: ganti `:80` pada `deploy/Caddyfile` dengan domain publik Anda agar HTTPS Let's Encrypt aktif otomatis.)*

Jalankan sinkronisasi & deploy pertama kali di VPS:
```bash
chmod +x deploy/vps-sync.sh
bash deploy/vps-sync.sh
```

### Langkah B — Buat SSH Deploy Key di VPS untuk GitHub Actions
Masih di terminal VPS:
```bash
ssh-keygen -t ed25519 -C "github-actions-medifinder" -f ~/.ssh/medifinder_deploy -N ""
cat ~/.ssh/medifinder_deploy.pub >> ~/.ssh/authorized_keys
chmod 600 ~/.ssh/authorized_keys

# Tampilkan private key untuk disalin ke GitHub Secrets:
cat ~/.ssh/medifinder_deploy
```

### Langkah C — Masukkan GitHub Secrets (Cukup oleh `@DemonAITYX`)
Buka repository GitHub -> **Settings** -> **Secrets and variables** -> **Actions** -> **New repository secret**, lalu tambahkan:

| Nama Secret | Contoh Isi | Wajib? |
| :--- | :--- | :---: |
| `VPS_HOST` | `123.45.67.89` atau `medifinder.domain.com` | Wajib |
| `VPS_USER` | `ubuntu` atau `root` | Wajib |
| `VPS_SSH_KEY` | Seluruh isi `~/.ssh/medifinder_deploy` (dari `-----BEGIN...` sampai `...END-----`) | Wajib |
| `VPS_PORT` | `22` *(isi jika SSH pakai port custom)* | Opsional |
| `VPS_APP_DIR` | `/home/ubuntu/MediFinder` *(default `~/MediFinder`)* | Opsional |

### Selesai! Apa yang Terjadi Sekarang?
Mulai saat itu, **setiap kali `@DemonAITYX` menekan tombol Merge pada Pull Request data obat dari anggota mana pun**:
1. GitHub Actions **`Auto-Deploy & Sync Knowledge Graph to VPS`** otomatis menyala.
2. GitHub Actions SSH ke VPS -> `git pull` -> `docker compose up -d --build` -> menjalankan `scripts/publish_to_web.py` (merge semua file kontribusi -> build XML/OWL/RDF -> upload ke Fuseki).
3. Dalam beberapa menit, **obat-obat baru dari seluruh anggota tim otomatis live di web VPS** beserta halaman katalog, detail DrugBank, graf interaksi, ekspor XML, dan Chatbot GraphRAG!

*(Anda juga bisa memicu sinkronisasi VPS kapan saja lewat tab **Actions -> Auto-Deploy & Sync Knowledge Graph to VPS -> Run workflow**.)*

---

## 6. Troubleshooting Cepat

| Masalah | Solusi |
| :--- | :--- |
| **Saldo / kuota API LLM habis di tengah proses** | Tenang — semua obat yang sudah selesai tersimpan aman di file `data/contributions/<nama>_partXX.jsonl`. Setelah isi ulang / ganti API key di `.env`, jalankan ulang perintah yang sama dan skrip otomatis melanjutkan dari obat berikutnya. |
| **Muncul error `LLM_BASE_URL belum diset`** | Pastikan file `.env` ada di root `MediFinder/.env`. Jika hanya ingin tes teknis tanpa LLM, tambahkan flag `--no-llm` (khusus uji coba, jangan di-PR untuk produksi). |
| **File mentah OpenFDA tidak sengaja ter-stage di Git** | Jangan pernah menaruh file `.json` / `.zip` mentah di dalam folder `MediFinder/`. Selalu simpan di `../DATA/` (di luar folder repo Git). |
| **Obat saya duplikat dengan teman lain** | Tidak masalah — `merge_contributions.py` otomatis melakukan deduplikasi berdasarkan **FDA UNII** & nama generik saat merge ke `drugs.json`. |
| **RAM Fuseki terasa penuh di VPS (>4.000 obat)** | Ubah `FUSEKI_JVM_ARGS=-Xmx2g` (atau `-Xmx4g`) di `.env` VPS lalu jalankan `docker compose up -d fuseki`. |

---

## 7. Skema Ambil Alih (*Takeover*) & Jika Pemilik Partisi Mengerjakan Susulan

Jika ada anggota tim berhalangan/tertidur sehingga jatah partisinya diambil alih oleh anggota lain (misal `@yopalll` membantu mengerjakan Part 04–06 sebagai `yopal_part04.jsonl` dengan commit `--author` miliknya sendiri), lalu pemilik partisi asli tiba-tiba bangun dan ikut menjalankan skrip untuk partisi yang sama (`vshndrr_part04.jsonl`), sistem tetap **100% aman**:

1. **0% Konflik Git:** Nama file tetap berbeda (`yopal_part04.jsonl` vs `vshndrr_part04.jsonl`), sehingga dua Pull Request tidak pernah menyentuh file yang sama.
2. **Otomatis Scan Branch Remote & PR Aktif:** Sebelum memilih kandidat obat baru, `ingest_fda_partition.py` otomatis menjalankan `git fetch origin --quiet` dan membaca seluruh `data/contributions/*.jsonl` dari branch `origin/*` (bahkan PR yang belum di-merge). Obat-obatan yang sudah diambil oleh penolong **otomatis dilewati**, sehingga pemilik asli otomatis mengambil **obat unik batch berikutnya** dari 20.000 label pada partisi tersebut — hasilnya saling melengkapi, bukan tumpang tindih!
3. **Deduplikasi Otomatis saat Merge:** Jika ada anggota yang lupa `git pull` dan terlanjur mengolah UNII yang sama, `merge_contributions.py` otomatis menyaring berdasarkan `UNII` dan `generic_name` sehingga hanya obat unik yang masuk ke `drugs.json` / Knowledge Graph tanpa duplikasi dan tanpa error.
4. **Atribusi Tetap Adil:** Setiap file `.jsonl` tercatat atas nama pembuatnya masing-masing (`_contribution_meta.contributor` & `--author` commit Git).

