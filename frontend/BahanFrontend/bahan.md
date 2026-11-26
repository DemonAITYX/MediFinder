# Spesifikasi Fungsional & Frontend: MediFinder

**Deskripsi Sistem:** Portal Pengetahuan Obat Semantik & Farmakovigilans berbasis Knowledge Graph (OWL 2 RL, SKOS, dan SPARQL 1.1) yang mengintegrasikan berbagai basis data medis, regulasi, dan laporan keamanan untuk pencarian informasi obat, penelusuran monograf klinis (`DrugCard`), analisis efek samping, pemeriksaan interaksi multi-obat, serta asisten rekomendasi obat interaktif.

---

## 1. Integrasi Sumber Data & Ontologi

Sistem menggabungkan, menstandarisasi, dan menautkan data dari berbagai sumber medis serta regulasi:

- **Monograf Lokal Indonesia:** IONI BPOM dan Farmaplus Kemenkes (golongan obat, bentuk sediaan, kemasan, status resep, dan estimasi HET).
- **Standar Internasional & Label Obat:** Skema DrugBank (XSD) dan OpenFDA Drug Label / SPL (DailyMed).
- **Data Farmakovigilans:** Laporan keamanan OpenFDA FAERS (*FDA Adverse Event Reporting System*), termasuk agregasi demografis pasien dan sinyal polifarmasi dunia nyata.
- **Standar Terminologi & Linked Open Data (LOD):** MedDRA (*Medical Dictionary for Regulatory Activities*), hierarki kode WHO ATC (5-level SKOS), FDA UNII, RxCUI, Nomor CAS, serta tautan referensi eksternal ke **Wikidata**, **DBpedia**, **DrugBank**, dan **DailyMed SPL**.

---

## 2. Modul 1: Katalog Obat (IONI + OpenFDA)

Modul utama untuk mencari, menyaring, mengurutkan, dan menelusuri basis data obat terindeks (katalog lokal Indonesia + OpenFDA Global).

### A. Parameter Pencarian & Penyaringan (Filter)

- **Pencarian Multikriteria (Teks Bebas):** Mendukung pencarian berdasarkan Nama Obat, Nama Merek, kode UNII (*Unique Ingredient Identifier*), kode ATC (*Anatomical Therapeutic Chemical*), maupun Mekanisme Kerja Obat / *Mechanism of Action* (MoA).
- **Pencarian Berdasarkan Indikasi / Keluhan:** Menyaring obat berdasarkan gejala atau kondisi klinis yang ditangani (contoh: Demam, Hipertensi, GERD).
- **Pintasan Indikasi Populer:** Menyediakan filter cepat satu klik untuk kondisi medis umum, meliputi *Demam*, *Hipertensi*, *Diabetes Melitus Tipe 2*, *Rinitis Alergi*, *GERD*, dan *Nyeri Sendi*.
- **Filter Prefix Kode ATC:** Mendukung penyaringan berdasarkan cabang hierarki WHO ATC (misalnya `ATC: M01A*`) yang dapat dipicu langsung dari halaman detail obat.
- **Filter Sumber Katalog:** Memilih cakupan basis data: *Semua (IONI + OpenFDA)*, *Katalog Indonesia (IONI-ID)*, atau *OpenFDA Global*.
- **Filter Golongan Obat:** Menyaring hasil berdasarkan klasifikasi regulasi obat: *Semua Golongan*, *Obat Bebas*, *Obat Bebas Terbatas*, *Obat Keras*, *Obat Keras (FDA Rx)*, dan *Obat Bebas (FDA OTC)*.
- **Pengurutan Hasil (Sorting):** Mengatur urutan data berdasarkan *Prioritas Katalog ID*, *Skor Keamanan Empiris (Tertinggi)*, *Laporan FAERS Terbanyak*, atau *Nama A-Z*.
- **Kontrol Eksekusi Pencarian:**
  - **Cari Obat:** Menjalankan kueri pencarian ke backend SPARQL sesuai parameter yang dipilih.
  - **Reset:** Menghapus seluruh input/filter dan mengembalikan daftar ke kondisi awal.

### B. Manajemen Tampilan Hasil

- **Informasi Indeks & Paginasi Server-Side:** Menampilkan total obat terindeks, rentang data yang sedang dimuat, nomor halaman aktif, serta navigasi halaman (*Sebelumnya*, nomor halaman dengan elipsis, *Berikutnya*).
- **Pengaturan Batas Data per Halaman:** Menentukan jumlah entitas obat per halaman (`24`, `36`, atau `72` / halaman; default `36`).
- **Opsi Mode Penyajian Data:** Mengalihkan format tampilan hasil antara mode **Kartu** dan mode **Tabel**.

