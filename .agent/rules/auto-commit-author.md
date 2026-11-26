# Aturan Otomatis Atribusi Author Commit (`--author`)

Setiap kali AI agent menjalankan perintah `git commit` pada repositori **MediFinder**, wajib menyertakan flag `--author` yang sesuai dengan modul/folder utama yang diubah:

| Modul / Path yang Diubah | Author (`--author`) |
| :--- | :--- |
| `data/contributions/<nama>_*.jsonl` *(kontribusi data FDA per anggota)* | **Wajib pakai author anggota masing-masing** sesuai nama kontributor (`bayu_*` -> `bayu`, `vshndrr_*` -> `vshndrr`, `albariqi_*` -> `Albariqi Deanda Tarigan`, `yopal_*` -> `Yosua Valentino`, `nabil_*` -> `NAS`) |
| `data/` *(selain `data/contributions/*.jsonl`)* | `"bayu <229546430+byuubub@users.noreply.github.com>"` |
| `ontology/` | `"vshndrr <234542813+vshndrr@users.noreply.github.com>"` |
| `backend/app/services/graphrag_service.py`, `backend/app/routers/chat.py`, `backend/tests/test_chat.py`, `frontend/src/components/ChatDrawer.tsx` | `"Yosua Valentino <184183907+yopalll@users.noreply.github.com>"` |
| `frontend/` *(selain `ChatDrawer.tsx`)* | `"Albariqi Deanda Tarigan <234525503+albariqitarigan@users.noreply.github.com>"` |
| `backend/` *(selain chatbot)*, `deploy/`, `.github/`, `.agent/`, `docker-compose.yml`, root config | `"NAS <90076897+DemonAITYX@users.noreply.github.com>"` |

### Aturan Pelaksanaan
- Jika satu tugas menyentuh beberapa modul, pisahkan commit per modul agar atribusi kontribusi tetap akurat, atau gunakan author dari modul utama tugas yang dikerjakan.
- Contoh perintah commit oleh agent:
  ```bash
  git commit --author="bayu <229546430+byuubub@users.noreply.github.com>" -m "feat(data): tambah dataset obat"
  ```
- Untuk commit manual dari terminal, pengembang dapat menggunakan alias Git `git c "pesan commit"` (dijalankan melalui `scripts/smart-commit.ps1`).
