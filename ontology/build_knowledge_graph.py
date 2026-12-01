from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

try:
    import owlrl
except ImportError:  # pragma: no cover - fallback when only fast mode is used
    owlrl = None  # type: ignore[assignment]
from rdflib import BNode, Dataset, Graph, Literal, Namespace, URIRef
from rdflib.namespace import DC, DCTERMS, OWL, PROV, RDF, RDFS, SKOS, XSD

BASE_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = BASE_DIR / "data" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from atc_taxonomy import ATC_LABELS, decompose_atc_hierarchy, is_valid_atc_code
from meddra_links import get_meddra_metadata

DEFAULT_SCHEMA_PATH = BASE_DIR / "ontology" / "obat_schema.owl"
DEFAULT_JSON_PATH = BASE_DIR / "data" / "processed" / "drugs.json"
DEFAULT_OPENFDA_PATH = BASE_DIR / "data" / "processed" / "openfda_catalog.json"
DEFAULT_OUTPUT_PATH = BASE_DIR / "ontology" / "obat_inferred.ttl"
DEFAULT_ASSERTED_PATH = BASE_DIR / "ontology" / "obat_asserted.ttl"
DEFAULT_TRIG_PATH = BASE_DIR / "ontology" / "obat_dataset.trig"

OBAT = Namespace("http://medifinder.org/ontology/obat#")
DATA = Namespace("http://medifinder.org/resource/obat/")
SCHEMA = Namespace("https://schema.org/")
IONI_SOURCE_URI = URIRef("https://pionas.pom.go.id/")
OPENFDA_SOURCE_URI = URIRef("https://open.fda.gov/")

PHARM_CLASS_MAP = {
    "epc": OBAT.KelasEPC,
    "moa": OBAT.MekanismeKerja,
    "pe": OBAT.EfekFisiologis,
    "cs": OBAT.StrukturKimia,
}


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "item"


def _strip_html(text: str) -> str:
    """Membersihkan tag HTML seperti <br> yang sesekali bocor dari label FDA SPL."""
    cleaned = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"</?(?:p|div|span|li|ul|ol|b|i|strong|em|table|tr|td)\b[^>]*>", " ", cleaned, flags=re.IGNORECASE)
    return re.sub(r"[ \t]{2,}", " ", cleaned).strip()


def _add_atc_hierarchy(g: Graph, atc_code: str, zat_uri: URIRef, drug_uri: URIRef | None = None) -> None:
    """Membuat pohon taksonomi SKOS WHO ATC 5-level (skos:broader / skos:narrower) dan menautkannya ke zat & obat."""
    code = atc_code.strip().upper()
    if is_valid_atc_code(code):
        levels = decompose_atc_hierarchy(code)
    elif re.fullmatch(r"[A-Z][0-9]{2}[A-Z]{1,2}", code):
        # Kode level 3 atau 4 dari NIH RxClass
        prefixes = [(1, code[:1]), (2, code[:3]), (3, code[:4])]
        if len(code) == 5:
            prefixes.append((4, code))
        levels = [
            {"level": lvl, "code": pfx, "label": ATC_LABELS.get(pfx, f"ATC Level {lvl} ({pfx})")}
            for lvl, pfx in prefixes
        ]
    else:
        return

    prev_uri: URIRef | None = None
    leaf_uri: URIRef | None = None
    for lvl in levels:
        c_code = str(lvl["code"])
        c_label = str(lvl["label"])
        c_num = int(lvl["level"])
        node_uri = DATA[f"atc_{c_code}"]
        g.add((node_uri, RDF.type, OBAT.KodeATC))
        g.add((node_uri, RDF.type, SKOS.Concept))
        g.add((node_uri, SKOS.inScheme, DATA.SkemaATCWHO))
        g.add((node_uri, OBAT.kodeATC, Literal(c_code)))
        g.add((node_uri, OBAT.levelATC, Literal(c_num, datatype=XSD.integer)))
        g.add((node_uri, RDFS.label, Literal(f"{c_code} - {c_label}", lang="en")))
        g.add((node_uri, SKOS.prefLabel, Literal(c_label, lang="en")))
        if prev_uri is not None:
            g.add((node_uri, SKOS.broader, prev_uri))
            g.add((prev_uri, SKOS.narrower, node_uri))
        prev_uri = node_uri
        leaf_uri = node_uri

    if leaf_uri is not None:
        g.add((zat_uri, OBAT.memilikiKodeATC, leaf_uri))
        if drug_uri is not None:
            g.add((drug_uri, OBAT.memilikiKelasATC, leaf_uri))


def _add_meddra_effect_node(
    g: Graph,
    effect_name: str,
    meddra_version: str | None = None,
    meddra_code: str | None = None,
    meddra_uri: str | None = None,
    wikidata_uri: str | None = None,
    id_label: str | None = None,
    lang: str = "en",
) -> URIRef:
    """Membuat node obat:EfekSamping (skos:Concept) tertaut ke standar MedDRA & Wikidata."""
    se_uri = DATA[f"efek_{slugify(effect_name)}"]
    g.add((se_uri, RDF.type, OBAT.EfekSamping))
    g.add((se_uri, RDF.type, SKOS.Concept))
    g.add((se_uri, SKOS.inScheme, DATA.SkemaMedDRA))
    g.add((se_uri, RDFS.label, Literal(effect_name, lang=lang)))
    g.add((se_uri, SKOS.prefLabel, Literal(effect_name, lang=lang)))

    meta = get_meddra_metadata(effect_name)
    final_code = meddra_code or meta["meddra_code"]
    final_meddra_uri = meddra_uri or meta["meddra_uri"]
    final_wiki = wikidata_uri or meta["wikidata_uri"]
    final_id_lbl = id_label or meta["id_label"]

    if meddra_version or final_code:
        g.add((se_uri, OBAT.terminologiStandar, Literal("MedDRA")))
    if meddra_version:
        g.add((se_uri, OBAT.versiMedDRA, Literal(str(meddra_version))))
    if final_code:
        g.add((se_uri, OBAT.kodeMedDRA, Literal(str(final_code))))
    if final_meddra_uri:
        g.add((se_uri, RDFS.seeAlso, URIRef(final_meddra_uri)))
    if final_wiki:
        g.add((se_uri, SKOS.exactMatch, URIRef(final_wiki)))
        g.add((se_uri, RDFS.seeAlso, URIRef(final_wiki)))
    if final_id_lbl and final_id_lbl.lower() != effect_name.lower():
        g.add((se_uri, SKOS.altLabel, Literal(final_id_lbl, lang="id")))
    return se_uri


def _add_pharm_classes(
    g: Graph,
    pc: dict[str, list[str]] | None,
    zat_uri: URIRef,
    drug_uri: URIRef,
) -> None:
    if not pc:
        return
    for kind, cls_type in PHARM_CLASS_MAP.items():
        for label in pc.get(kind) or []:
            if not label:
                continue
            cls_uri = DATA[f"farm_{kind}_{slugify(label)}"]
            g.add((cls_uri, RDF.type, cls_type))
            g.add((cls_uri, RDF.type, OBAT.KelasFarmakologi))
            g.add((cls_uri, RDF.type, SKOS.Concept))
            g.add((cls_uri, SKOS.inScheme, DATA.SkemaFarmakologiFDA))
            g.add((cls_uri, RDFS.label, Literal(label, lang="en")))
            g.add((cls_uri, SKOS.prefLabel, Literal(label, lang="en")))
            g.add((zat_uri, OBAT.memilikiKelasFarmakologi, cls_uri))
            g.add((drug_uri, OBAT.tergolongFarmakologi, cls_uri))


