---
name: kurasi-data-obat
description: Panduan standar kurasi dataset obat, struktur JSON/CSV, konversi XML, dan validasi skema XSD untuk proyek Website Semantik Obat (MediFinder).
---

# Standar Kurasi Data Obat & Validasi Skema

Dokumen ini adalah panduan wajib bagi pengembang dan AI agent yang bertugas mengkurasi data obat pada proyek **Website Semantik Obat (MediFinder)**.

---

## Aturan Git Wajib (PR Governance)

- **Tim Proyek**: `@DemonAITYX` (Project Manager), `@byuubub`, `@vshndrr`, `@albariqitarigan`, `@yopalll`.
- **Atribusi Author Commit Wajib**: `--author="bayu <229546430+byuubub@users.noreply.github.com>"` (atau gunakan `git c "pesan commit"`).
- **DILARANG** keras melakukan `git push` atau `git merge` ke branch `main`.
- Setiap pengerjaan tugas **wajib** dilakukan di branch baru (`feat/<nama-fitur>`), **diverifikasi agar tidak ada error** (validasi JSON/CSV/XML/XSD lulus), lalu **langsung di-commit, di-push ke `origin`, dan dibuatkan Pull Request ke `main`** agar Project Manager (`@DemonAITYX`) bisa langsung melakukan merge di GitHub.

---

## 1. Format Data Utama

Seluruh dataset terkurasi disimpan menggunakan encoding **UTF-8** pada path berikut:
- `data/processed/drugs.json` (format JSON terstruktur utama)
- `data/processed/drugs.csv` (format tabular UTF-8 untuk inspeksi/pipeline)

---

## 2. Field Wajib Setiap Obat

Setiap entitas obat di `data/processed/drugs.json` **wajib** memiliki field berikut:

| Field | Tipe / Sub-field | Keterangan |
| :--- | :--- | :--- |
| `drug_id` | `string` | Slug unik huruf kecil (contoh: `paracetamol-500mg`) |
| `generic_name` | `string` | Nama generik standar obat |
| `brand_names` | `list[string]` | Daftar nama dagang/merek yang beredar |
| `active_ingredients` | `list[object]` | Wajib memiliki `name` dan `strength` |
| `therapeutic_class` | `string` | Kelas terapi farmakologi |
| `description` | `string` | Deskripsi klinis ringkas dan objektif |
| `indications` | `list[string]` | Daftar indikasi medis / penyakit |
| `dosage` | `object` | Wajib memiliki `adult`, `pediatric`, `max_daily_dose`, `administration_route` |
| `side_effects` | `list[object]` | Wajib memiliki `effect` dan `frequency` |
| `interactions` | `list[object]` | Wajib memiliki `interacting_drug_or_ingredient`, `severity`, `description` |
| `dublin_core` | `object` | Wajib memiliki `dc_title`, `dc_source`, `dc_publisher`, `dc_date`, `dc_language` |

---

## 3. Konversi XML & Validasi Skema XSD

Setiap pembaruan pada dataset **wajib** lolos tahap konversi dan validasi berikut sebelum di-commit:
1. Konversi dataset ke `data/processed/drugs.xml` menggunakan `pandas` dan `lxml`.
2. Validasi `data/processed/drugs.xml` terhadap skema `data/schema/drug_catalog.xsd` menggunakan `xmlschema` (zero validation errors).
