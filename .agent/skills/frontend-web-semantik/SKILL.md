---
name: frontend-web-semantik
description: Panduan standar pengembangan antarmuka pengguna React 18 + TypeScript + Tailwind CSS dengan desain katalog klinis minimalis, schema.org JSON-LD, dan panel inspeksi RDF/SPARQL untuk proyek Website Semantik Obat (MediFinder).
---

# Standar Frontend Web Semantik (Katalog Klinis Minimalis)

Dokumen ini adalah panduan wajib bagi pengembang dan AI agent yang membangun antarmuka pengguna pada proyek **Website Semantik Obat (MediFinder)**.

---

## Aturan Git Wajib (PR Governance)

- **Tim Proyek**: `@DemonAITYX` (Project Manager), `@byuubub`, `@vshndrr`, `@albariqitarigan`, `@yopalll`.
- **Atribusi Author Commit Wajib**: `--author="Albariqi Deanda Tarigan <234525503+albariqitarigan@users.noreply.github.com>"` (atau gunakan `git c "pesan commit"`).
- **DILARANG** keras melakukan `git push` atau `git merge` ke branch `main`.
- Setiap pengerjaan tugas **wajib** dilakukan di branch baru (`feat/<nama-fitur>`), **diverifikasi agar tidak ada error** (`npm run build` / TypeScript check lulus), lalu **langsung di-commit, di-push ke `origin`, dan dibuatkan Pull Request ke `main`** agar Project Manager (`@DemonAITYX`) bisa langsung melakukan merge di GitHub.

---

## 1. Tech Stack Frontend

- **Framework**: React 18 + TypeScript
- **Build Tool**: Vite
- **Styling**: Tailwind CSS
- **Ikon**: `lucide-react`

---

## 2. Aturan Anti-AI UI (WAJIB DIPATUHI)

- **DILARANG** menggunakan emoji di seluruh teks, heading, tombol, badge, atau label UI (gunakan ikon monokrom `lucide-react` seperlunya).
- **DILARANG** menggunakan gradient warna (`bg-gradient-*`).
- **DILARANG** menggunakan bayangan tebal (`shadow-lg`, `shadow-xl`, `shadow-2xl`).
- **DILARANG** menggunakan efek glassmorphism (`backdrop-blur`, latar transparan berlapis).
- **DILARANG** menggunakan animasi atau efek hover yang mengubah ukuran/posisi elemen (`hover:scale-*`, `hover:-translate-y-*`).

---

## 3. Palet Warna & Gaya Katalog Klinis Minimalis

Gunakan desain katalog klinis yang bersih, flat, dan mudah dibaca:
- **Latar utama**: `#FAFAFA`
- **Permukaan kartu / panel**: `#FFFFFF` dengan border tipis `1px solid #E2E8F0`
- **Teks utama**: `#0F172A`
- **Teks sekunder**: `#475569`
- **Warna aksen tunggal**: `#0F766E`

---

## 4. Interoperabilitas Semantik di Frontend

- Halaman detail obat **wajib** menyisipkan tag `<script type="application/ld+json">` yang valid sesuai kosakata `https://schema.org/Drug` di DOM halaman.
- Antarmuka **wajib** menyediakan panel inspeksi RDF/SPARQL (menampilkan `sparql_query_used` dari API dan tautan/preview JSON-LD atau XML).