def _add_reified_interaction(
    g: Graph,
    zat_a: URIRef,
    zat_b: URIRef,
    severity: str,
    description: str,
    source: str,
    seen_pairs: set[tuple[str, str, str]],
) -> None:
    """Membuat entitas reifikasi obat:InteraksiObat (simetris & membawa severity + deskripsi + provenance)."""
    if zat_a == zat_b:
        return
    pair_ids = sorted([str(zat_a).rsplit("/", 1)[-1], str(zat_b).rsplit("/", 1)[-1]])
    key = (pair_ids[0], pair_ids[1], source)
    if key in seen_pairs:
        return
    seen_pairs.add(key)

    inter_uri = DATA[f"interaksi_{pair_ids[0]}__{pair_ids[1]}_{slugify(source)[:12]}"]
    g.add((inter_uri, RDF.type, OBAT.InteraksiObat))
    g.add((inter_uri, OBAT.melibatkanZat, zat_a))
    g.add((inter_uri, OBAT.melibatkanZat, zat_b))
    g.add((inter_uri, OBAT.tingkatKeparahan, Literal(severity)))
    g.add((inter_uri, OBAT.deskripsiInteraksi, Literal(description)))
    g.add((inter_uri, DC.source, Literal(source)))
    g.add(
        (
            inter_uri,
            PROV.wasDerivedFrom,
            IONI_SOURCE_URI if "IONI" in source.upper() else OPENFDA_SOURCE_URI,
        )
    )
    # Relasi biner simetris tetap hanya antar ZatAktif (tidak pernah memicu phantom schema:Drug)
    g.add((zat_a, OBAT.berinteraksiDengan, zat_b))
    g.add((zat_b, OBAT.berinteraksiDengan, zat_a))


def _add_faers_profile(
    g: Graph,
    fa: dict[str, Any] | None,
    drug_uri: URIRef,
    zat_uri: URIRef,
    zat_by_unii: dict[str, URIRef],
    zat_by_name: dict[str, URIRef],
    seen_poly_pairs: set[tuple[str, str]],
    max_reactions: int = 8,
    max_demo_reactions: int = 4,
    max_poly_pairs: int = 6,
) -> None:
    if not fa:
        return
    meddra_ver = str(fa.get("meddra_version", "29.0"))
    primary_cnt = int(fa.get("primary_suspect_reports", 0))
    serious_cnt = int(fa.get("serious_reports", 0))
    death_cnt = int(fa.get("death_reports", 0))
    hosp_cnt = int(fa.get("hospitalization_reports", 0))
    lt_cnt = int(fa.get("life_threatening_reports", 0))
    safety_score = fa.get("empirical_safety_score")

    for target in (drug_uri, zat_uri):
        g.add((target, OBAT.jumlahLaporanFAERS, Literal(primary_cnt, datatype=XSD.integer)))
        g.add((target, OBAT.jumlahKasusSerius, Literal(serious_cnt, datatype=XSD.integer)))
        g.add((target, OBAT.jumlahKasusFatal, Literal(death_cnt, datatype=XSD.integer)))
        g.add((target, OBAT.jumlahKasusRawatInap, Literal(hosp_cnt, datatype=XSD.integer)))
        g.add((target, OBAT.jumlahKasusMengancamJiwa, Literal(lt_cnt, datatype=XSD.integer)))
        if safety_score is not None:
            g.add((target, OBAT.skorKeamananEmpiris, Literal(float(safety_score), datatype=XSD.decimal)))

    drug_slug = str(drug_uri).rsplit("/", 1)[-1]
    for rxn in (fa.get("top_reactions") or [])[:max_reactions]:
        eff_name = rxn.get("effect", "").strip()
        if not eff_name:
            continue
        se_uri = _add_meddra_effect_node(
            g,
            effect_name=eff_name,
            meddra_version=meddra_ver,
            meddra_code=rxn.get("meddra_code"),
            meddra_uri=rxn.get("meddra_uri"),
            wikidata_uri=rxn.get("wikidata_uri"),
            id_label=rxn.get("id_label"),
            lang="en",
        )
        prof_uri = DATA[f"profil_faers_{drug_slug}_{slugify(eff_name)}"]
        g.add((prof_uri, RDF.type, OBAT.ProfilEfekSamping))
        g.add((prof_uri, OBAT.merujukEfekSamping, se_uri))
        g.add((prof_uri, OBAT.jumlahLaporanFAERS, Literal(int(rxn.get("report_count", 0)), datatype=XSD.integer)))
        g.add((prof_uri, OBAT.jumlahKasusSerius, Literal(int(rxn.get("serious_count", 0)), datatype=XSD.integer)))
        g.add((prof_uri, OBAT.jumlahKasusFatal, Literal(int(rxn.get("death_count", 0)), datatype=XSD.integer)))
        g.add((prof_uri, OBAT.jumlahKasusRawatInap, Literal(int(rxn.get("hospitalization_count", 0)), datatype=XSD.integer)))
        g.add((prof_uri, DC.source, Literal("OpenFDA FAERS")))
        g.add((drug_uri, OBAT.memilikiProfilEfekSamping, prof_uri))
        g.add((zat_uri, OBAT.memilikiProfilEfekSamping, prof_uri))

    # Profil Demografis Pasien (Kelompok Usia & Jenis Kelamin)
    demo = fa.get("demographics") or {}
    for age_grp, bucket in (demo.get("by_age_group") or {}).items():
        strata_total = int(bucket.get("total_reports", 0))
        for rxn in (bucket.get("top_reactions") or [])[:max_demo_reactions]:
            eff_name = rxn.get("effect", "").strip()
            if not eff_name:
                continue
            se_uri = _add_meddra_effect_node(g, eff_name, meddra_version=meddra_ver, lang="en")
            dprof_uri = DATA[f"demo_usia_{drug_slug}_{slugify(age_grp)}_{slugify(eff_name)}"]
            g.add((dprof_uri, RDF.type, OBAT.ProfilEfekSampingDemografis))
            g.add((dprof_uri, RDF.type, OBAT.ProfilEfekSamping))
            g.add((dprof_uri, OBAT.kelompokUsia, Literal(age_grp)))
            g.add((dprof_uri, OBAT.totalLaporanStrata, Literal(strata_total, datatype=XSD.integer)))
            g.add((dprof_uri, OBAT.merujukEfekSamping, se_uri))
            g.add((dprof_uri, OBAT.jumlahLaporanFAERS, Literal(int(rxn.get("report_count", 0)), datatype=XSD.integer)))
            g.add((dprof_uri, OBAT.jumlahKasusSerius, Literal(int(rxn.get("serious_count", 0)), datatype=XSD.integer)))
            g.add((dprof_uri, DC.source, Literal("OpenFDA FAERS Demographics")))
            g.add((drug_uri, OBAT.memilikiProfilEfekSamping, dprof_uri))

    for sex_grp, bucket in (demo.get("by_sex") or {}).items():
        strata_total = int(bucket.get("total_reports", 0))
        for rxn in (bucket.get("top_reactions") or [])[:max_demo_reactions]:
            eff_name = rxn.get("effect", "").strip()
            if not eff_name:
                continue
            se_uri = _add_meddra_effect_node(g, eff_name, meddra_version=meddra_ver, lang="en")
            dprof_uri = DATA[f"demo_sex_{drug_slug}_{slugify(sex_grp)}_{slugify(eff_name)}"]
            g.add((dprof_uri, RDF.type, OBAT.ProfilEfekSampingDemografis))
            g.add((dprof_uri, RDF.type, OBAT.ProfilEfekSamping))
            g.add((dprof_uri, OBAT.jenisKelamin, Literal(sex_grp)))
            g.add((dprof_uri, OBAT.totalLaporanStrata, Literal(strata_total, datatype=XSD.integer)))
            g.add((dprof_uri, OBAT.merujukEfekSamping, se_uri))
            g.add((dprof_uri, OBAT.jumlahLaporanFAERS, Literal(int(rxn.get("report_count", 0)), datatype=XSD.integer)))
            g.add((dprof_uri, OBAT.jumlahKasusSerius, Literal(int(rxn.get("serious_count", 0)), datatype=XSD.integer)))
            g.add((dprof_uri, DC.source, Literal("OpenFDA FAERS Demographics")))
            g.add((drug_uri, OBAT.memilikiProfilEfekSamping, dprof_uri))

    # Pola Polifarmasi Berisiko (Suspect vs Concomitant vs Interacting pada kasus serius)
    for pp in (fa.get("polypharmacy_risk_pairs") or [])[:max_poly_pairs]:
        target_unii = (pp.get("interacting_unii") or "").strip().upper()
        target_name = pp.get("interacting_substance", "").strip()
        if not target_name:
            continue
        target_zat = (
            zat_by_unii.get(target_unii)
            or zat_by_name.get(target_name.lower())
            or (DATA[f"zat_{target_unii.lower()}"] if target_unii else DATA[f"zat_{slugify(target_name)}"])
        )
        if target_zat == zat_uri:
            continue
        # Pastikan node zat target terdeklarasi sebagai ZatAktif (BUKAN obat:Obat!)
        g.add((target_zat, RDF.type, OBAT.ZatAktif))
        g.add((target_zat, RDF.type, SCHEMA.Substance))
        g.add((target_zat, RDFS.label, Literal(target_name, lang="en")))
        if target_unii:
            g.add((target_zat, OBAT.kodeUNII, Literal(target_unii)))

        pair_ids = sorted([str(zat_uri).rsplit("/", 1)[-1], str(target_zat).rsplit("/", 1)[-1]])
        pkey = (pair_ids[0], pair_ids[1])
        if pkey in seen_poly_pairs:
            continue
        seen_poly_pairs.add(pkey)

        poly_uri = DATA[f"polifarmasi_{pair_ids[0]}__{pair_ids[1]}"]
        g.add((poly_uri, RDF.type, OBAT.PolaPolifarmasi))
        g.add((poly_uri, OBAT.melibatkanZat, zat_uri))
        g.add((poly_uri, OBAT.melibatkanZat, target_zat))
        g.add((poly_uri, OBAT.polaPeranObat, Literal(pp.get("role_pattern", "Suspect+Concomitant"))))
        g.add((poly_uri, OBAT.jumlahLaporanPolifarmasi, Literal(int(pp.get("co_report_count", 0)), datatype=XSD.integer)))
        g.add((poly_uri, OBAT.jumlahKasusSerius, Literal(int(pp.get("serious_count", 0)), datatype=XSD.integer)))
        g.add((poly_uri, OBAT.jumlahKasusFatal, Literal(int(pp.get("death_count", 0)), datatype=XSD.integer)))
        g.add((poly_uri, OBAT.jumlahKasusRawatInap, Literal(int(pp.get("hospitalization_count", 0)), datatype=XSD.integer)))
        if pp.get("top_reactions"):
            g.add((poly_uri, OBAT.reaksiTerkait, Literal(", ".join(pp["top_reactions"]))))
        g.add((poly_uri, DC.source, Literal("OpenFDA FAERS Polypharmacy")))


