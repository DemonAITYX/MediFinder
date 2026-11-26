from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from rdflib import BNode, Dataset, Graph, Namespace, URIRef
from rdflib.namespace import OWL, RDF, RDFS, SKOS

BASE_DIR = Path(__file__).resolve().parents[1]
ONTOLOGY_DIR = BASE_DIR / "ontology"
SCHEMA_PATH = ONTOLOGY_DIR / "obat_schema.owl"
INFERRED_PATH = ONTOLOGY_DIR / "obat_inferred.ttl"
ASSERTED_PATH = ONTOLOGY_DIR / "obat_asserted.ttl"
TRIG_PATH = ONTOLOGY_DIR / "obat_dataset.trig"
DRUGS_JSON_PATH = BASE_DIR / "data" / "processed" / "drugs.json"

OBAT = Namespace("http://medifinder.org/ontology/obat#")
DATA = Namespace("http://medifinder.org/resource/obat/")
SCHEMA = Namespace("https://schema.org/")
ERR = Namespace("http://www.daml.org/2002/03/agents/agent-ont#")

REQUIRED_CLASSES = [
    OBAT.Obat,
    OBAT.ZatAktif,
    OBAT.Penyakit,
    OBAT.EfekSamping,
    OBAT.KelasTerapi,
    OBAT.KodeATC,
    OBAT.KelasFarmakologi,
    OBAT.KomposisiZat,
    OBAT.InteraksiObat,
    OBAT.PolaPolifarmasi,
    OBAT.ProfilEfekSamping,
]

REQUIRED_OBJECT_PROPERTIES = [
    OBAT.mengandungZatAktif,
    OBAT.mengobatiPenyakit,
    OBAT.diobatiOleh,
    OBAT.memilikiEfekSamping,
    OBAT.termasukKelasTerapi,
    OBAT.berinteraksiDengan,
    OBAT.memilikiEfekSamaDengan,
]


def _slugify(text: str) -> str:
    import re

    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "item"


def validate_schema(schema_path: Path) -> list[str]:
    errors: list[str] = []
    g = Graph()
    g.parse(str(schema_path), format="turtle")

    # 1. Cek deklarasi kelas wajib & subclass
    for cls in REQUIRED_CLASSES:
        if (cls, RDF.type, OWL.Class) not in g:
            errors.append(f"Class wajib tidak ditemukan di skema: {cls}")

    if (OBAT.Obat, RDFS.subClassOf, SCHEMA.Drug) not in g:
        errors.append("obat:Obat wajib rdfs:subClassOf schema:Drug")
    if (OBAT.ZatAktif, RDFS.subClassOf, SCHEMA.Substance) not in g:
        errors.append("obat:ZatAktif wajib rdfs:subClassOf schema:Substance")
    if (OBAT.KelasTerapi, RDFS.subClassOf, SKOS.Concept) not in g:
        errors.append("obat:KelasTerapi wajib rdfs:subClassOf skos:Concept")

    # 2. Cek object properties & aksioma OWL 2 RL
    for prop in REQUIRED_OBJECT_PROPERTIES:
        if (prop, RDF.type, OWL.ObjectProperty) not in g:
            errors.append(f"ObjectProperty wajib tidak ditemukan di skema: {prop}")

    if (OBAT.mengobatiPenyakit, OWL.inverseOf, OBAT.diobatiOleh) not in g:
        errors.append("obat:mengobatiPenyakit wajib owl:inverseOf obat:diobatiOleh")
    if (OBAT.berinteraksiDengan, RDF.type, OWL.SymmetricProperty) not in g:
        errors.append("obat:berinteraksiDengan wajib bertipe owl:SymmetricProperty")
    if (OBAT.memilikiEfekSamaDengan, RDF.type, OWL.SymmetricProperty) not in g:
        errors.append("obat:memilikiEfekSamaDengan wajib bertipe owl:SymmetricProperty")
    if (OBAT.memilikiEfekSamaDengan, RDF.type, OWL.TransitiveProperty) not in g:
        errors.append("obat:memilikiEfekSamaDengan wajib bertipe owl:TransitiveProperty")

    # 3. Cek cakupan sinonim skos:altLabel & hierarki SKOS KelasTerapi terhadap drugs.json
    if DRUGS_JSON_PATH.exists():
        drugs = json.loads(DRUGS_JSON_PATH.read_text(encoding="utf-8"))
        missing_alt: list[str] = []
        for ind in sorted({i for d in drugs for i in d.get("indications", [])}):
            ind_uri = DATA[f"penyakit_{_slugify(ind)}"]
            if not list(g.objects(ind_uri, SKOS.altLabel)):
                missing_alt.append(ind)
        if missing_alt:
            errors.append(
                f"Penyakit katalog IONI belum memiliki skos:altLabel di skema ({len(missing_alt)}): {missing_alt}"
            )

        missing_broader: list[str] = []
        for cls_name in sorted({d["therapeutic_class"] for d in drugs if d.get("therapeutic_class")}):
            cls_uri = DATA[f"kelas_{_slugify(cls_name)}"]
            if not list(g.objects(cls_uri, SKOS.broader)):
                missing_broader.append(cls_name)
        if missing_broader:
            errors.append(
                f"KelasTerapi katalog IONI belum memiliki skos:broader ({len(missing_broader)}): {missing_broader}"
            )

    print(f"[SCHEMA OK] {schema_path.name}: {len(g)} triples")
    return errors