### C. Struktur Atribut Entitas Obat

Setiap entitas hasil pencarian memuat informasi fungsional berikut:

- **Klasifikasi Golongan Obat:** Status regulasi edar beserta indikator warna golongan (Obat Bebas, Obat Bebas Terbatas, Obat Keras, atau sumber FDA Rx/OTC).
- **Skor Keamanan FAERS:** Indikator numerik tingkat keamanan empiris berdasarkan laporan farmakovigilans (skala `/100`).
- **Identitas & Kelas Farmakologi:** Nama zat aktif/generik atau kombinasi zat aktif beserta kategori kelas terapi / *Established Pharmacologic Class* (EPC).
- **Kode Identifikasi Standar:** Menampilkan kode ATC dan kode UNII.
- **Daftar Indikasi Klinis:** Ringkasan hingga 3 indikasi utama yang ditangani pada tampilan kartu.
- **Estimasi Harga (HET) / Jumlah Laporan FAERS:** Menampilkan perkiraan Harga Eceran Tertinggi (HET) dalam mata uang Rupiah (IDR) untuk katalog lokal Indonesia, atau fallback jumlah laporan FAERS bagi sediaan OpenFDA tanpa data HET.
- **Akses Monograf Lengkap (`Buka DrugCard`):** Navigasi untuk membuka halaman detail monograf obat.

---

## 3. Modul 2: Cari Pemicu Efek Samping (FAERS MedDRA)

Modul penelusuran balik (*reverse lookup*) farmakovigilans untuk mengidentifikasi obat-obatan yang dilaporkan memicu efek samping tertentu berdasarkan keluhan dan demografi pasien.

### A. Parameter Pencarian & Filter Demografi

- **Input Keluhan / Efek Samping (MedDRA / ID):** Mendukung pencarian menggunakan istilah standar MedDRA (Bahasa Inggris) maupun sinonim Bahasa Indonesia (contoh: *Mual*, *Susah Tidur*, *Pusing*, *Ruam Kulit*).
- **Filter Kelompok Usia:** Menyaring data laporan berdasarkan kelompok usia pasien: *Semua Usia*, *Anak (<18 thn)*, *Dewasa (18-59 thn)*, dan *Lansia (>=60 thn)*.
- **Filter Jenis Kelamin:** Menyaring data laporan berdasarkan jenis kelamin pasien: *Semua*, *Laki-laki*, dan *Perempuan*.
- **Pintasan Keluhan Populer:** Pilihan cepat satu klik meliputi *Nausea*, *Insomnia*, *Headache*, *Dizziness*, *Diarrhoea*, *Rash*, *Fatigue*, dan *Hypoglycaemia*.
- **Eksekusi Pencarian (`Cari Pemicu`):** Memproses kueri untuk menampilkan daftar obat terlapor yang relevan.

### B. Struktur Output Daftar Obat Terlapor

Hasil penelusuran disajikan dalam tabel terstruktur dengan kolom:

- **Obat Terlapor:** Nama obat (dapat diklik langsung untuk membuka `DrugCard`) beserta label strata demografi jika filter aktif.
- **Istilah MedDRA:** Standarisasi istilah efek samping dalam Bahasa Inggris beserta padanan Bahasa Indonesia (contoh: `Nausea (Mual)`).
- **Laporan FAERS:** Jumlah total kasus efek samping yang dilaporkan.
- **Statistik Kasus Serius / Fatal:** Rasio jumlah kasus serius dibanding kasus fatal.
- **Skor Keamanan:** Nilai indeks keamanan empiris obat pada skala `/100`.
- **Tautan Ontologi:** Referensi silang langsung menuju basis data eksternal **MedDRA** dan **Wikidata**.

---

## 4. Modul 3: Cek Interaksi & Polifarmasi

Modul analisis klinis (*DrugBank-style Interaction & Polypharmacy Checker*) untuk mengevaluasi keamanan kombinasi penggunaan beberapa obat secara bersamaan.

### A. Mekanisme Input & Manajemen Daftar Obat

- **Input Multi-Obat:** Pengguna dapat memasukkan nama obat atau ID obat (contoh: `furosemide`, `valsartan`, `omeprazole`). Secara default tersedia 2 contoh awal (`ibuprofen-400mg` dan `captopril-25mg`).
- **Manajemen Daftar Uji:** Tombol **Tambah Obat** untuk menambahkan obat sebagai *chip* ke daftar uji dan tombol hapus (`x`) untuk mengeluarkan obat dari daftar.
- **Eksekusi Analisis (`Cek Interaksi`):** Menjalankan pemeriksaan silang terhadap seluruh kombinasi obat (memerlukan minimal 2 obat).