def _add_fda_label_fields(
    g: Graph,
    lbl: dict[str, Any] | None,
    drug_uri: URIRef,
    zat_uri: URIRef,
    zat_by_unii: dict[str, URIRef],
    zat_by_name: dict[str, URIRef],
    seen_inter_pairs: set[tuple[str, str, str]],
) -> None:
    if not lbl:
        return
    if lbl.get("spl_set_id"):
        g.add((drug_uri, OBAT.splSetId, Literal(str(lbl["spl_set_id"]))))
    if lbl.get("fda_label_url"):
        g.add((drug_uri, RDFS.seeAlso, URIRef(str(lbl["fda_label_url"]))))
    for json_k, pred in [
        ("mechanism_of_action", OBAT.mekanismeKerjaTeks),
        ("clinical_pharmacology", OBAT.farmakologiKlinis),
        ("contraindications", OBAT.kontraindikasi),
        ("warnings", OBAT.peringatanKlinis),
        ("drug_interactions_summary", OBAT.ringkasanInteraksiFDA),
    ]:
        if lbl.get(json_k):
            cleaned_val = _strip_html(str(lbl[json_k]))
            if cleaned_val:
                g.add((drug_uri, pred, Literal(cleaned_val)))

    for li in lbl.get("label_interactions") or []:
        t_unii = (li.get("interacting_unii") or "").strip().upper()
        t_name = li.get("interacting_substance", "").strip()
        if not t_name:
            continue
        t_zat = (
            zat_by_unii.get(t_unii)
            or zat_by_name.get(t_name.lower())
            or (DATA[f"zat_{t_unii.lower()}"] if t_unii else DATA[f"zat_{slugify(t_name)}"])
        )
        g.add((t_zat, RDF.type, OBAT.ZatAktif))
        g.add((t_zat, RDF.type, SCHEMA.Substance))
        g.add((t_zat, RDFS.label, Literal(t_name, lang="en")))
        if t_unii:
            g.add((t_zat, OBAT.kodeUNII, Literal(t_unii)))
        _add_reified_interaction(
            g,
            zat_a=zat_uri,
            zat_b=t_zat,
            severity=li.get("severity", "Sedang"),
            description=li.get("description", ""),
            source="OpenFDA Drug Label (SPL)",
            seen_pairs=seen_inter_pairs,
        )


