# Panduan Kontribusi Proyek Website Semantik Obat (MediFinder)

Dokumen ini mengatur tata cara kolaborasi, pembagian peran, dan alur Git Pull Request pada monorepo **MediFinder**.

---

## Anggota Tim

- `@DemonAITYX` — Nabil (Project Manager, Reviewer & Merger)
- `@byuubub`
- `@vshndrr-code`
- `@albariqitarigan`
- `@yopalll`

---

## Aturan Git & Pull Request (Wajib)

1. **Dilarang Push atau Merge Langsung ke `main`**
   - Seluruh anggota tim **DILARANG** keras menjalankan `git push origin main` atau melakukan `git merge` ke branch `main` secara langsung.
2. **Alur Kerja Branch `feat/*`**
   - Setiap tugas baru wajib dikerjakan di branch terpisah dari `main` dengan format penamaan:
     ```bash
     git checkout main
     git pull origin main
     git checkout -b feat/<nama-fitur>
     ```
   - Lakukan commit secara terstruktur di branch fitur tersebut, lalu push ke remote branch fitur:
     ```bash
     git push origin feat/<nama-fitur>
     ```
3. **Review & Merge Eksklusif oleh `@DemonAITYX`**
   - Setelah push ke `feat/<nama-fitur>`, buat Pull Request menuju `main`.
   - Sesuai `.github/CODEOWNERS`, setiap Pull Request otomatis meminta review dari **`@DemonAITYX`**.
   - Hanya **`@DemonAITYX`** (Nabil - Project Manager) yang berhak menyetujui dan melakukan merge Pull Request ke branch `main`.

---

## Skill Agent Tim (`.agent/skills/`)

Gunakan skill yang sesuai dengan peran tugas Anda di Antigravity:
1. `kurasi-data-obat` — Kurasi dataset obat JSON/CSV, konversi XML, dan validasi XSD.
2. `pemodelan-ontologi-obat` — Pemodelan ontologi OWL 2 RL, taksonomi SKOS, dan reasoning `owlrl`.
3. `integrasi-sparql-backend` — Backend FastAPI, integrasi SPARQL 1.1 ke Fuseki, JSON-LD, XML/XPath, dan Docker/Caddy.
4. `frontend-web-semantik` — Antarmuka React 18 + TypeScript + Tailwind CSS (katalog klinis minimalis).
5. `chatbot-semantik-obat` — Chatbot GraphRAG berbasis Gemini (`openai` SDK) dan subgraf SPARQL.
