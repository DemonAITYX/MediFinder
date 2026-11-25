---
name: pemodelan-ontologi-obat
description: Panduan standar pemodelan ontologi OWL 2 RL, taksonomi SKOS, sintaks Turtle, dan reasoning owlrl untuk proyek Website Semantik Obat (MediFinder).
---

# Standar Pemodelan Ontologi Obat (OWL 2 RL & SKOS)

Dokumen ini adalah panduan wajib bagi pengembang dan AI agent yang membangun skema ontologi, taksonomi, dan pipeline reasoning pada proyek **Website Semantik Obat (MediFinder)**.

---

## Aturan Git Wajib (PR Governance)

- **Tim Proyek**: `@DemonAITYX` (Project Manager), `@byuubub`, `@vshndrr`, `@albariqitarigan`, `@yopalll`.
- **Atribusi Author Commit Wajib**: `--author="vshndrr <234542813+vshndrr@users.noreply.github.com>"` (atau gunakan `git c "pesan commit"`).
- **DILARANG** keras melakukan `git push` atau `git merge` ke branch `main`.
- Setiap pengerjaan tugas **wajib** dilakukan di branch baru (`feat/<nama-fitur>`), **diverifikasi agar tidak ada error** (parsing RDF/Turtle dan reasoning `owlrl` lulus), lalu **langsung di-commit, di-push ke `origin`, dan dibuatkan Pull Request ke `main`** agar Project Manager (`@DemonAITYX`) bisa langsung melakukan merge di GitHub.

---

## 1. Standar Ontologi & Prefix Wajib

- Gunakan profil **OWL 2 RL** (kompatibel penuh dengan **Protégé**) dan taksonomi **SKOS** dalam sintaks **Turtle** (`.owl` / `.ttl`).
- Deklarasikan seluruh prefix wajib berikut:

```turtle
@prefix obat:   <http://medifinder.org/ontology/obat#> .
@prefix data:   <http://medifinder.org/resource/obat/> .
@prefix owl:    <http://www.w3.org/2002/07/owl#> .
@prefix rdf:    <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix rdfs:   <http://www.w3.org/2000/01/rdf-schema#> .
@prefix xsd:    <http://www.w3.org/2001/XMLSchema#> .
@prefix skos:   <http://www.w3.org/2004/02/skos/core#> .
@prefix dc:     <http://purl.org/dc/elements/1.1/> .
@prefix schema: <https://schema.org/> .
```

---

## 2. Class & Object Properties Utama

### Class Utama
- `obat:Obat` (`rdfs:subClassOf schema:Drug`)
- `obat:ZatAktif` (`rdfs:subClassOf schema:Substance`)
- `obat:Penyakit`
- `obat:EfekSamping`
- `obat:KelasTerapi` (`rdfs:subClassOf skos:Concept`)

### Object Properties
- `obat:mengandungZatAktif`
- `obat:mengobatiPenyakit` (`owl:inverseOf obat:diobatiOleh`)
- `obat:memilikiEfekSamping`
- `obat:termasukKelasTerapi`
- `obat:berinteraksiDengan` (`a owl:SymmetricProperty`)
- `obat:memilikiEfekSamaDengan` (`a owl:SymmetricProperty, owl:TransitiveProperty`)

---

## 3. Sinonim Penyakit & Pipeline Reasoning

- Wajib menggunakan `skos:altLabel` pada entitas `obat:Penyakit` untuk menyimpan sinonim atau istilah awam penyakit (contoh: `"Demam"` dengan `skos:altLabel "Panas Tinggi"@id`).
- Wajib menjalankan reasoning menggunakan library Python `owlrl`:
  ```python
  owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(graph)
  ```
- Hasil inferensi wajib disimpan ke `ontology/obat_inferred.ttl` sebelum diunggah ke Apache Jena Fuseki.