def build_graph(
    schema_path: Path,
    drugs_json_path: Path,
    openfda_catalog_path: Path | None = None,
    max_openfda_drugs: int = 120,
    curated_sources_filter: set[str] | None = None,
) -> tuple[Graph, list[tuple[URIRef, URIRef]]]:
    """Membangun RDF Knowledge Graph v4 dari skema OWL 2 RL + katalog Indonesia (IONI-ID & FDA-SPL-ID) + OpenFDA Global."""
    g = Graph()
    g.bind("obat", OBAT)
    g.bind("data", DATA)
    g.bind("owl", OWL)
    g.bind("rdf", RDF)
    g.bind("rdfs", RDFS)
    g.bind("xsd", XSD)
    g.bind("skos", SKOS)
    g.bind("dc", DC)
    g.bind("dct", DCTERMS)
    g.bind("prov", PROV)
    g.bind("schema", SCHEMA)

    g.parse(str(schema_path), format="turtle")

    all_drugs: list[dict[str, Any]] = json.loads(drugs_json_path.read_text(encoding="utf-8"))
    drugs: list[dict[str, Any]] = [
        d
        for d in all_drugs
        if curated_sources_filter is None
        or d.get("catalog_source", "IONI-ID") in curated_sources_filter
    ]

    zat_by_name: dict[str, URIRef] = {}
    zat_by_unii: dict[str, URIRef] = {}
    drugs_by_class: dict[str, list[URIRef]] = {}
    deferred_same_as: list[tuple[URIRef, URIRef]] = []
    seen_inter_pairs: set[tuple[str, str, str]] = set()
    seen_poly_pairs: set[tuple[str, str]] = set()
    curated_uniis: set[str] = set()

    # Pass 0: Pre-registrasi URI ZatAktif kanonis berbasis UNII (prioritas IONI-ID -> sediaan tunggal -> OpenFDA)
    # agar obat kombinasi / non-UNII tidak pernah menimpa zat_by_name dan memutus relasi interaksi obat.
    def _register_canonical_name(name_key: str, uri: URIRef) -> None:
        key = name_key.strip().lower()
        if key and key not in zat_by_name:
            zat_by_name[key] = uri

    prioritized_drugs = sorted(
        drugs,
        key=lambda d: (
            0 if str(d.get("catalog_source") or "IONI-ID") == "IONI-ID" else 1,
            0 if len(d.get("active_ingredients") or []) == 1 else 1,
        ),
    )
    for item in prioritized_drugs:
        ext = item.get("external_links") or {}
        primary_unii = (ext.get("unii") or "").strip().upper()
        if not primary_unii:
            continue
        curated_uniis.add(primary_unii)
        zat_uri = DATA[f"zat_{primary_unii.lower()}"]
        zat_by_unii.setdefault(primary_unii, zat_uri)
        ings = item.get("active_ingredients") or []
        if ings:
            _register_canonical_name(ings[0]["name"], zat_uri)
        if len(ings) == 1:
            _register_canonical_name(item["generic_name"], zat_uri)

    # Pass 1: Daftarkan seluruh entitas Obat & ZatAktif katalog terkurasi Indonesia
    primary_zat_by_drug_id: dict[str, URIRef] = {}
    for item in drugs:
        drug_id = item["drug_id"]
        drug_uri = DATA[drug_id]
        ext = item.get("external_links") or {}
        primary_unii = (ext.get("unii") or "").strip().upper()
        if primary_unii:
            curated_uniis.add(primary_unii)

        catalog_src = str(item.get("catalog_source") or "IONI-ID")
        g.add((drug_uri, RDF.type, OBAT.Obat))
        g.add((drug_uri, RDF.type, SCHEMA.Drug))
        g.add((drug_uri, OBAT.sumberKatalog, Literal(catalog_src)))
        g.add((drug_uri, RDFS.label, Literal(item["generic_name"], lang="id")))
        g.add((drug_uri, SCHEMA.description, Literal(_strip_html(item["description"]), lang="id")))
        if item.get("mechanism_of_action_id"):
            g.add((drug_uri, OBAT.mekanismeKerjaID, Literal(item["mechanism_of_action_id"], lang="id")))

        for brand in item["brand_names"]:
            g.add((drug_uri, OBAT.namaDagang, Literal(brand)))

        # Komposisi Zat Aktif (reifikasi obat:KomposisiZat agar kekuatan dosis tidak bertabrakan)
        ings = item["active_ingredients"]
        for idx, ing in enumerate(ings):
            ing_name = ing["name"].strip()
            ing_key = ing_name.lower()
            if idx == 0 and primary_unii:
                zat_uri = zat_by_unii.get(primary_unii) or DATA[f"zat_{primary_unii.lower()}"]
                zat_by_unii[primary_unii] = zat_uri
                g.add((zat_uri, OBAT.kodeUNII, Literal(primary_unii)))
            else:
                zat_uri = zat_by_name.get(ing_key) or DATA[f"zat_{slugify(ing_name)}"]

            g.add((zat_uri, RDF.type, OBAT.ZatAktif))
            g.add((zat_uri, RDF.type, SCHEMA.Substance))
            g.add((zat_uri, RDFS.label, Literal(ing_name, lang="id")))
            zat_by_name.setdefault(ing_key, zat_uri)
            if idx == 0:
                primary_zat_by_drug_id[drug_id] = zat_uri
                if len(ings) == 1:
                    zat_by_name.setdefault(item["generic_name"].strip().lower(), zat_uri)

            komp_uri = DATA[f"komposisi_{drug_id}_{idx + 1}"]
            g.add((komp_uri, RDF.type, OBAT.KomposisiZat))
            g.add((komp_uri, OBAT.merujukZatAktif, zat_uri))
            g.add((komp_uri, OBAT.kekuatanZatAktif, Literal(ing["strength"])))
            g.add((drug_uri, OBAT.memilikiKomposisi, komp_uri))
            g.add((drug_uri, OBAT.mengandungZatAktif, zat_uri))

        primary_zat = primary_zat_by_drug_id[drug_id]

        # Kelas Terapi lokal
        tclass_name = item["therapeutic_class"]
        tclass_uri = DATA[f"kelas_{slugify(tclass_name)}"]
        g.add((tclass_uri, RDF.type, OBAT.KelasTerapi))
        g.add((tclass_uri, RDF.type, SKOS.Concept))
        g.add((tclass_uri, RDFS.label, Literal(tclass_name, lang="id")))
        g.add((tclass_uri, SKOS.prefLabel, Literal(tclass_name, lang="id")))
        g.add((tclass_uri, SKOS.inScheme, DATA.SkemaTaksonomiMediFinder))
        g.add((drug_uri, OBAT.termasukKelasTerapi, tclass_uri))
        atc_l4 = str(ext.get("atc_code") or "").strip().upper()[:5]
        equiv_bucket = f"{tclass_name}::{atc_l4}" if atc_l4 else tclass_name
        drugs_by_class.setdefault(equiv_bucket, []).append(drug_uri)

        # Indikasi Penyakit
        for ind in item["indications"]:
            ind_uri = DATA[f"penyakit_{slugify(ind)}"]
            g.add((ind_uri, RDF.type, OBAT.Penyakit))
            g.add((ind_uri, RDF.type, SKOS.Concept))
            g.add((ind_uri, SKOS.inScheme, DATA.SkemaTaksonomiMediFinder))
            g.add((ind_uri, RDFS.label, Literal(ind, lang="id")))
            g.add((ind_uri, SKOS.prefLabel, Literal(ind, lang="id")))
            g.add((drug_uri, OBAT.mengobatiPenyakit, ind_uri))
            g.add((drug_uri, OBAT.memilikiIndikasi, ind_uri))
            g.add((ind_uri, OBAT.diobatiOleh, drug_uri))

        # Dosis
        dosage = item["dosage"]
        g.add((drug_uri, OBAT.dosisDewasa, Literal(dosage["adult"])))
        g.add((drug_uri, OBAT.dosisAnak, Literal(dosage["pediatric"])))
        g.add((drug_uri, OBAT.dosisMaksimalHarian, Literal(dosage["max_daily_dose"])))
        g.add((drug_uri, OBAT.rutePemberian, Literal(dosage["administration_route"])))

        # Efek samping klinis IONI (reified obat:ProfilEfekSamping -> anti tabrakan frekuensi)
        for idx, se in enumerate(item["side_effects"]):
            se_uri = _add_meddra_effect_node(g, se["effect"], lang="id")
            prof_uri = DATA[f"profil_ioni_{drug_id}_{idx + 1}"]
            g.add((prof_uri, RDF.type, OBAT.ProfilEfekSamping))
            g.add((prof_uri, OBAT.merujukEfekSamping, se_uri))
            g.add((prof_uri, OBAT.frekuensiEfekSamping, Literal(se["frequency"])))
            g.add((prof_uri, DC.source, Literal("IONI BPOM")))
            g.add((drug_uri, OBAT.memilikiProfilEfekSamping, prof_uri))
            g.add((drug_uri, OBAT.memilikiEfekSamping, se_uri))
            if idx == 0:
                g.add((drug_uri, OBAT.efekSamping, Literal(se["effect"])))
            else:
                g.add((drug_uri, OBAT.efekSampingSekunder, Literal(se["effect"])))

        # Interaksi Makanan (pola drugbank.xsd food-interactions)
        for idx, fi_text in enumerate(item.get("food_interactions") or []):
            fi_uri = DATA[f"makanan_{drug_id}_{idx + 1}"]
            g.add((fi_uri, RDF.type, OBAT.InteraksiMakanan))
            g.add((fi_uri, RDFS.label, Literal(fi_text, lang="id")))
            g.add((drug_uri, OBAT.memilikiInteraksiMakanan, fi_uri))

        # Dublin Core (DCMES + DCTERMS lengkap) & PROV-O Provenance
        dc_meta = item["dublin_core"]
        g.add((drug_uri, DC.title, Literal(dc_meta["dc_title"], lang="id")))
        g.add((drug_uri, DCTERMS.title, Literal(dc_meta["dc_title"], lang="id")))
        g.add((drug_uri, DC.source, Literal(dc_meta["dc_source"])))
        g.add((drug_uri, DC.publisher, Literal(dc_meta["dc_publisher"])))
        g.add((drug_uri, DC.date, Literal(dc_meta["dc_date"], datatype=XSD.date)))
        g.add((drug_uri, DCTERMS.created, Literal(dc_meta["dc_date"], datatype=XSD.date)))
        g.add((drug_uri, DCTERMS.modified, Literal(dc_meta["dc_date"], datatype=XSD.date)))
        g.add((drug_uri, DC.language, Literal(dc_meta["dc_language"])))
        if dc_meta.get("dc_creator"):
            g.add((drug_uri, DC.creator, Literal(dc_meta["dc_creator"])))
        if dc_meta.get("dc_subject"):
            g.add((drug_uri, DC.subject, Literal(dc_meta["dc_subject"], lang="id")))
        if dc_meta.get("dc_description"):
            g.add((drug_uri, DC.description, Literal(dc_meta["dc_description"], lang="id")))
        if dc_meta.get("dc_type"):
            g.add((drug_uri, DC.type, Literal(dc_meta["dc_type"])))
        if dc_meta.get("dc_format"):
            g.add((drug_uri, DC.format, Literal(dc_meta["dc_format"])))
        dc_ident = dc_meta.get("dc_identifier") or f"urn:medifinder:drug:{drug_id}"
        g.add((drug_uri, DC.identifier, Literal(dc_ident)))
        g.add((drug_uri, DCTERMS.identifier, Literal(dc_ident)))
        if dc_meta.get("dc_rights"):
            g.add((drug_uri, DC.rights, Literal(dc_meta["dc_rights"])))
            g.add((drug_uri, DCTERMS.license, Literal(dc_meta["dc_rights"])))
        g.add(
            (
                drug_uri,
                PROV.wasDerivedFrom,
                IONI_SOURCE_URI if catalog_src == "IONI-ID" else OPENFDA_SOURCE_URI,
            )
        )
        if (item.get("fda_label") or {}).get("fda_label_url"):
            g.add((drug_uri, PROV.wasDerivedFrom, URIRef(str(item["fda_label"]["fda_label_url"]))))

        # Farmaplus Kemenkes (het_price_idr opsional bagi obat non-HET / FDA-SPL-ID)
        fp = item.get("farmaplus_profile")
        if fp:
            g.add((drug_uri, OBAT.golonganObat, Literal(fp["drug_category"])))
            g.add((drug_uri, OBAT.bentukSediaan, Literal(fp["dosage_form"])))
            g.add((drug_uri, OBAT.kemasan, Literal(fp["packaging"])))
            if fp.get("het_price_idr") is not None:
                g.add((drug_uri, OBAT.hargaHET, Literal(int(fp["het_price_idr"]), datatype=XSD.integer)))
            g.add((drug_uri, OBAT.wajibResep, Literal(bool(fp["requires_prescription"]), datatype=XSD.boolean)))

        # Linked Open Data & Hierarki WHO ATC 5-Level
        if ext:
            if ext.get("dbpedia_uri"):
                deferred_same_as.append((primary_zat, URIRef(ext["dbpedia_uri"])))
                deferred_same_as.append((drug_uri, URIRef(ext["dbpedia_uri"])))
            if ext.get("drugbank_url"):
                g.add((drug_uri, RDFS.seeAlso, URIRef(ext["drugbank_url"])))
                g.add((primary_zat, RDFS.seeAlso, URIRef(ext["drugbank_url"])))
            if ext.get("drugbank_id"):
                g.add((drug_uri, OBAT.drugbankId, Literal(ext["drugbank_id"])))
                g.add((primary_zat, OBAT.drugbankId, Literal(ext["drugbank_id"])))
            if ext.get("atc_code"):
                g.add((drug_uri, OBAT.kodeATC, Literal(ext["atc_code"])))
                g.add((primary_zat, OBAT.kodeATC, Literal(ext["atc_code"])))
                _add_atc_hierarchy(g, ext["atc_code"], primary_zat, drug_uri)
            if ext.get("cas_number"):
                g.add((drug_uri, OBAT.nomorCAS, Literal(ext["cas_number"])))
                g.add((primary_zat, OBAT.nomorCAS, Literal(ext["cas_number"])))
            if primary_unii:
                g.add((drug_uri, OBAT.kodeUNII, Literal(primary_unii)))
            if ext.get("rxcui"):
                g.add((drug_uri, OBAT.kodeRxCUI, Literal(str(ext["rxcui"]))))
                g.add((primary_zat, OBAT.kodeRxCUI, Literal(str(ext["rxcui"]))))
            if ext.get("bioavailability"):
                g.add((drug_uri, OBAT.bioavailabilitas, Literal(ext["bioavailability"])))
            if ext.get("elimination_half_life"):
                g.add((drug_uri, OBAT.waktuParuhEliminasi, Literal(ext["elimination_half_life"])))

        # Kelas Farmakologi FDA (EPC / MoA / PE / CS)
        _add_pharm_classes(g, item.get("pharmacologic_classes"), primary_zat, drug_uri)

    # Pass 2: Daftarkan obat skala besar dari OpenFDA (deduplikasi otomatis terhadap UNII katalog Indonesia)
    openfda_substances: list[dict[str, Any]] = []
    if openfda_catalog_path and openfda_catalog_path.exists() and max_openfda_drugs != 0:
        raw_fda = json.loads(openfda_catalog_path.read_text(encoding="utf-8"))
        for sub in raw_fda.get("substances", []):
            unii = (sub.get("unii") or "").strip().upper()
            if not unii or unii in curated_uniis:
                continue
            openfda_substances.append(sub)
            if max_openfda_drugs > 0 and len(openfda_substances) >= max_openfda_drugs:
                break

    for sub in openfda_substances:
        unii = sub["unii"].strip().upper()
        drug_id = sub["drug_id"]
        drug_uri = DATA[drug_id]
        zat_uri = DATA[f"zat_{unii.lower()}"]
        zat_by_unii.setdefault(unii, zat_uri)
        zat_by_name.setdefault(sub["substance_name"].strip().lower(), zat_uri)

        g.add((zat_uri, RDF.type, OBAT.ZatAktif))
        g.add((zat_uri, RDF.type, SCHEMA.Substance))
        g.add((zat_uri, RDFS.label, Literal(sub["substance_name"], lang="en")))
        g.add((zat_uri, OBAT.kodeUNII, Literal(unii)))

        g.add((drug_uri, RDF.type, OBAT.Obat))
        g.add((drug_uri, RDF.type, SCHEMA.Drug))
        g.add((drug_uri, OBAT.sumberKatalog, Literal("OpenFDA")))
        g.add((drug_uri, RDFS.label, Literal(sub["substance_name"], lang="en")))
        g.add((drug_uri, OBAT.kodeUNII, Literal(unii)))
        g.add((drug_uri, OBAT.mengandungZatAktif, zat_uri))

        komp_uri = DATA[f"komposisi_{drug_id}_1"]
        g.add((komp_uri, RDF.type, OBAT.KomposisiZat))
        g.add((komp_uri, OBAT.merujukZatAktif, zat_uri))
        g.add((komp_uri, OBAT.kekuatanZatAktif, Literal("Lihat label FDA SPL")))
        g.add((drug_uri, OBAT.memilikiKomposisi, komp_uri))

        req_rx = bool(sub.get("requires_prescription", True))
        g.add((drug_uri, OBAT.wajibResep, Literal(req_rx, datatype=XSD.boolean)))
        g.add((drug_uri, OBAT.golonganObat, Literal("Obat Keras (FDA Rx)" if req_rx else "Obat Bebas (FDA OTC)")))

        lbl = sub.get("fda_label") or {}
        epc_list = (sub.get("pharmacologic_classes") or {}).get("epc") or []
        ind_list = sub.get("indications") or []
        route_str = ", ".join((sub.get("routes") or [])[:2])
        if lbl.get("indications_and_usage"):
            desc_text = lbl["indications_and_usage"]
        elif lbl.get("mechanism_of_action"):
            desc_text = lbl["mechanism_of_action"]
        elif lbl.get("clinical_pharmacology"):
            desc_text = lbl["clinical_pharmacology"]
        else:
            parts: list[str] = [f"Monograf zat aktif OpenFDA untuk {sub['substance_name']}"]
            if epc_list:
                parts.append(f"golongan {', '.join(epc_list[:2])}")
            if route_str:
                parts.append(f"rute pemberian {route_str}")
            if ind_list:
                parts.append(f"tercatat digunakan untuk {', '.join(ind_list[:3])}")
            desc_text = "; ".join(parts) + "."
        g.add((drug_uri, SCHEMA.description, Literal(desc_text, lang="en")))

        if lbl.get("dosage_and_administration"):
            g.add((drug_uri, OBAT.dosisDewasa, Literal(lbl["dosage_and_administration"])))
        if lbl.get("pediatric_use"):
            g.add((drug_uri, OBAT.dosisAnak, Literal(lbl["pediatric_use"])))
        if lbl.get("max_daily_dose"):
            g.add((drug_uri, OBAT.dosisMaksimalHarian, Literal(lbl["max_daily_dose"])))
        if route_str:
            g.add((drug_uri, OBAT.rutePemberian, Literal(route_str)))
        for b in (sub.get("brand_names") or [])[:5]:
            g.add((drug_uri, OBAT.namaDagang, Literal(b)))
        if sub.get("rxcui"):
            g.add((drug_uri, OBAT.kodeRxCUI, Literal(str(sub["rxcui"][0]))))
            g.add((zat_uri, OBAT.kodeRxCUI, Literal(str(sub["rxcui"][0]))))
        if sub.get("cas_number"):
            g.add((drug_uri, OBAT.nomorCAS, Literal(str(sub["cas_number"]))))
            g.add((zat_uri, OBAT.nomorCAS, Literal(str(sub["cas_number"]))))
        if sub.get("drugbank_id"):
            db_id = str(sub["drugbank_id"])
            db_url = str(sub.get("drugbank_url") or f"https://go.drugbank.com/drugs/{db_id}")
            g.add((drug_uri, OBAT.drugbankId, Literal(db_id)))
            g.add((zat_uri, OBAT.drugbankId, Literal(db_id)))
            g.add((drug_uri, RDFS.seeAlso, URIRef(db_url)))
            g.add((zat_uri, RDFS.seeAlso, URIRef(db_url)))
        if sub.get("dbpedia_uri"):
            deferred_same_as.append((zat_uri, URIRef(sub["dbpedia_uri"])))
            deferred_same_as.append((drug_uri, URIRef(sub["dbpedia_uri"])))
        bioavail = sub.get("bioavailability") or lbl.get("bioavailability")
        if bioavail:
            g.add((drug_uri, OBAT.bioavailabilitas, Literal(str(bioavail))))
        half_life = sub.get("elimination_half_life") or lbl.get("elimination_half_life")
        if half_life:
            g.add((drug_uri, OBAT.waktuParuhEliminasi, Literal(str(half_life))))

        # Kelas terapi dari EPC utama
        if epc_list:
            tclass_name = epc_list[0]
            tclass_uri = DATA[f"kelas_{slugify(tclass_name)}"]
            g.add((tclass_uri, RDF.type, OBAT.KelasTerapi))
            g.add((tclass_uri, RDF.type, SKOS.Concept))
            g.add((tclass_uri, RDFS.label, Literal(tclass_name, lang="en")))
            g.add((tclass_uri, SKOS.prefLabel, Literal(tclass_name, lang="en")))
            g.add((tclass_uri, SKOS.inScheme, DATA.SkemaFarmakologiFDA))
            g.add((drug_uri, OBAT.termasukKelasTerapi, tclass_uri))

        _add_pharm_classes(g, sub.get("pharmacologic_classes"), zat_uri, drug_uri)

        # ATC dari NIH RxClass / Wikidata
        seen_atc_codes: set[str] = set()
        for ac in (sub.get("atc_classes") or [])[:2]:
            c_val = ac.get("code", "")
            if c_val and c_val not in seen_atc_codes:
                seen_atc_codes.add(c_val)
                g.add((drug_uri, OBAT.kodeATC, Literal(c_val)))
                g.add((zat_uri, OBAT.kodeATC, Literal(c_val)))
                _add_atc_hierarchy(g, c_val, zat_uri, drug_uri)
        if not seen_atc_codes and sub.get("atc_code"):
            c_val = str(sub["atc_code"])
            g.add((drug_uri, OBAT.kodeATC, Literal(c_val)))
            g.add((zat_uri, OBAT.kodeATC, Literal(c_val)))
            _add_atc_hierarchy(g, c_val, zat_uri, drug_uri)

        # Indikasi dari FAERS / Label
        for ind in (sub.get("indications") or [])[:5]:
            ind_uri = DATA[f"penyakit_{slugify(ind)}"]
            g.add((ind_uri, RDF.type, OBAT.Penyakit))
            g.add((ind_uri, RDF.type, SKOS.Concept))
            g.add((ind_uri, SKOS.inScheme, DATA.SkemaTaksonomiMediFinder))
            g.add((ind_uri, RDFS.label, Literal(ind, lang="en")))
            g.add((ind_uri, SKOS.prefLabel, Literal(ind, lang="en")))
            g.add((drug_uri, OBAT.mengobatiPenyakit, ind_uri))
            g.add((drug_uri, OBAT.memilikiIndikasi, ind_uri))
            g.add((ind_uri, OBAT.diobatiOleh, drug_uri))

        g.add((drug_uri, DC.title, Literal(f"FDA Drug Profile - {sub['substance_name']}", lang="en")))
        g.add((drug_uri, DCTERMS.title, Literal(f"FDA Drug Profile - {sub['substance_name']}", lang="en")))
        g.add((drug_uri, DC.creator, Literal("US Food and Drug Administration (openFDA)")))
        g.add((drug_uri, DC.source, Literal("OpenFDA Drug Label (SPL) & FAERS")))
        g.add((drug_uri, DC.publisher, Literal("MediFinder Semantic Health Data")))
        g.add((drug_uri, DC.type, Literal("Dataset")))
        g.add((drug_uri, DC.format, Literal("application/ld+json")))
        g.add((drug_uri, DC.identifier, Literal(f"urn:medifinder:drug:{drug_id}")))
        g.add((drug_uri, DCTERMS.identifier, Literal(f"urn:medifinder:drug:{drug_id}")))
        g.add((drug_uri, DC.rights, Literal("Public Domain (US Government OpenFDA Data)")))
        g.add((drug_uri, DC.language, Literal("en")))
        g.add((drug_uri, PROV.wasDerivedFrom, OPENFDA_SOURCE_URI))

    # Pass 3: Tambahkan relasi interaksi klinis (IONI & OpenFDA Drug Label), profil FAERS, demografi, & polifarmasi
    for item in drugs:
        drug_uri = DATA[item["drug_id"]]
        primary_zat = primary_zat_by_drug_id[item["drug_id"]]

        for inter in item["interactions"]:
            target_name = inter["interacting_drug_or_ingredient"]
            target_zat = zat_by_name.get(target_name.lower())
            if target_zat is None:
                target_zat = DATA[f"zat_{slugify(target_name)}"]
                g.add((target_zat, RDF.type, OBAT.ZatAktif))
                g.add((target_zat, RDF.type, SCHEMA.Substance))
                g.add((target_zat, RDFS.label, Literal(target_name, lang="id")))
            _add_reified_interaction(
                g,
                zat_a=primary_zat,
                zat_b=target_zat,
                severity=inter["severity"],
                description=inter["description"],
                source="IONI BPOM",
                seen_pairs=seen_inter_pairs,
            )
            g.add(
                (
                    drug_uri,
                    OBAT.catatanInteraksi,
                    Literal(f"{target_name} ({inter['severity']}): {inter['description']}"),
                )
            )

        _add_fda_label_fields(
            g, item.get("fda_label"), drug_uri, primary_zat, zat_by_unii, zat_by_name, seen_inter_pairs
        )
        is_tier1 = item.get("catalog_source", "IONI-ID") == "IONI-ID"
        _add_faers_profile(
            g,
            item.get("faers_safety_profile"),
            drug_uri,
            primary_zat,
            zat_by_unii,
            zat_by_name,
            seen_poly_pairs,
            max_reactions=8 if is_tier1 else 5,
            max_demo_reactions=4 if is_tier1 else 2,
            max_poly_pairs=6 if is_tier1 else 3,
        )

    for idx_sub, sub in enumerate(openfda_substances):
        unii = sub["unii"].strip().upper()
        drug_uri = DATA[sub["drug_id"]]
        zat_uri = zat_by_unii[unii]
        _add_fda_label_fields(
            g, sub.get("fda_label"), drug_uri, zat_uri, zat_by_unii, zat_by_name, seen_inter_pairs
        )
        # Skala adaptif agar >1.000 obat tetap ringan & cepat di Fuseki dan CI
        is_top_tier = idx_sub < 200
        _add_faers_profile(
            g,
            sub.get("faers_safety_profile"),
            drug_uri,
            zat_uri,
            zat_by_unii,
            zat_by_name,
            seen_poly_pairs,
            max_reactions=5 if is_top_tier else 3,
            max_demo_reactions=3 if is_top_tier else 1,
            max_poly_pairs=4 if is_top_tier else 2,
        )

    # Relasi kesamaan kelas terapi lokal per subkelompok ATC L4 (tanpa self-loop & anti ledakan O(n^2))
    for uri_list in drugs_by_class.values():
        capped = uri_list[:20]
        if len(capped) > 1:
            for i in range(len(capped)):
                for j in range(len(capped)):
                    if i != j:
                        g.add((capped[i], OBAT.memilikiEfekSamaDengan, capped[j]))

    return g, deferred_same_as


