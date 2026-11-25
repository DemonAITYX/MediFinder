---
name: integrasi-sparql-backend
description: Panduan standar pengembangan backend, triplestore (Apache Jena Fuseki), integrasi query SPARQL 1.1, interoperabilitas semantik (JSON-LD & XML/XPath), dan deployment Docker untuk proyek Website Semantik Obat (MediFinder).
---

# Standar Pengembangan Backend, Triplestore & Integrasi SPARQL

Dokumen ini adalah panduan wajib bagi seluruh pengembang dan AI agent dalam membangun layanan backend, integrasi triplestore Apache Jena Fuseki, query SPARQL 1.1, serta interoperabilitas data semantik pada proyek **Website Semantik Obat (MediFinder)**.

---

## Aturan Git Wajib (PR Governance)

- **Tim Proyek**: `@DemonAITYX` (Project Manager), `@byuubub`, `@vshndrr`, `@albariqitarigan`, `@yopalll`.
- **Atribusi Author Commit Wajib**: `--author="NAS <90076897+DemonAITYX@users.noreply.github.com>"` (atau gunakan `git c "pesan commit"`).
- **DILARANG** keras melakukan `git push` atau `git merge` ke branch `main`.
- Setiap pengerjaan tugas **wajib** dilakukan di branch baru (`feat/<nama-fitur>`), **diverifikasi agar tidak ada error** (`uv run pytest` lulus), lalu **langsung di-commit, di-push ke `origin`, dan dibuatkan Pull Request ke `main`** agar Project Manager (`@DemonAITYX`) bisa langsung melakukan merge di GitHub.

---

## 1. Tech Stack & Package Manager

Seluruh komponen backend **wajib** menggunakan stack berikut:

| Kategori | Teknologi / Library | Peran |
| :--- | :--- | :--- |
| **Runtime** | Python `3.11+` | Bahasa pemrograman utama backend & pipeline semantik |
| **Package Manager** | `uv` | Manajemen dependensi, virtual environment, dan eksekusi script (`uv sync`, `uv run`) |
| **Web Framework** | `FastAPI` | Framework REST API berbasis Pydantic & OpenAPI |
| **ASGI Server** | `Uvicorn` | Server produksi/pengembangan ASGI untuk FastAPI |
| **HTTP Client** | `httpx` | Async HTTP client untuk komunikasi ke endpoint SPARQL Apache Jena Fuseki |
| **Semantic Web & Reasoning** | `rdflib`, `owlrl` | Parsing/serialisasi RDF (Turtle, JSON-LD, RDF/XML) dan inferensi OWL 2 RL |
| **XML & Validasi** | `lxml`, `xmlschema` | Pemrosesan XML, evaluasi query XPath, dan validasi terhadap skema XSD |
| **Testing** | `pytest` | Pengujian unit dan integrasi API, query SPARQL, serta validasi semantik |

---

## 2. Struktur Monorepo

```text
MediFinder/
├── data/               # Dataset mentah/terkurasi (CSV, JSON, XML) dan skema XSD
├── ontology/           # Skema OWL 2 RL, taksonomi SKOS, file Turtle (.ttl), dan script reasoning
├── backend/            # Aplikasi FastAPI, router SPARQL, service GraphRAG, dan unit tests
├── frontend/           # React 18 + TypeScript + Vite + Tailwind CSS
├── deploy/             # Dockerfile, docker-compose.yml, dan Caddyfile
└── .agent/
    └── skills/         # Folder skill untuk 5 anggota tim
```

---

## 3. Standar Query SPARQL 1.1

1. **Deklarasikan seluruh `PREFIX` secara eksplisit** di bagian atas setiap query (`rdf:`, `rdfs:`, `owl:`, `skos:`, `dc:`, `schema:`, `obat:`).
2. **Gunakan blok `OPTIONAL`** untuk properti yang bisa kosong (seperti efek samping sekunder atau interaksi obat) agar entitas obat tetap muncul pada hasil pencarian.
3. **Gunakan `FILTER(CONTAINS(LCASE(STR(?label)), LCASE("keyword")))`** untuk pencarian teks case-insensitive dan sanitasi literal string sebelum menyisipkan input pengguna.

---

## 4. Standar API & Interoperabilitas Semantik

- Semua endpoint JSON **wajib** menggunakan format response Pydantic yang konsisten (`status`, `data`, `sparql_query_used`).
- Wajib menyediakan endpoint JSON-LD (`application/ld+json`) yang valid mengikuti kosakata `https://schema.org/Drug`.
- Wajib menyediakan endpoint ekspor XML yang mendukung filter pencarian berbasis XPath menggunakan `lxml` dan validasi XSD.

---

## 5. Standar Deployment

- Seluruh layanan (Apache Jena Fuseki, FastAPI Backend, Frontend, dan Caddy reverse proxy) dikelola melalui **Docker Compose** dan **Caddyfile** untuk deployment di **Azure VPS Ubuntu**.
