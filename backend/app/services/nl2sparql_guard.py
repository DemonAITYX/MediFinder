from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from rdflib import Graph, Namespace, URIRef
from rdflib.namespace import DC, DCTERMS, OWL, PROV, RDF, RDFS, SKOS, XSD
from rdflib.paths import Path as RdfPath
from rdflib.plugins.sparql import prepareQuery
from rdflib.plugins.sparql.parserutils import CompValue

OBAT = Namespace("http://medifinder.org/ontology/obat#")
DATA = Namespace("http://medifinder.org/resource/obat/")
SCHEMA = Namespace("https://schema.org/")

STANDARD_VOCAB_IRIS: set[URIRef] = {
    RDF.type,
    RDFS.label,
    RDFS.subClassOf,
    RDFS.seeAlso,
    RDFS.comment,
    OWL.sameAs,
    SKOS.Concept,
    SKOS.ConceptScheme,
    SKOS.prefLabel,
    SKOS.altLabel,
    SKOS.broader,
    SKOS.narrower,
    SKOS.inScheme,
    SKOS.topConceptOf,
    SKOS.hasTopConcept,
    SKOS.exactMatch,
    DC.title,
    DC.creator,
    DC.subject,
    DC.description,
    DC.publisher,
    DC.source,
    DC.date,
    DC.language,
    DC.type,
    DC.format,
    DC.identifier,
    DC.rights,
    DCTERMS.title,
    DCTERMS.created,
    DCTERMS.modified,
    DCTERMS.identifier,
    DCTERMS.license,
    PROV.wasDerivedFrom,
    SCHEMA.Drug,
    SCHEMA.Substance,
    SCHEMA.description,
    XSD.string,
    XSD.integer,
    XSD.boolean,
    XSD.decimal,
    XSD.float,
    XSD.double,
    XSD.date,
}

NL2SPARQL_PROMPT_TEMPLATE = """Anda adalah generator SPARQL 1.1 untuk MediFinder Knowledge Graph (DrugBank Indonesia).
TUGAS: Terjemahkan pertanyaan pengguna ke SATU query SPARQL 1.1 SELECT yang valid terhadap skema di bawah ini.

ATURAN KETAT:
1. HANYA gunakan prefix, class, dan property yang tertulis pada SKEMA ONTOLOGI di bawah. Jangan pernah mengarang IRI baru.
2. HANYA hasilkan query `SELECT` (DILARANG INSERT/DELETE/DROP/CONSTRUCT/ASK/DESCRIBE).
3. WAJIB sertakan `LIMIT` pada query terluar dengan nilai maksimal 25 (`LIMIT 25`).
4. Gunakan `OPTIONAL` untuk properti yang mungkin tidak dimiliki semua obat (misalnya `obat:hargaHET`, `obat:skorKeamananEmpiris`).
5. Untuk filter grup terapi/kelas besar (Antibiotik, Kardiovaskular, Saluran Napas, dll.), gunakan Property Path `obat:termasukKelasTerapi/skos:broader*` terhadap IRI Top Concept yang tersedia.
6. Untuk pencarian teks kasus-insensitif gunakan `FILTER(CONTAINS(LCASE(STR(?var)), LCASE("...")))`.
7. Jika pertanyaan meminta harga murah / HET / katalog Indonesia, prioritaskan `?obat obat:sumberKatalog "IONI-ID"` atau filter `BOUND(?het)`.
8. Kembalikan HANYA blok kode SPARQL mentah tanpa penjelasan tambahan.

PREFIX STANDAR:
PREFIX rdf:    <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs:   <http://www.w3.org/2000/01/rdf-schema#>
PREFIX owl:    <http://www.w3.org/2002/07/owl#>
PREFIX skos:   <http://www.w3.org/2004/02/skos/core#>
PREFIX dc:     <http://purl.org/dc/elements/1.1/>
PREFIX dct:    <http://purl.org/dc/terms/>
PREFIX prov:   <http://www.w3.org/ns/prov#>
PREFIX schema: <https://schema.org/>
PREFIX obat:   <http://medifinder.org/ontology/obat#>
PREFIX data:   <http://medifinder.org/resource/obat/>

SKEMA ONTOLOGI (SEMANTIC LAYER):
__SCHEMA__

PERTANYAAN PENGGUNA:
__QUESTION__

SPARQL 1.1 SELECT:
"""