### B. Pemrosesan & Output Analisis

- **Basis Analisis Relasi:** Pemeriksaan silang pada Knowledge Graph berdasarkan:
  1. Relasi interaksi klinis resmi dari **IONI BPOM**.
  2. Data interaksi **OpenFDA Drug Label (SPL)**.
  3. Sinyal risiko polifarmasi serius dari **OpenFDA FAERS**.
- **Hasil Pemeriksaan:** Menampilkan daftar temuan pasangan obat lengkap dengan tingkat keparahan (*severity*), sumber bukti/pola peran polifarmasi, deskripsi klinis, serta statistik *co-report*, rawat inap, kasus fatal, dan reaksi MedDRA terbanyak — atau konfirmasi jika tidak ditemukan catatan interaksi pada Knowledge Graph.

---

## 5. Modul 4: Asisten Obat (Asisten Rekomendasi Obat)

Modul bantuan interaktif berbasis percakapan (*conversational drawer*) bertenaga GraphRAG yang terhubung dengan Knowledge Graph, pemeriksa interaksi, dan data FAERS.

### A. Kapabilitas Fungsional Asisten

- **Rekomendasi Obat Berbasis Keluhan:** Memberikan opsi obat yang terverifikasi graf sesuai gejala pengguna.
- **Deteksi Interaksi Obat Rutin Otomatis:** Memeriksa potensi interaksi secara otomatis apabila pengguna menyertakan daftar obat rutin dalam pertanyaannya.
- **Analisis Efek Samping Spesifik Demografi:** Menjawab pertanyaan risiko efek samping berdasarkan kelompok usia/demografi tertentu.
- **Komparasi Profil Obat:** Membandingkan antar-obat berdasarkan indikasi, mekanisme kerja, atau profil keamanannya.

### B. Alur & Komponen Interaksi Pengguna

- **Aktivasi & Penutupan Sesi:** Dapat dibuka melalui tombol header (`Asisten Obat` / `Tutup Asisten`) maupun tombol mengambang di pojok kanan bawah (`Asisten Rekomendasi Obat`), dan ditutup kapan saja.
- **Input Pertanyaan (Prompt) & Pengiriman (`Kirim`):** Kolom masukan teks bebas dengan contoh skenario (*"Saya demam tapi minum Captopril, obat apa yang aman?"*) yang menjaga riwayat percakapan terakhir.
- **Struktur Output Interaktif:** Selain teks jawaban, asisten menampilkan blok khusus:
  - **Peringatan Interaksi (Hindari Kombinasi):** Daftar obat yang berisiko berinteraksi beserta alasannya.
  - **Opsi Obat Terverifikasi Graf:** Tombol pintas obat rekomendasi (termasuk penanda `(OTC)` untuk obat tanpa resep) yang dapat diklik langsung untuk membuka `DrugCard`.
  - **Obat yang Dirujuk:** Tautan cepat menuju `DrugCard` dari entitas obat yang dibahas.

---

## 6. Modul 5: Detail Monograf Obat (`DrugCard`)

Halaman profil klinis mendalam bergaya *DrugBank* untuk setiap entitas obat yang dipilih dari Katalog, Pencarian Efek Samping, Pemeriksa Interaksi, maupun Asisten Obat.

### A. Header Ringkasan `DrugCard`

Menampilkan kelas terapi, sumber katalog, golongan obat, status resep dokter (*Wajib Resep Dokter* / *Tanpa Resep Dokter*), nama obat, daftar merek dagang, **Skor Keamanan FAERS (`/100`)**, estimasi HET beserta kemasan, dan navigasi 4 tab monograf.

### B. Empat Tab Monograf Klinis

1. **Tab Ringkasan & Dosis:**
   - Deskripsi klinis dan daftar komposisi zat aktif.
   - Tabel informasi dosis (Dosis Dewasa, Dosis Anak, Dosis Maksimal Harian, Rute Pemberian).
   - Daftar indikasi penyakit interaktif (klik untuk kembali ke katalog dengan filter indikasi tersebut).
   - Daftar efek samping klinis monograf (primer dan sekunder).
