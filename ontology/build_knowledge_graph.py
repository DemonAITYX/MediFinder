from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import owlrl
from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.namespace import DC, OWL, RDF, RDFS, SKOS, XSD

BASE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_SCHEMA_PATH = BASE_DIR / "ontology" / "obat_schema.owl"
DEFAULT_JSON_PATH = BASE_DIR / "data" / "processed" / "drugs.json"
DEFAULT_OUTPUT_PATH = BASE_DIR / "ontology" / "obat_inferred.ttl"

OBAT = Namespace("http://medifinder.org/ontology/obat#")
DATA = Namespace("http://medifinder.org/resource/obat/")
SCHEMA = Namespace("https://schema.org/")


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "item"


def build_graph(schema_path: Path, drugs_json_path: Path) -> Graph:
    """Memuat skema OWL 2 RL dan memetakan dataset drugs.json ke triple RDF."""
    g = Graph()
    g.bind("obat", OBAT)
    g.bind("data", DATA)
    g.bind("owl", OWL)
    g.bind("rdf", RDF)
    g.bind("rdfs", RDFS)
    g.bind("xsd", XSD)
    g.bind("skos", SKOS)
    g.bind("dc", DC)
    g.bind("schema", SCHEMA)

    g.parse(str(schema_path), format="turtle")

    with drugs_json_path.open("r", encoding="utf-8") as f:
        drugs: list[dict[str, Any]] = json.load(f)

    drug_uris_by_name: dict[str, URIRef] = {}
    drugs_by_class: dict[str, list[URIRef]] = {}

    for item in drugs:
        drug_uri = DATA[item["drug_id"]]
        drug_uris_by_name[item["generic_name"].lower()] = drug_uri
        for ing in item["active_ingredients"]:
            drug_uris_by_name.setdefault(ing["name"].lower(), drug_uri)

        g.add((drug_uri, RDF.type, OBAT.Obat))
        g.add((drug_uri, RDF.type, SCHEMA.Drug))
        g.add((drug_uri, RDFS.label, Literal(item["generic_name"], lang="id")))
        g.add((drug_uri, SCHEMA.description, Literal(item["description"], lang="id")))

        for brand in item["brand_names"]:
            g.add((drug_uri, OBAT.namaDagang, Literal(brand)))

        for ing in item["active_ingredients"]:
            ing_uri = DATA[f"zat_{slugify(ing['name'])}"]
            g.add((ing_uri, RDF.type, OBAT.ZatAktif))
            g.add((ing_uri, RDFS.label, Literal(ing["name"], lang="id")))
            g.add((ing_uri, OBAT.kekuatanZatAktif, Literal(ing["strength"])))
            g.add((drug_uri, OBAT.mengandungZatAktif, ing_uri))

        tclass_name = item["therapeutic_class"]
        tclass_uri = DATA[f"kelas_{slugify(tclass_name)}"]
        g.add((tclass_uri, RDF.type, OBAT.KelasTerapi))
        g.add((tclass_uri, RDF.type, SKOS.Concept))
        g.add((tclass_uri, RDFS.label, Literal(tclass_name, lang="id")))
        g.add((tclass_uri, SKOS.prefLabel, Literal(tclass_name, lang="id")))
        g.add((tclass_uri, SKOS.inScheme, DATA.SkemaTaksonomiMediFinder))
        g.add((drug_uri, OBAT.termasukKelasTerapi, tclass_uri))
        drugs_by_class.setdefault(tclass_name, []).append(drug_uri)

        for ind in item["indications"]:
            ind_uri = DATA[f"penyakit_{slugify(ind)}"]
            g.add((ind_uri, RDF.type, OBAT.Penyakit))
            g.add((ind_uri, RDF.type, SKOS.Concept))
            g.add((ind_uri, RDFS.label, Literal(ind, lang="id")))
            g.add((ind_uri, SKOS.prefLabel, Literal(ind, lang="id")))
            g.add((drug_uri, OBAT.mengobatiPenyakit, ind_uri))
            g.add((drug_uri, OBAT.memilikiIndikasi, ind_uri))

        dosage = item["dosage"]
        g.add((drug_uri, OBAT.dosisDewasa, Literal(dosage["adult"])))
        g.add((drug_uri, OBAT.dosisAnak, Literal(dosage["pediatric"])))
        g.add((drug_uri, OBAT.dosisMaksimalHarian, Literal(dosage["max_daily_dose"])))
        g.add((drug_uri, OBAT.rutePemberian, Literal(dosage["administration_route"])))

        for idx, se in enumerate(item["side_effects"]):
            se_uri = DATA[f"efek_{slugify(se['effect'])}"]
            g.add((se_uri, RDF.type, OBAT.EfekSamping))
            g.add((se_uri, RDFS.label, Literal(se["effect"], lang="id")))
            g.add((se_uri, OBAT.frekuensiEfekSamping, Literal(se["frequency"])))
            g.add((drug_uri, OBAT.memilikiEfekSamping, se_uri))
            if idx == 0:
                g.add((drug_uri, OBAT.efekSamping, Literal(se["effect"])))
            else:
                g.add((drug_uri, OBAT.efekSampingSekunder, Literal(se["effect"])))

        dc_meta = item["dublin_core"]
        g.add((drug_uri, DC.title, Literal(dc_meta["dc_title"], lang="id")))
        g.add((drug_uri, DC.source, Literal(dc_meta["dc_source"])))
        g.add((drug_uri, DC.publisher, Literal(dc_meta["dc_publisher"])))
        g.add((drug_uri, DC.date, Literal(dc_meta["dc_date"], datatype=XSD.date)))
        g.add((drug_uri, DC.language, Literal(dc_meta["dc_language"])))

        fp = item.get("farmaplus_profile")
        if fp:
            g.add((drug_uri, OBAT.golonganObat, Literal(fp["drug_category"])))
            g.add((drug_uri, OBAT.bentukSediaan, Literal(fp["dosage_form"])))
            g.add((drug_uri, OBAT.kemasan, Literal(fp["packaging"])))
            g.add((drug_uri, OBAT.hargaHET, Literal(int(fp["het_price_idr"]), datatype=XSD.integer)))
            g.add((drug_uri, OBAT.wajibResep, Literal(bool(fp["requires_prescription"]), datatype=XSD.boolean)))

        ext = item.get("external_links")
        if ext:
            if ext.get("drugbank_url"):
                g.add((drug_uri, RDFS.seeAlso, URIRef(ext["drugbank_url"])))
            if ext.get("drugbank_id"):
                g.add((drug_uri, OBAT.drugbankId, Literal(ext["drugbank_id"])))
            if ext.get("atc_code"):
                g.add((drug_uri, OBAT.kodeATC, Literal(ext["atc_code"])))
            if ext.get("cas_number"):
                g.add((drug_uri, OBAT.nomorCAS, Literal(ext["cas_number"])))
            if ext.get("bioavailability"):
                g.add((drug_uri, OBAT.bioavailabilitas, Literal(ext["bioavailability"])))
            if ext.get("elimination_half_life"):
                g.add((drug_uri, OBAT.waktuParuhEliminasi, Literal(ext["elimination_half_life"])))

    # Relasi interaksi antar obat dan kesamaan kelas terapi
    for item in drugs:
        drug_uri = DATA[item["drug_id"]]
        for inter in item["interactions"]:
            target_name = inter["interacting_drug_or_ingredient"]
            target_uri = drug_uris_by_name.get(target_name.lower())
            if target_uri is None:
                target_uri = DATA[f"zat_{slugify(target_name)}"]
                g.add((target_uri, RDF.type, OBAT.ZatAktif))
                g.add((target_uri, RDFS.label, Literal(target_name, lang="id")))
            g.add((drug_uri, OBAT.berinteraksiDengan, target_uri))
            g.add(
                (
                    drug_uri,
                    OBAT.catatanInteraksi,
                    Literal(f"{target_name} ({inter['severity']}): {inter['description']}"),
                )
            )

    for uri_list in drugs_by_class.values():
        if len(uri_list) > 1:
            for i in range(len(uri_list) - 1):
                g.add((uri_list[i], OBAT.memilikiEfekSamaDengan, uri_list[i + 1]))

    return g