def resolve_project_file(relative_path: str) -> Path | None:
    """Mencari file proyek baik saat berjalan di lokal (repo root) maupun di dalam container Docker (/app)."""
    here = Path(__file__).resolve()
    candidates = [
        here.parents[3] / relative_path,  # repo root: d:/MediFinder/MediFinder/<rel>
        here.parents[2] / relative_path,  # /app/<rel> di Docker
        Path.cwd() / relative_path,
        Path("/app") / relative_path,
    ]
    for path in candidates:
        if path.exists():
            return path
    return None


@dataclass
class SemanticLayer:
    """Representasi Semantic Layer yang diekstrak langsung dari obat_schema.owl (Pertemuan 13)."""

    classes: list[tuple[str, str]] = field(default_factory=list)
    object_properties: list[tuple[str, str, str]] = field(default_factory=list)
    datatype_properties: list[tuple[str, str, str]] = field(default_factory=list)
    top_concepts: list[tuple[str, str]] = field(default_factory=list)
    disease_synonyms: list[str] = field(default_factory=list)
    kosakata: set[URIRef] = field(default_factory=set)
    summary_text: str = ""


def _compact_iri(uri: URIRef) -> str:
    s = str(uri)
    replacements = [
        ("http://medifinder.org/ontology/obat#", "obat:"),
        ("http://medifinder.org/resource/obat/", "data:"),
        ("https://schema.org/", "schema:"),
        ("http://www.w3.org/2004/02/skos/core#", "skos:"),
        ("http://purl.org/dc/elements/1.1/", "dc:"),
        ("http://purl.org/dc/terms/", "dct:"),
        ("http://www.w3.org/ns/prov#", "prov:"),
        ("http://www.w3.org/2001/XMLSchema#", "xsd:"),
    ]
    for ns, pfx in replacements:
        if s.startswith(ns):
            return pfx + s[len(ns):]
    return s