2. **Tab Farmakologi, ATC & FDA Label:**
   - **Hierarki Klasifikasi WHO ATC (5-Level SKOS):** Tampilan berjenjang L1–L5 dengan tombol **Filter Kelas** (untuk L1–L4) guna menelusuri obat lain pada cabang ATC yang sama.
   - **Taksonomi Farmakologi Terstandar FDA:** Pengelompokan *Established Pharmacologic Class* (EPC), *Mechanism of Action* (MoA), *Physiologic Effect* (PE), dan *Chemical Structure* (CS).
   - **Monograf Resmi OpenFDA Drug Label (SPL):** Menampilkan Mekanisme Kerja, Farmakologi Klinis, Kontraindikasi, Peringatan Klinis, Ringkasan Interaksi Label FDA, dan tautan eksternal **DailyMed SPL**.
3. **Tab Interaksi & Polifarmasi:**
   - **Interaksi Obat Klinis (IONI BPOM & OpenFDA SPL):** Daftar pasangan interaksi dengan badge tingkat keparahan (`Kontraindikasi`, `Berat`, `Sedang`, `Ringan`), sumber data, deskripsi, dan tautan *Buka Monograf*.
   - **Interaksi Makanan & Minuman:** Catatan interaksi makanan sesuai standar DrugBank.
   - **Pola Polifarmasi Berisiko Dunia Nyata (FAERS):** Pasangan obat dengan laporan serius bersamaan (*co-report*, rawat inap, kasus fatal, dan reaksi MedDRA terbanyak).
4. **Tab Keamanan FAERS & Demografi:**
   - 5 kartu metrik ringkasan farmakovigilans (*Skor Keamanan*, *Laporan Suspect*, *Kasus Serius*, *Rawat Inap*, *Kasus Fatal*).
   - Tabel **Reaksi Efek Samping Terbanyak** lengkap dengan tautan ontologi **MedDRA** dan **Wikidata**.
   - Tabel **Profil Demografis Pasien** dengan filter interaktif (*Semua*, *Anak (<18)*, *Dewasa (18-59)*, *Lansia (>=60)*, *Laki-laki*, *Perempuan*).

### C. Panel Samping (Sidebar Kanan)

- **Identitas Global & Farmakokinetik:** Menampilkan Kode ATC, FDA UNII, RxCUI, Nomor CAS, Bioavailabilitas, Waktu Paruh, Sumber Data, serta tautan eksternal **DBpedia** dan **DrugBank**.
- **Relasi Knowledge Graph Multi-Dimensi:** 3 panel navigasi cepat ke obat terkait berdasarkan:
  1. *Obat dalam Cabang ATC Sama (SKOS)*
  2. *Obat dengan Mekanisme / Kelas FDA Sama*
  3. *Obat dengan Zat Aktif Sama*

---

## 7. Spesifikasi Non-Fungsional & Standar Frontend (`frontend-web-semantik`)

Mengacu pada standar pengembangan frontend di `.agent/skills/frontend-web-semantik/SKILL.md`:

- **Tech Stack:** React 18 + TypeScript, Vite, Tailwind CSS, dan ikon monokrom `lucide-react`.
- **Palet Warna Katalog Klinis Minimalis:**
  - Latar utama: `#FAFAFA`
  - Permukaan kartu/panel: `#FFFFFF` dengan border `1px solid #E2E8F0`
  - Teks utama: `#0F172A` | Teks sekunder: `#475569`
  - Warna aksen tunggal: `#0F766E` *(disertai warna semantik terukur untuk status peringatan klinis/golongan obat)*
- **Aturan Anti-AI UI (Terpenuhi):**
  - Tanpa emoji di seluruh teks, heading, tombol, badge, maupun label antarmuka.
  - Tanpa gradient warna (`bg-gradient-*`), tanpa bayangan tebal (`shadow-lg`/`xl`/`2xl`), tanpa glassmorphism (`backdrop-blur`), dan tanpa animasi transform hover (`hover:scale-*`, `hover:-translate-y-*`).
- **Interoperabilitas Semantik di Frontend:**
  - **JSON-LD `schema.org/Drug` (Terimplementasi):** Halaman detail obat (`DrugCard`) menyisipkan tag `<script id="medifinder-jsonld" type="application/ld+json">` valid sesuai kosakata `https://schema.org/Drug` secara dinamis ke `<head>` DOM.
  - **Catatan Panel Inspeksi RDF/SPARQL:** Standar awal `SKILL.md` mencantumkan panel inspeksi RDF/SPARQL (`sparql_query_used` dan preview/ekspor JSON-LD atau XML). Pada implementasi UI klinis saat ini (pasca commit `0677d9a`), panel kode teknis tersebut dinonaktifkan dari tampilan pengguna akhir demi menjaga pengalaman baca klinis yang bersih. Apabila diperlukan untuk demo/rubrik Web Semantik, panel inspeksi ini dapat ditambahkan kembali sebagai laci/accordion opsional (tersembunyi secara default).