def validate_inferred_graph(inferred_path: Path) -> list[str]:
    errors: list[str] = []
    g = Graph()
    g.parse(str(inferred_path), format="turtle")

    # 1. Zero generalized RDF (wajib aman untuk Apache Jena Fuseki)
    bad_triples = [
        t for t in g if not isinstance(t[0], (URIRef, BNode)) or not isinstance(t[1], URIRef)
    ]
    if bad_triples:
        errors.append(f"Ditemukan {len(bad_triples)} generalized RDF triple yang tidak valid untuk Fuseki.")

    # 2. Disjointness: Obat vs ZatAktif & zero phantom zat_* sebagai schema:Drug
    drugs = set(g.subjects(RDF.type, SCHEMA.Drug))
    obats = set(g.subjects(RDF.type, OBAT.Obat))
    zats = set(g.subjects(RDF.type, OBAT.ZatAktif))
    overlap = obats & zats
    if overlap:
        errors.append(f"Pelanggaran disjointness: {len(overlap)} entitas bertipe Obat sekaligus ZatAktif.")
    phantom_zats = [s for s in drugs if "/zat_" in str(s)]
    if phantom_zats:
        errors.append(f"Ditemukan {len(phantom_zats)} entitas phantom zat_* bertipe schema:Drug.")

    # 3. Zero self-loop memilikiEfekSamaDengan & simetri
    self_loops = [(s, o) for s, o in g.subject_objects(OBAT.memilikiEfekSamaDengan) if s == o]
    if self_loops:
        errors.append(f"Ditemukan {len(self_loops)} self-loop pada obat:memilikiEfekSamaDengan.")

    asym_inter = [
        (s, o)
        for s, o in g.subject_objects(OBAT.berinteraksiDengan)
        if (o, OBAT.berinteraksiDengan, s) not in g
    ]
    if asym_inter:
        errors.append(f"Ditemukan {len(asym_inter)} relasi obat:berinteraksiDengan yang tidak simetris.")

    missing_inv = [
        (s, o)
        for s, o in g.subject_objects(OBAT.mengobatiPenyakit)
        if (o, OBAT.diobatiOleh, s) not in g
    ]
    if missing_inv:
        errors.append(f"Ditemukan {len(missing_inv)} relasi mengobatiPenyakit tanpa invers diobatiOleh.")

    # 4. Simetri & bebas siklus pada hierarki SKOS (skos:broader <-> skos:narrower)
    missing_narrower = [
        (s, o) for s, o in g.subject_objects(SKOS.broader) if (o, SKOS.narrower, s) not in g
    ]
    if missing_narrower:
        errors.append(f"Ditemukan {len(missing_narrower)} relasi skos:broader tanpa invers skos:narrower.")

    # Deteksi siklus skos:broader
    broader_map: dict[URIRef, set[URIRef]] = {}
    for s, o in g.subject_objects(SKOS.broader):
        if isinstance(s, URIRef) and isinstance(o, URIRef):
            broader_map.setdefault(s, set()).add(o)
    for start in broader_map:
        seen = {start}
        stack = list(broader_map[start])
        while stack:
            cur = stack.pop()
            if cur == start:
                errors.append(f"Siklus SKOS terdeteksi pada skos:broader mulai dari {start}")
                break
            if cur not in seen:
                seen.add(cur)
                stack.extend(broader_map.get(cur, ()))

    # 5. SPARQL competency questions (sinonim awam & hierarki kelas terapi)
    competency_terms = ["Panas Tinggi", "Tipes", "Asam Urat", "ISK", "Asma"]
    for term in competency_terms:
        q = f"""
        PREFIX obat: <http://medifinder.org/ontology/obat#>
        PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
        SELECT (COUNT(DISTINCT ?drug) AS ?cnt) WHERE {{
            ?drug obat:mengobatiPenyakit ?p .
            ?p skos:altLabel ?alt .
            FILTER(LCASE(STR(?alt)) = LCASE("{term}"))
        }}
        """
        rows = list(g.query(q))
        cnt = int(rows[0][0]) if rows else 0
        if cnt == 0:
            errors.append(f"SPARQL competency query gagal: tidak ada obat untuk sinonim '{term}'.")

    q_hier = """
    PREFIX obat: <http://medifinder.org/ontology/obat#>
    PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
    SELECT (COUNT(DISTINCT ?drug) AS ?cnt) WHERE {
        ?drug obat:termasukKelasTerapi/skos:broader+ <http://medifinder.org/resource/obat/kelas_top_antibiotik> .
    }
    """
    antibiotic_cnt = int(list(g.query(q_hier))[0][0])
    if antibiotic_cnt == 0:
        errors.append("SPARQL Property Path SKOS gagal: tidak ada obat di bawah kelas_top_antibiotik.")

    ioni_drugs = [
        s for s, o in g.subject_objects(OBAT.sumberKatalog) if str(o) == "IONI-ID"
    ]
    fda_spl_id_drugs = [
        s for s, o in g.subject_objects(OBAT.sumberKatalog) if str(o) == "FDA-SPL-ID"
    ]
    all_id_drugs = ioni_drugs + fda_spl_id_drugs
    id_with_moa = [s for s in all_id_drugs if list(g.objects(s, OBAT.mekanismeKerjaID))]
    if len(ioni_drugs) < 100:
        errors.append(f"Katalog IONI-ID seharusnya memiliki >= 100 obat, ditemukan: {len(ioni_drugs)}.")
    if len(id_with_moa) < len(all_id_drugs):
        errors.append(
            f"Ada obat Indonesia tanpa obat:mekanismeKerjaID ({len(id_with_moa)}/{len(all_id_drugs)})."
        )

    penyakit_with_alt = len(
        {s for s in g.subjects(RDF.type, OBAT.Penyakit) if list(g.objects(s, SKOS.altLabel))}
    )
    kelas_with_broader = len(
        {s for s in g.subjects(RDF.type, OBAT.KelasTerapi) if list(g.objects(s, SKOS.broader))}
    )

    print(f"[GRAPH OK] {inferred_path.name}: {len(g)} triples")
    print(
        f"  - Total schema:Drug           : {len(drugs)} "
        f"(IONI-ID: {len(ioni_drugs)}, FDA-SPL-ID: {len(fda_spl_id_drugs)}, "
        f"MoA-ID: {len(id_with_moa)}/{len(all_id_drugs)}, phantom zat_*: {len(phantom_zats)})"
    )
    print(f"  - Penyakit dengan skos:altLbl : {penyakit_with_alt}")
    print(f"  - KelasTerapi ber-hierarki    : {kelas_with_broader}")
    print(f"  - Obat bawah Top Antibiotik   : {antibiotic_cnt}")
    return errors