def run_reasoning(graph: Graph, mode: str = "fast") -> Graph:
    """Menjalankan inferensi OWL 2 RL.

    - mode='owlrl': full owlrl.DeductiveClosure(OWLRL_Semantics) lalu membersihkan generalized RDF,
      self-loop memilikiEfekSamaDengan, dan reflexive owl:sameAs bloat.
    - mode='fast' : materialisasi deterministik ekuivalen OWL 2 RL (skala ratusan-ribuan obat tanpa OOM).
    """
    if mode == "owlrl":
        if owlrl is None:
            raise RuntimeError("Library 'owlrl' belum terpasang. Jalankan 'pip install owlrl' untuk mode owlrl.")
        owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(graph)
        invalid_triples = [
            t
            for t in graph
            if not isinstance(t[0], (URIRef, BNode))
            or not isinstance(t[1], URIRef)
            or (t[1] == OWL.sameAs and t[0] == t[2])
            or (t[1] == OBAT.memilikiEfekSamaDengan and t[0] == t[2])
        ]
        for t in invalid_triples:
            graph.remove(t)
        return graph

    # Fast deterministic OWL 2 RL closure (superclass, inverseOf, equivalentProperty, symmetric, transitive, propertyChain)
    to_add: list[tuple[Any, Any, Any]] = []
    # 1. Superclass closure
    subclass_map = {
        OBAT.Obat: SCHEMA.Drug,
        OBAT.ZatAktif: SCHEMA.Substance,
        OBAT.Penyakit: SKOS.Concept,
        OBAT.EfekSamping: SKOS.Concept,
        OBAT.KelasTerapi: SKOS.Concept,
        OBAT.KodeATC: SKOS.Concept,
        OBAT.KelasFarmakologi: SKOS.Concept,
        OBAT.KelasEPC: OBAT.KelasFarmakologi,
        OBAT.MekanismeKerja: OBAT.KelasFarmakologi,
        OBAT.EfekFisiologis: OBAT.KelasFarmakologi,
        OBAT.StrukturKimia: OBAT.KelasFarmakologi,
        OBAT.ProfilEfekSampingDemografis: OBAT.ProfilEfekSamping,
    }
    for sub_cls, sup_cls in subclass_map.items():
        for s in graph.subjects(RDF.type, sub_cls):
            to_add.append((s, RDF.type, sup_cls))
            if sup_cls == OBAT.KelasFarmakologi:
                to_add.append((s, RDF.type, SKOS.Concept))

    # 2. InverseOf & EquivalentProperty:
    #    mengobatiPenyakit <-> diobatiOleh, mengobatiPenyakit <-> memilikiIndikasi,
    #    skos:broader <-> skos:narrower, skos:topConceptOf <-> skos:hasTopConcept
    for s, o in graph.subject_objects(OBAT.mengobatiPenyakit):
        to_add.append((o, OBAT.diobatiOleh, s))
        to_add.append((s, OBAT.memilikiIndikasi, o))
    for s, o in graph.subject_objects(OBAT.diobatiOleh):
        to_add.append((o, OBAT.mengobatiPenyakit, s))
        to_add.append((o, OBAT.memilikiIndikasi, s))
    for s, o in graph.subject_objects(OBAT.memilikiIndikasi):
        to_add.append((s, OBAT.mengobatiPenyakit, o))
        to_add.append((o, OBAT.diobatiOleh, s))
    for s, o in graph.subject_objects(SKOS.broader):
        to_add.append((o, SKOS.narrower, s))
    for s, o in graph.subject_objects(SKOS.narrower):
        to_add.append((o, SKOS.broader, s))
    for s, o in graph.subject_objects(SKOS.topConceptOf):
        to_add.append((o, SKOS.hasTopConcept, s))
    for s, o in graph.subject_objects(SKOS.hasTopConcept):
        to_add.append((o, SKOS.topConceptOf, s))

    # 3. SymmetricProperty: berinteraksiDengan (hanya antar ZatAktif)
    for s, o in graph.subject_objects(OBAT.berinteraksiDengan):
        if s != o:
            to_add.append((o, OBAT.berinteraksiDengan, s))

    # 4. Symmetric + TransitiveProperty: memilikiEfekSamaDengan (tanpa self-loop)
    equiv_adj: dict[URIRef, set[URIRef]] = {}
    for s, o in graph.subject_objects(OBAT.memilikiEfekSamaDengan):
        if isinstance(s, URIRef) and isinstance(o, URIRef) and s != o:
            equiv_adj.setdefault(s, set()).add(o)
            equiv_adj.setdefault(o, set()).add(s)
    visited_equiv: set[URIRef] = set()
    for node in list(equiv_adj.keys()):
        if node in visited_equiv:
            continue
        comp: list[URIRef] = []
        stack = [node]
        visited_equiv.add(node)
        while stack:
            cur = stack.pop()
            comp.append(cur)
            for nxt in equiv_adj.get(cur, ()):
                if nxt not in visited_equiv:
                    visited_equiv.add(nxt)
                    stack.append(nxt)
        if len(comp) > 1:
            for a in comp:
                for b in comp:
                    if a != b:
                        to_add.append((a, OBAT.memilikiEfekSamaDengan, b))

    # 5. PropertyChainAxiom: Obat -> KomposisiZat -> ZatAktif => mengandungZatAktif
    for obat_u, komp_u in graph.subject_objects(OBAT.memilikiKomposisi):
        for zat_u in graph.objects(komp_u, OBAT.merujukZatAktif):
            to_add.append((obat_u, OBAT.mengandungZatAktif, zat_u))
            for atc_u in graph.objects(zat_u, OBAT.memilikiKodeATC):
                to_add.append((obat_u, OBAT.memilikiKelasATC, atc_u))
            for fc_u in graph.objects(zat_u, OBAT.memilikiKelasFarmakologi):
                to_add.append((obat_u, OBAT.tergolongFarmakologi, fc_u))

    for triple in to_add:
        graph.add(triple)

    # Pastikan tidak ada generalized RDF triple atau self-loop yang melanggar Fuseki
    invalid_triples = [
        t
        for t in graph
        if not isinstance(t[0], (URIRef, BNode))
        or not isinstance(t[1], URIRef)
        or (t[1] == OBAT.memilikiEfekSamaDengan and t[0] == t[2])
    ]
    for t in invalid_triples:
        graph.remove(t)
    return graph


