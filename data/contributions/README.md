# Kontribusi Data Obat OpenFDA (Sharded / Anti-Konflik Git)

Folder ini menyimpan file kontribusi obat per anggota tim atau per partisi OpenFDA dalam format **JSON Lines (`.jsonl`)** — satu baris = satu objek obat valid mengikuti skema `data/processed/drugs.json`.

## Aturan Penamaan File
Gunakan nama unik per anggota & partisi agar **tidak pernah terjadi konflik Git antar PR**:

```text
data/contributions/<nama_anggota>_part<NN>.jsonl
```

Contoh:
- `bayu_part01.jsonl`
- `vshndrr_part04.jsonl`
- `albariqi_part07.jsonl`
- `yopal_part10.jsonl`
- `nabil_part12.jsonl`

## Cara Kerja Otomatis
1. Setiap anggota membuat file `.jsonl` miliknya sendiri lewat `data/scripts/ingest_fda_partition.py`, melakukan `git commit` **atas nama/author masing-masing** (otomatis dikenali dari awalan nama file oleh `scripts/smart-commit.ps1` / `git c`, atau memakai `--author` yang dicetak skrip), lalu membuka Pull Request ke `main`.
2. **Jangan commit file mentah FDA** (`drug-label-*.json` / `.zip` 100–200 MB) ataupun mengubah `drugs.json` / `obat_inferred.ttl` secara manual di PR kontribusi.
3. GitHub Actions CI otomatis memvalidasi setiap file di folder ini via `python data/scripts/merge_contributions.py --validate-only`.
4. Setelah PR di-merge ke `main`, pipeline `scripts/publish_to_web.py` (di laptop maupun otomatis di VPS via GitHub Actions) akan menggabungkan semua file `.jsonl` (deduplikasi otomatis berdasarkan `UNII`), membangun ulang XML/OWL/RDF Knowledge Graph, dan mengunggahnya ke Apache Jena Fuseki sehingga langsung live di web MediFinder.

Lihat panduan lengkapnya di [docs/TUTORIAL_PECAH_TUGAS_FDA.md](../../docs/TUTORIAL_PECAH_TUGAS_FDA.md).
