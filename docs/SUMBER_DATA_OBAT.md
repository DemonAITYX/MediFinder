# Katalog Sumber Data Obat Terbuka — MediFinder

Dokumen ini merangkum 15 sumber data farmakologi terbuka yang terhubung ke sistem ekstraksi 24/7 (`scripts/vps_ingestor_daemon.py` & `data/scripts/source_adapters.py`) dan tersedia langsung di Dashboard Admin MediFinder (`/admin` dan `ops.medifinder.cloud`).

## Ringkasan Celah Katalog Saat Ini (Baseline 3.493 Obat)

- **Total entri obat:** 3.493 (`100` Tier-1 `IONI-ID` + `3.393` Tier-2 `FDA-SPL-ID`)
- **Total relasi interaksi obat:** 4.566 (2.884 obat memiliki interaksi; rata-rata ~1,3 interaksi/obat)
- **Total efek samping tercatat:** 7.254 (rata-rata ~2,08 efek samping/obat)
- **Total entri zat aktif:** 4.726
- **Celah utama yang ditargetkan untuk pengayaan otomatis:**
  - **48,4%** (1.690 obat) belum memiliki kode hierarki **WHO ATC**
  - **60,9%** (2.128 obat) belum memiliki **DrugBank ID**
  - **72,6%** (2.535 obat) belum memiliki **skor keamanan empiris FAERS**

---

## 1. Sumber Penambah Jumlah Obat & Bahan Aktif (`new_drugs` & `active_ingredients`)

| # | Sumber | Akses / Endpoint | Format | Kontribusi Utama |
| :-: | :--- | :--- | :---: | :--- |
| 1 | **OpenFDA Drug Label SPL** | `https://api.fda.gov/download.json` | JSON / ZIP | 14 partisi bulk resmi FDA untuk obat tunggal dan kombinasi Rx/OTC. |
| 2 | **OpenFDA Drug Label API** | `https://api.fda.gov/drug/label.json` | JSON REST | Query langsung obat baru per kelas farmakologi/rute tanpa mengunduh arsip besar. |
| 3 | **OpenFDA NDC Directory** | `https://api.fda.gov/drug/ndc.json` | JSON REST | Mengisi **kekuatan bahan aktif eksak** (`500 mg/1`, `10 mg/mL`), bentuk sediaan, & EPC/MoA. |
| 4 | **NIH DailyMed REST v2** | `https://dailymed.nlm.nih.gov/dailymed/services/v2/spls.json` | JSON / XML | Update label harian resmi terbaru dari US NLM/NIH. |
| 5 | **NIH RxNorm & RxClass** | `https://rxnav.nlm.nih.gov/REST/` | JSON REST | Normalisasi `RxCUI` dan penutupan celah kode **WHO ATC** pada obat eksisting. |
| 6 | **FDA GSRS Substances** | `https://gsrs.ncats.nih.gov/api/v1/substances` | JSON REST | Sinonim INN/USAN zat aktif berbasis UNII, nomor CAS, & PubChem CID. |
| 7 | **EMA Medicines Open Data** | `https://www.ema.europa.eu/en/documents/report/medicines-output-medicines_json-report_en.json` | JSON | Obat berizin resmi Eropa (non-US FDA) lengkap kode ATC dan indikasi. |
| 8 | **WHO eEML & IONI/FORNAS** | `https://list.essentialmeds.org/` + Upload JSON/CSV | JSON / CSV | Perluasan obat esensial Indonesia (Tier-1 `IONI-ID`) melalui upload terstruktur di Dashboard. |

## 2. Sumber Pengaya Relasi Interaksi & Target Farmakologi (`interactions`)

| # | Sumber | Akses / Endpoint | Format | Kontribusi Utama |
| :-: | :--- | :--- | :---: | :--- |
| 9 | **DDInter 2.0** | `https://ddinter2.scbdd.com/download/` | CSV | 236.000+ pasangan interaksi obat-obat dengan keparahan (`Major`/`Moderate`/`Minor`). |
| 10 | **EMBL-EBI ChEMBL API** | `https://www.ebi.ac.uk/chembl/api/data/molecule.json` | JSON REST | Mekanisme kerja target molekuler/reseptor, ChEMBL ID, & indikasi. |
| 11 | **Wikidata Biomedical SPARQL** | `https://query.wikidata.org/sparql` | SPARQL JSON | Penutupan celah DrugBank ID, CAS, DBpedia URI, ATC, & interaksi `P769`. |
| 12 | **OpenTargets GraphQL** | `https://api.platform.opentargets.org/api/v4/graphql` | GraphQL | Peringatan penarikan obat (`drugWarnings`), mekanisme aksi, dan indikasi. |

## 3. Sumber Pengaya Efek Samping & Farmakovigilans (`side_effects`)

| # | Sumber | Akses / Endpoint | Format | Kontribusi Utama |
| :-: | :--- | :--- | :---: | :--- |
| 13 | **OnSIDES** | `https://github.com/tatonetti-lab/onsides/releases` | CSV / TSV | Efek samping bersih berstandar **MedDRA** hasil ekstraksi label resmi FDA. |
| 14 | **SIDER 4.1** | `http://sideeffects.embl.de/download/` | TSV / GZ | Pasangan obat–efek samping MedDRA lengkap dengan persentase frekuensi klinis. |
| 15 | **OpenFDA FAERS + PubChem** | `https://api.fda.gov/drug/event.json` & `https://pubchem.ncbi.nlm.nih.gov/rest/pug/` | JSON REST | Menutup celah 72,6% profil keamanan empiris FAERS, reaksi fatal/serius, & interaksi makanan. |

---

## Cara Penggunaan

1. **Otomatis 24/7 (Default):** Daemon `medifinder-ingestor` otomatis menjadwalkan sumber REST terbuka secara bergiliran (`rxnav_atc_enrich` -> `wikidata_biomed` -> `openfda_ndc_enrich` -> `openfda_partition` -> `openfda_combo` -> `chembl_mechanisms` -> `openfda_faers_multi` -> `ema_medicines` -> `dailymed_spl`).
2. **Manual 1-Klik / Upload JSON di Dashboard:** Buka tab **Katalog 15 Sumber** untuk antrekan sumber API, atau buka tab **Input JSON & Sumber** untuk mengunggah file `.json`, `.jsonl`, `.json.zip`, `.csv` (termasuk ekspor CSV dari DDInter / OnSIDES / SIDER) maupun menempelkan JSON obat bebas yang akan dinormalisasi otomatis oleh API AI.