def build_named_graphs_dataset(
    schema_path: Path,
    drugs_json_path: Path,
) -> tuple[Graph, Dataset, int, int, int]:
    """Membangun graf asserted IONI-ID murni dan RDF Dataset (TriG) dengan Named Graphs terpisah (P7 & P12).

    Named Graphs:
      - data:gSchema   : Skema ontologi OWL 2 RL + taksonomi SKOS
      - data:gIONI     : Fakta asserted 100 obat terkurasi IONI-ID (sebelum reasoning)
      - data:gInferred : Triple hasil inferensi murni (closure - asserted) dari OWLRL_Semantics
    """
    schema_graph = Graph()
    schema_graph.parse(str(schema_path), format="turtle")

    asserted_graph, deferred_same_as = build_graph(
        schema_path,
        drugs_json_path,
        openfda_catalog_path=None,
        max_openfda_drugs=0,
        curated_sources_filter={"IONI-ID"},
    )
    asserted_triples = set(asserted_graph)

    closure_graph = Graph()
    for prefix, ns in asserted_graph.namespaces():
        closure_graph.bind(prefix, ns)
    for t in asserted_triples:
        closure_graph.add(t)

    reasoning_mode = "owlrl" if owlrl is not None else "fast"
    run_reasoning(closure_graph, mode=reasoning_mode)
    inferred_only_triples = set(closure_graph) - asserted_triples

    # Tambahkan owl:sameAs DBpedia pasca-reasoning ke asserted_graph & gIONI
    for subj, ext_uri in deferred_same_as:
        asserted_graph.add((subj, OWL.sameAs, ext_uri))

    schema_triples = set(schema_graph)
    ioni_instance_triples = set(asserted_graph) - schema_triples

    ds = Dataset()
    ds.bind("obat", OBAT)
    ds.bind("data", DATA)
    ds.bind("owl", OWL)
    ds.bind("rdf", RDF)
    ds.bind("rdfs", RDFS)
    ds.bind("xsd", XSD)
    ds.bind("skos", SKOS)
    ds.bind("dc", DC)
    ds.bind("dct", DCTERMS)
    ds.bind("prov", PROV)
    ds.bind("schema", SCHEMA)

    g_schema = ds.graph(DATA.gSchema)
    for t in schema_triples:
        g_schema.add(t)

    g_ioni = ds.graph(DATA.gIONI)
    for t in ioni_instance_triples:
        g_ioni.add(t)

    g_inferred = ds.graph(DATA.gInferred)
    for t in inferred_only_triples:
        g_inferred.add(t)

    # Metadata provenance Named Graphs pada default graph (P7 & P12)
    default_g = ds.default_graph
    default_g.add((DATA.gSchema, DCTERMS.title, Literal("Skema Ontologi OWL 2 RL & Taksonomi SKOS MediFinder v3.0", lang="id")))
    default_g.add((DATA.gSchema, DCTERMS.creator, Literal("Tim MediFinder Semantic Web")))
    default_g.add((DATA.gIONI, DCTERMS.title, Literal("Graf Asserted 100 Obat Esensial Indonesia (IONI-ID)", lang="id")))
    default_g.add((DATA.gIONI, PROV.wasDerivedFrom, IONI_SOURCE_URI))
    default_g.add((DATA.gInferred, DCTERMS.title, Literal("Graf Hasil Inferensi OWL 2 RL (Closure dikurangi Asserted)", lang="id")))
    default_g.add((DATA.gInferred, PROV.wasDerivedFrom, DATA.gSchema))
    default_g.add((DATA.gInferred, PROV.wasDerivedFrom, DATA.gIONI))
    default_g.add((DATA.gInferred, DC.description, Literal(f"Materialisasi inferensi mode={reasoning_mode} ({len(inferred_only_triples)} triple baru)", lang="id")))

    return asserted_graph, ds, len(asserted_triples), len(closure_graph), len(inferred_only_triples)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build & infer MediFinder v3 RDF Knowledge Graph")
    parser.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA_PATH)
    parser.add_argument("--input", type=Path, default=DEFAULT_JSON_PATH)
    parser.add_argument("--openfda", type=Path, default=DEFAULT_OPENFDA_PATH)
    parser.add_argument("--max-openfda", type=int, default=-1, help="Jumlah obat OpenFDA yang digabung ke KG (0 = nonaktif, -1 = semua)")
    parser.add_argument("--reasoning", choices=["fast", "owlrl"], default="fast")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    parser.add_argument("--asserted-output", type=Path, default=DEFAULT_ASSERTED_PATH)
    parser.add_argument("--trig-output", type=Path, default=DEFAULT_TRIG_PATH)
    parser.add_argument("--skip-named-graphs", action="store_true", help="Lewati pembuatan obat_asserted.ttl dan obat_dataset.trig")
    args = parser.parse_args()

    if not args.schema.exists():
        print(f"ERROR: Skema OWL tidak ditemukan: {args.schema}", file=sys.stderr)
        return 1
    if not args.input.exists():
        print(f"ERROR: Dataset JSON tidak ditemukan: {args.input}", file=sys.stderr)
        return 1

    t0 = time.time()
    graph, deferred_same_as = build_graph(
        args.schema,
        args.input,
        openfda_catalog_path=args.openfda if args.openfda.exists() else None,
        max_openfda_drugs=args.max_openfda,
    )
    before_count = len(graph)
    run_reasoning(graph, mode=args.reasoning)

    # Tambahkan tautan owl:sameAs DBpedia pasca-reasoning agar tidak menggabungkan sediaan berbeda
    for subj, ext_uri in deferred_same_as:
        graph.add((subj, OWL.sameAs, ext_uri))

    after_count = len(graph)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    graph.serialize(destination=str(args.output), format="turtle")

    if not args.skip_named_graphs:
        asserted_ioni, trig_ds, a_cnt, c_cnt, inf_cnt = build_named_graphs_dataset(
            args.schema,
            args.input,
        )
        args.asserted_output.parent.mkdir(parents=True, exist_ok=True)
        asserted_ioni.serialize(destination=str(args.asserted_output), format="turtle")
        args.trig_output.parent.mkdir(parents=True, exist_ok=True)
        trig_ds.serialize(destination=str(args.trig_output), format="trig")
        print(
            f"NAMED GRAPHS & ASSERTED/INFERRED (IONI-ID): "
            f"asserted={a_cnt} | closure={c_cnt} | inferred={inf_cnt}"
        )
        print(f"  - Output Asserted Turtle        : {args.asserted_output}")
        print(f"  - Output Named Graphs TriG      : {args.trig_output}")

    drug_count = len(set(graph.subjects(RDF.type, SCHEMA.Drug)))
    zat_as_drug = [s for s in graph.subjects(RDF.type, SCHEMA.Drug) if "/zat_" in str(s)]
    self_loops = [
        (s, o) for s, o in graph.subject_objects(OBAT.memilikiEfekSamaDengan) if s == o
    ]
    inter_nodes = len(set(graph.subjects(RDF.type, OBAT.InteraksiObat)))
    poly_nodes = len(set(graph.subjects(RDF.type, OBAT.PolaPolifarmasi)))
    atc_nodes = len(set(graph.subjects(RDF.type, OBAT.KodeATC)))
    demo_nodes = len(set(graph.subjects(RDF.type, OBAT.ProfilEfekSampingDemografis)))

    print(f"KNOWLEDGE GRAPH v3 SUKSES ({time.time() - t0:.2f}s, mode={args.reasoning}):")
    print(f"  - Triple sebelum reasoning      : {before_count}")
    print(f"  - Triple setelah reasoning      : {after_count}")
    print(f"  - Total entitas schema:Drug     : {drug_count} (phantom zat_*: {len(zat_as_drug)})")
    print(f"  - Self-loop memilikiEfekSama    : {len(self_loops)}")
    print(f"  - Node InteraksiObat (IONI+SPL) : {inter_nodes}")
    print(f"  - Node PolaPolifarmasi (FAERS)  : {poly_nodes}")
    print(f"  - Node Hierarki WHO ATC (SKOS)  : {atc_nodes}")
    print(f"  - Node Profil Demografis FAERS  : {demo_nodes}")
    print(f"  - Output Turtle                 : {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