@lru_cache(maxsize=1)
def load_semantic_layer(schema_path_override: str | None = None) -> SemanticLayer:
    """Membaca obat_schema.owl untuk menyusun Semantic Layer & whitelist KOSAKATA (Pertemuan 13)."""
    layer = SemanticLayer(kosakata=set(STANDARD_VOCAB_IRIS))

    schema_path = (
        Path(schema_path_override)
        if schema_path_override
        else resolve_project_file("ontology/obat_schema.owl")
    )
    if schema_path is None or not schema_path.exists():
        # Fallback aman jika file skema belum termount pada test terisolasi
        fallback_obat = [
            "Obat", "ZatAktif", "Penyakit", "EfekSamping", "KelasTerapi",
            "KodeATC", "KelasFarmakologi", "KelasEPC", "MekanismeKerja",
            "EfekFisiologis", "StrukturKimia", "KomposisiZat", "InteraksiObat",
            "InteraksiMakanan", "PolaPolifarmasi", "ProfilEfekSamping",
            "ProfilEfekSampingDemografis", "mengandungZatAktif", "mengobatiPenyakit",
            "memilikiIndikasi", "diobatiOleh", "memilikiEfekSamping",
            "termasukKelasTerapi", "berinteraksiDengan", "memilikiEfekSamaDengan",
            "memilikiKomposisi", "merujukZatAktif", "memilikiKodeATC",
            "memilikiKelasATC", "memilikiKelasFarmakologi", "tergolongFarmakologi",
            "melibatkanZat", "memilikiInteraksiMakanan", "memilikiProfilEfekSamping",
            "merujukEfekSamping", "sumberKatalog", "namaDagang", "mekanismeKerjaID",
            "golonganObat", "bentukSediaan", "kemasan", "hargaHET", "wajibResep",
            "dosisDewasa", "dosisAnak", "dosisMaksimalHarian", "rutePemberian",
            "efekSamping", "efekSampingSekunder", "catatanInteraksi",
            "tingkatKeparahan", "deskripsiInteraksi", "kodeATC", "levelATC",
            "kodeUNII", "kodeRxCUI", "nomorCAS", "drugbankId", "bioavailabilitas",
            "waktuParuhEliminasi", "skorKeamananEmpiris", "jumlahLaporanFAERS",
            "jumlahKasusSerius", "jumlahKasusFatal", "jumlahKasusRawatInap",
            "kelompokUsia", "jenisKelamin", "totalLaporanStrata",
            "polaPeranObat", "jumlahLaporanPolifarmasi", "reaksiTerkait",
        ]
        for name in fallback_obat:
            layer.kosakata.add(OBAT[name])
        layer.summary_text = "Classes: obat:Obat (schema:Drug), obat:ZatAktif, obat:Penyakit, obat:KelasTerapi, obat:InteraksiObat"
        return layer

    g = Graph()
    g.parse(str(schema_path), format="turtle")

    for cls in sorted(set(g.subjects(RDF.type, OWL.Class)), key=str):
        if isinstance(cls, URIRef):
            layer.kosakata.add(cls)
            lbl = next((str(o) for o in g.objects(cls, RDFS.label)), "")
            layer.classes.append((_compact_iri(cls), lbl))

    for prop in sorted(set(g.subjects(RDF.type, OWL.ObjectProperty)), key=str):
        if isinstance(prop, URIRef):
            layer.kosakata.add(prop)
            dom = next((_compact_iri(o) for o in g.objects(prop, RDFS.domain) if isinstance(o, URIRef)), "*")
            rng = next((_compact_iri(o) for o in g.objects(prop, RDFS.range) if isinstance(o, URIRef)), "*")
            layer.object_properties.append((_compact_iri(prop), dom, rng))

    for prop in sorted(set(g.subjects(RDF.type, OWL.DatatypeProperty)), key=str):
        if isinstance(prop, URIRef):
            layer.kosakata.add(prop)
            dom = next((_compact_iri(o) for o in g.objects(prop, RDFS.domain) if isinstance(o, URIRef)), "*")
            rng = next((_compact_iri(o) for o in g.objects(prop, RDFS.range) if isinstance(o, URIRef)), "xsd:string")
            layer.datatype_properties.append((_compact_iri(prop), dom, rng))

    for tc in sorted(set(g.subjects(SKOS.topConceptOf, DATA.SkemaTaksonomiMediFinder)), key=str):
        if isinstance(tc, URIRef):
            layer.kosakata.add(tc)
            lbl = next((str(o) for o in g.objects(tc, SKOS.prefLabel)), _compact_iri(tc))
            layer.top_concepts.append((_compact_iri(tc), lbl))

    # Ekstrak seluruh sinonim awam penyakit (skos:altLabel & skos:prefLabel) untuk NLP Entity Extraction
    synonyms: set[str] = set()
    for subj in g.subjects(RDF.type, OBAT.Penyakit):
        for lbl in list(g.objects(subj, SKOS.altLabel)) + list(g.objects(subj, SKOS.prefLabel)):
            text = str(lbl).strip().lower()
            if len(text) >= 3:
                synonyms.add(text)
    # Urutkan frasa panjang terlebih dahulu agar multi-word match lebih prioritas
    layer.disease_synonyms = sorted(synonyms, key=lambda x: (-len(x), x))

    lines = [
        "CLASSES:",
        *[f"  - {c}" + (f" ({lbl})" if lbl else "") for c, lbl in layer.classes],
        "\nOBJECT PROPERTIES (domain -> range):",
        *[f"  - {p}: {d} -> {r}" for p, d, r in layer.object_properties],
        "\nDATATYPE PROPERTIES (domain -> datatype):",
        *[f"  - {p}: {d} -> {r}" for p, d, r in layer.datatype_properties],
        "\nSKOS TOP CONCEPTS (gunakan dengan obat:termasukKelasTerapi/skos:broader*):",
        *[f"  - {tc} ({lbl})" for tc, lbl in layer.top_concepts],
    ]
    layer.summary_text = "\n".join(lines)
    return layer