def run_reasoning(graph: Graph) -> Graph:
    """Menjalankan OWL 2 RL DeductiveClosure menggunakan owlrl dan menyaring generalized RDF."""
    owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(graph)
    # Jena Fuseki mewajibkan RDF 1.1 strict: subject harus URIRef/BNode dan predicate harus URIRef
    invalid_triples = [
        triple
        for triple in graph
        if not isinstance(triple[0], (URIRef, BNode))
        or not isinstance(triple[1], URIRef)
    ]
    for triple in invalid_triples:
        graph.remove(triple)
    return graph


def main() -> int:
    parser = argparse.ArgumentParser(description="Build & infer MediFinder RDF Knowledge Graph")
    parser.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA_PATH)
    parser.add_argument("--input", type=Path, default=DEFAULT_JSON_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    args = parser.parse_args()

    if not args.schema.exists():
        print(f"ERROR: Skema OWL tidak ditemukan: {args.schema}", file=sys.stderr)
        return 1
    if not args.input.exists():
        print(f"ERROR: Dataset JSON tidak ditemukan: {args.input}", file=sys.stderr)
        return 1

    graph = build_graph(args.schema, args.input)
    before_count = len(graph)
    run_reasoning(graph)

    # Tambahkan tautan owl:sameAs ke DBpedia setelah reasoning agar owlrl tidak menggabungkan dua sediaan berbeda
    with args.input.open("r", encoding="utf-8") as f:
        drugs_data: list[dict[str, Any]] = json.load(f)
    for item in drugs_data:
        ext = item.get("external_links") or {}
        if ext.get("dbpedia_uri"):
            graph.add((DATA[item["drug_id"]], OWL.sameAs, URIRef(ext["dbpedia_uri"])))

    after_count = len(graph)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    graph.serialize(destination=str(args.output), format="turtle")

    print(f"KNOWLEDGE GRAPH SUKSES:")
    print(f"  - Triple sebelum reasoning : {before_count}")
    print(f"  - Triple setelah owlrl     : {after_count}")
    print(f"  - Output Turtle            : {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
