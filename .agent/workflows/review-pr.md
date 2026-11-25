---
name: review-merge-pr
description: Prosedur standar khusus Project Manager (@DemonAITYX) untuk meninjau, mengaudit kepatuhan skill, memvalidasi CI lokal, dan menggabungkan (merge) Pull Request pada proyek Website Semantik Obat (MediFinder).
---

# Prosedur Review, Audit & Merge Pull Request (`@DemonAITYX`)

Dokumen ini adalah panduan eksekusi wajib bagi **Project Manager (`@DemonAITYX` / Nabil)** dan AI agent saat menjalankan tugas peninjauan serta penggabungan Pull Request ke branch `main`.

---

## Langkah 1 — Verifikasi Status `main` & Deteksi PR Terbuka

1. Pastikan saat ini berada di branch `main` dengan working tree yang bersih:
   ```bash
   git checkout main
   git status
   ```
2. Ambil daftar Pull Request yang masih terbuka beserta nomor PR, pembuatnya, dan nama branchnya:
   ```bash
   gh pr list --state open
   ```

---

## Langkah 2 — Checkout Branch PR Target

Ambil branch PR yang ingin ditinjau menggunakan GitHub CLI (atau fallback `git fetch` jika diperlukan):
```bash
gh pr checkout <NOMOR_PR>
# Alternatif manual:
# git fetch origin && git checkout <NAMA_BRANCH>
```

---

## Langkah 3 — Audit Perubahan & Validasi Modul

1. Periksa daftar seluruh file yang berubah dibandingkan `main`:
   ```bash
   git diff main...HEAD --name-only
   ```
2. Audit kode yang berubah terhadap standar skill pada `.agent/skills/` sesuai direktori modul yang terdampak:

   - **Jika ada perubahan di `data/`**:
     - Audit terhadap [kurasi-data-obat/SKILL.md](file:///c:/Users/Lenovo/MediFinder/.agent/skills/kurasi-data-obat/SKILL.md) (UTF-8, kelengkapan seluruh field wajib obat, konversi XML, validasi XSD).
     - Jika `data/scripts/validate_and_convert.py` tersedia, jalankan:
       ```bash
       python data/scripts/validate_and_convert.py
       ```

   - **Jika ada perubahan di `ontology/`**:
     - Audit terhadap [pemodelan-ontologi-obat/SKILL.md](file:///c:/Users/Lenovo/MediFinder/.agent/skills/pemodelan-ontologi-obat/SKILL.md) (prefix wajib, OWL 2 RL, SKOS `skos:altLabel`, output `ontology/obat_inferred.ttl`).
     - Uji parsing sintaks seluruh file `.owl` dan `.ttl` menggunakan `rdflib`:
       ```bash
       python -c "from pathlib import Path; import rdflib; [rdflib.Graph().parse(str(p), format='turtle') for p in list(Path('ontology').rglob('*.ttl')) + list(Path('ontology').rglob('*.owl'))]; print('RDF_SYNTAX_OK')"
       ```

   - **Jika ada perubahan di `backend/`**:
     - Audit terhadap [integrasi-sparql-backend/SKILL.md](file:///c:/Users/Lenovo/MediFinder/.agent/skills/integrasi-sparql-backend/SKILL.md) dan/atau [chatbot-semantik-obat/SKILL.md](file:///c:/Users/Lenovo/MediFinder/.agent/skills/chatbot-semantik-obat/SKILL.md):
       - Pastikan query SPARQL 1.1 mendeklarasikan `PREFIX` secara eksplisit dan memakai `OPTIONAL`.
       - Pastikan format response API konsisten (`status`, `data`, `sparql_query_used`), mendukung JSON-LD `schema.org/Drug`, dan ekspor XML/XPath.
       - Jika menyentuh chatbot/GraphRAG, pastikan menggunakan model utama `gemini-2.5-flash` dengan auto-fallback ke `gemini-2.5-flash-lite`, berbasis fakta subgraf SPARQL, serta menyertakan disclaimer medis tanpa emoji.
     - Jika `backend/pyproject.toml` tersedia, jalankan:
       ```bash
       uv run --directory backend pytest
       ```

   - **Jika ada perubahan di `frontend/`**:
     - Audit terhadap [frontend-web-semantik/SKILL.md](file:///c:/Users/Lenovo/MediFinder/.agent/skills/frontend-web-semantik/SKILL.md):
       - Pastikan **nol emoji** pada seluruh teks, label, tombol, dan komponen UI.
       - Pastikan tidak ada gradient warna (`bg-gradient-*`), shadow tebal (`shadow-lg`/`xl`/`2xl`), glassmorphism, atau animasi/hover yang mengubah ukuran (`scale`/`translate`).
       - Pastikan halaman detail obat menyisipkan `<script type="application/ld+json">` (`schema.org/Drug`) dan panel inspeksi RDF/SPARQL.
     - Jika `frontend/package.json` tersedia, jalankan:
       ```bash
       npm --prefix frontend run build
       ```

---

## Langkah 4 — Laporan Audit & Eksekusi Merge

1. Sajikan laporan ringkas hasil audit kepada `@DemonAITYX` dengan status **Lolos** atau **Perlu Perbaikan** untuk setiap modul yang berubah.
2. **Hanya jika seluruh pengecekan lolos** dan `@DemonAITYX` memberikan konfirmasi merge (atau langsung meminta merge):
   ```bash
   gh pr review <NOMOR_PR> --approve
   gh pr merge <NOMOR_PR> --squash --delete-branch
   ```
3. Kembali ke branch `main` dan sinkronkan perubahan terbaru:
   ```bash
   git checkout main && git pull origin main
   ```