def build_nl2sparql_prompt(question: str, semantic_layer_text: str) -> str:
    """Menyusun prompt NL2SPARQL dengan .replace() (bukan .format()) agar kurung kurawal SPARQL aman (P13)."""
    return (
        NL2SPARQL_PROMPT_TEMPLATE
        .replace("__SCHEMA__", semantic_layer_text)
        .replace("__QUESTION__", question.strip())
    )


def strip_sparql_fences(raw_text: str) -> str:
    """Membersihkan <think>, markdown code fence (meski ada prosa pengantar/penutup), dan teks pengantar sebelum PREFIX/SELECT."""
    import re

    text = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<think>.*$", "", text, flags=re.DOTALL | re.IGNORECASE).strip()

    fenced = re.search(r"```(?:sparql)?\s*\r?\n(.*?)\r?\n?```", text, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        text = fenced.group(1).strip()
    elif text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()

    # Jika masih ada narasi pengantar sebelum PREFIX/SELECT, potong mulai dari PREFIX/SELECT pertama
    m = re.search(r"(?im)^\s*(PREFIX|SELECT|ASK|CONSTRUCT|DESCRIBE|DELETE|INSERT)\b", text)
    if m and m.start() > 0:
        text = text[m.start():].strip()
    # Bersihkan sisa pagar penutup markdown jika ada
    text = re.sub(r"\s*```+\s*$", "", text).strip()
    return text


def _extract_uris_from_path(path_obj: Any, out: set[URIRef]) -> None:
    if isinstance(path_obj, URIRef):
        out.add(path_obj)
    elif isinstance(path_obj, RdfPath):
        for attr in ("path", "arg"):
            val = getattr(path_obj, attr, None)
            if val is not None:
                _extract_uris_from_path(val, out)
        for attr in ("args", "paths"):
            vals = getattr(path_obj, attr, None)
            if vals:
                for item in vals:
                    _extract_uris_from_path(item, out)


def _inspect_algebra(
    node: Any,
    predicates: set[URIRef],
    vocab_refs: set[URIRef],
    slices: list[int | None],
    forbidden_nodes: set[str],
) -> None:
    """Menelusuri pohon aljabar rdflib.plugins.sparql untuk mengekstrak Slice (LIMIT), IRI, dan pola terlarang (SERVICE/DatasetClause)."""
    if isinstance(node, URIRef):
        vocab_refs.add(node)
        return

    if isinstance(node, RdfPath):
        _extract_uris_from_path(node, predicates)
        return

    if isinstance(node, CompValue):
        if node.name in ("ServiceGraphPattern", "DatasetClause"):
            forbidden_nodes.add(node.name)
        if node.name == "Slice":
            length = node.get("length")
            slices.append(int(length) if length is not None else None)
        elif node.name == "BGP":
            for s, p, o in node.get("triples") or []:
                if isinstance(p, URIRef):
                    predicates.add(p)
                elif isinstance(p, RdfPath):
                    _extract_uris_from_path(p, predicates)
                if isinstance(s, URIRef):
                    vocab_refs.add(s)
                if isinstance(o, URIRef):
                    vocab_refs.add(o)
        elif node.name == "Path":
            s = node.get("subject")
            p = node.get("path")
            o = node.get("object")
            if isinstance(s, URIRef):
                vocab_refs.add(s)
            if p is not None:
                _extract_uris_from_path(p, predicates)
            if isinstance(o, URIRef):
                vocab_refs.add(o)

        for key, val in node.items():
            if key in ("triples",):
                continue
            _inspect_algebra(val, predicates, vocab_refs, slices, forbidden_nodes)
        return

    if isinstance(node, (list, tuple, set)):
        for item in node:
            _inspect_algebra(item, predicates, vocab_refs, slices, forbidden_nodes)
    elif isinstance(node, dict):
        for val in node.values():
            _inspect_algebra(val, predicates, vocab_refs, slices, forbidden_nodes)


def validate_sparql_guard(
    query: str,
    kosakata: set[URIRef] | None = None,
    max_limit: int = 50,
) -> tuple[bool, str]:
    """Guard SPARQL berbasis rdflib.plugins.sparql.prepareQuery (Pertemuan 13 Slide 25-27).

    Memverifikasi 5 aturan keamanan wajib:
      1. Sintaks SPARQL 1.1 valid (tidak mengandung UPDATE/DELETE/INSERT/DROP).
      2. Hanya SelectQuery (read-only).
      3. Melarang federated SERVICE dan FROM/FROM NAMED (anti SSRF / dataset override).
      4. Wajib memiliki LIMIT eksplisit pada query terluar dengan nilai 1 <= LIMIT <= max_limit.
      5. Seluruh predikat dan IRI skema/kosakata terdapat pada whitelist ontologi (anti halusinasi IRI).
    """
    cleaned = strip_sparql_fences(query)
    if not cleaned:
        return False, "Query SPARQL kosong."

    allowed = kosakata if kosakata is not None else load_semantic_layer().kosakata

    try:
        pq = prepareQuery(cleaned)
    except Exception as exc:
        return False, f"Sintaks SPARQL tidak valid atau operasi mutasi ditolak: {exc}"

    alg = pq.algebra
    if getattr(alg, "name", None) != "SelectQuery":
        return False, f"Hanya query SELECT yang diizinkan (ditemukan: {getattr(alg, 'name', 'unknown')})."

    if alg.get("datasetClause"):
        return False, "Klausa FROM/FROM NAMED tidak diizinkan pada NL2SPARQL."

    predicates: set[URIRef] = set()
    vocab_refs: set[URIRef] = set()
    slices: list[int | None] = []
    forbidden_nodes: set[str] = set()
    _inspect_algebra(alg, predicates, vocab_refs, slices, forbidden_nodes)

    if forbidden_nodes:
        return False, f"Operasi SPARQL terlarang terdeteksi: {', '.join(sorted(forbidden_nodes))}."

    # Wajib memiliki LIMIT pada query terluar (jangan menerima LIMIT yang hanya berada di dalam subquery)
    outer_p = alg.get("p") if isinstance(alg, CompValue) else None
    outer_limit: int | None = None
    if isinstance(outer_p, CompValue) and outer_p.name == "Slice":
        raw_len = outer_p.get("length")
        outer_limit = int(raw_len) if raw_len is not None else None

    if outer_limit is None or outer_limit <= 0:
        return False, "Query terluar wajib menyertakan klausa LIMIT positif."
    if outer_limit > max_limit:
        return False, f"Nilai LIMIT ({outer_limit}) melebihi batas aman maksimal ({max_limit})."

    # Cek seluruh predikat wajib berada di KOSAKATA ontologi
    for pred in sorted(predicates, key=str):
        if pred not in allowed:
            return False, f"Predikat tidak ada di kosakata ontologi: {pred}"

    # Cek seluruh IRI non-resource (class, datatype, vocab) wajib berada di KOSAKATA
    data_prefix = str(DATA)
    for ref in sorted(vocab_refs, key=str):
        ref_str = str(ref)
        if ref_str.startswith(data_prefix):
            # Resource instance di namespace data: diizinkan sebagai subjek/objek
            continue
        if ref not in allowed:
            return False, f"IRI tidak dikenali dalam kosakata ontologi: {ref}"

    return True, "OK"
