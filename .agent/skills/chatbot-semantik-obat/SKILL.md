---
name: chatbot-semantik-obat
description: Panduan standar pengembangan Chatbot GraphRAG Obat menggunakan OpenAI SDK ke Google AI Studio (Gemini) dan triplestore SPARQL untuk proyek Website Semantik Obat (MediFinder).
---

# Standar Chatbot Semantik Obat (GraphRAG)

Dokumen ini adalah panduan wajib bagi pengembang dan AI agent yang membangun layanan chatbot berbasis GraphRAG pada proyek **Website Semantik Obat (MediFinder)**.

---

## Aturan Git Wajib (PR Governance)

- **Tim Proyek**: `@DemonAITYX` (Project Manager), `@byuubub`, `@vshndrr`, `@albariqitarigan`, `@yopalll`.
- **Atribusi Author Commit Wajib**: `--author="Yosua Valentino <184183907+yopalll@users.noreply.github.com>"` (atau gunakan `git c "pesan commit"`).
- **DILARANG** keras melakukan `git push` atau `git merge` ke branch `main`.
- Setiap pengerjaan tugas **wajib** dilakukan di branch baru (`feat/<nama-fitur>`), **diverifikasi agar tidak ada error** (`uv run pytest` lulus), lalu **langsung di-commit, di-push ke `origin`, dan dibuatkan Pull Request ke `main`** agar Project Manager (`@DemonAITYX`) bisa langsung melakukan merge di GitHub.

---

## 1. Tech Stack & Konfigurasi LLM

- Gunakan Python `openai` SDK (`AsyncOpenAI`) yang diarahkan ke endpoint kompatibel Google AI Studio:
  - `base_url="https://generativelanguage.googleapis.com/v1beta/openai/"`
  - `api_key`: diambil dari environment variable `GEMINI_API_KEY`.
- **Model Utama**: `gemini-2.5-flash`
- **Auto-Fallback**: wajib otomatis berpindah ke `gemini-2.5-flash-lite` apabila panggilan ke model utama terkena rate limit (`429`), timeout, atau error layanan.

---

## 2. Arsitektur GraphRAG (Anti-Halusinasi)

Setiap permintaan chatbot **wajib** mengikuti alur tiga tahap berikut:
1. **Ekstraksi Entitas**: identifikasi nama obat, zat aktif, atau penyakit/indikasi dari pertanyaan pengguna.
2. **Retrieval Subgraf Fakta (SPARQL)**: query Apache Jena Fuseki untuk mengambil subgraf fakta yang relevan (dosis, indikasi, efek samping, interaksi obat, dan metadata).
3. **Generasi Jawaban Terbatas Fakta**:
   - Prompt sistem **wajib** menginstruksikan model untuk menjawab **HANYA** berdasarkan fakta subgraf yang ditemukan.
   - Jika fakta tidak tersedia di knowledge graph, model harus menyatakan secara eksplisit bahwa informasi belum tersedia pada basis data.
   - Wajib menyertakan **disclaimer medis singkat** di akhir jawaban (informasi bersifat edukatif, konsultasikan dengan dokter atau apoteker).
   - **DILARANG** menggunakan emoji dalam respons chatbot.