def validate_trig_dataset(trig_path: Path) -> list[str]:
    """Memvalidasi Named Graphs dataset TriG (data:gSchema, data:gIONI, data:gInferred)."""
    errors: list[str] = []
    if not trig_path.exists():
        errors.append(f"File Named Graphs TriG tidak ditemukan: {trig_path}")
        return errors

    ds = Dataset()
    ds.parse(str(trig_path), format="trig")
    expected_graphs = [DATA.gSchema, DATA.gIONI, DATA.gInferred]
    counts: dict[str, int] = {}
    for g_uri in expected_graphs:
        cnt = len(ds.graph(g_uri))
        counts[str(g_uri).rsplit("/", 1)[-1]] = cnt
        if cnt == 0:
            errors.append(f"Named Graph wajib kosong atau tidak ditemukan di {trig_path.name}: {g_uri}")

    print(
        f"[TRIG OK] {trig_path.name}: "
        + ", ".join(f"{k}={v}" for k, v in counts.items())
    )
    return errors


def validate_owlrl_reasoning() -> list[str]:
    """Memverifikasi full owlrl.DeductiveClosure(OWLRL_Semantics) pada katalog IONI (P12: asserted vs inferred, owl:Nothing, & ERR.ErrorMessage)."""
    errors: list[str] = []
    if str(ONTOLOGY_DIR) not in sys.path:
        sys.path.insert(0, str(ONTOLOGY_DIR))
    from build_knowledge_graph import build_graph, run_reasoning

    g, _ = build_graph(
        SCHEMA_PATH,
        DRUGS_JSON_PATH,
        openfda_catalog_path=None,
        max_openfda_drugs=0,
        curated_sources_filter={"IONI-ID"},
    )
    asserted_triples = set(g)
    before = len(asserted_triples)
    run_reasoning(g, mode="owlrl")
    after = len(g)
    inferred_only = len(set(g) - asserted_triples)

    if inferred_only <= 0:
        errors.append(f"Reasoning owlrl tidak menghasilkan triple baru ({before} -> {after}).")

    # 1. Cek owl:Nothing (inkonsistensi ontologi)
    inconsistent = list(g.subjects(RDF.type, OWL.Nothing))
    if inconsistent:
        errors.append(f"Inkonsistensi OWL 2 RL terdeteksi (rdf:type owl:Nothing): {inconsistent[:5]}")

    # 2. Cek ERR.ErrorMessage sesuai Pertemuan 12 Demo D (agent-ont#ErrorMessage)
    err_nodes = list(g.subjects(RDF.type, ERR.ErrorMessage))
    if err_nodes:
        msgs = [
            str(msg)
            for node in err_nodes[:5]
            for msg in g.objects(node, ERR.error)
        ]
        errors.append(
            f"Inkonsistensi owlrl ERR.ErrorMessage terdeteksi ({len(err_nodes)} pesan): {msgs}"
        )

    print(
        f"[OWLRL OK] Curated IONI graph: Asserted={before} | Closure={after} | "
        f"Inferred={inferred_only} | owl:Nothing=0 | ERR.ErrorMessage=0"
    )
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Validasi Skema OWL 2 RL, SKOS, dan Knowledge Graph MediFinder")
    parser.add_argument("--schema", type=Path, default=SCHEMA_PATH)
    parser.add_argument("--inferred", type=Path, default=INFERRED_PATH)
    parser.add_argument("--trig", type=Path, default=TRIG_PATH)
    parser.add_argument("--test-owlrl", action="store_true", help="Uji full owlrl OWLRL_Semantics pada subset IONI")
    args = parser.parse_args()

    errors: list[str] = []
    errors.extend(validate_schema(args.schema))
    errors.extend(validate_inferred_graph(args.inferred))
    if args.trig.exists():
        errors.extend(validate_trig_dataset(args.trig))
    if args.test_owlrl:
        errors.extend(validate_owlrl_reasoning())

    if errors:
        print("\nVALIDASI ONTOLOGI GAGAL:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print("\nSELURUH VALIDASI ONTOLOGI LULUS.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
