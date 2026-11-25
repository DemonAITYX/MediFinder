import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import JSONResponse
from lxml import etree

from app.core.config import get_settings
from app.schemas.drug import (
    AtcLevelItem,
    DemographicReactionItem,
    DetailedInteractionItem,
    DosageInfo,
    DrugDetail,
    DrugSearchItem,
    DublinCoreMetadata,
    ExternalLinkedData,
    FaersReactionItem,
    FaersSafetySummary,
    FarmaplusProfile,
    FdaLabelMonograph,
    HealthData,
    InteractionCheckFinding,
    InteractionCheckRequest,
    PaginationMeta,
    PharmacologicClasses,
    PolypharmacyRiskItem,
    ReactionDrugHit,
    RelatedDrugItem,
    RelatedDrugs,
    SparqlAPIResponse,
)
from app.services.sparql_client import (
    FusekiConnectionError,
    FusekiQueryError,
    sparql_client,
)

router = APIRouter(prefix="/api", tags=["drugs"])

SPARQL_PREFIXES = """PREFIX rdf:    <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs:   <http://www.w3.org/2000/01/rdf-schema#>
PREFIX owl:    <http://www.w3.org/2002/07/owl#>
PREFIX skos:   <http://www.w3.org/2004/02/skos/core#>
PREFIX dc:     <http://purl.org/dc/elements/1.1/>
PREFIX schema: <https://schema.org/>
PREFIX obat:   <http://medifinder.org/ontology/obat#>
"""

SEVERITY_RANK = {
    "Kontraindikasi": 0,
    "Berat": 1,
    "Sedang": 2,
    "Ringan": 3,
}


def _escape_sparql_literal(value: str) -> str:
    """Sanitasi literal string untuk mencegah SPARQL Injection."""
    return (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", " ")
        .replace("\r", " ")
        .strip()
    )


def _extract_id(uri: str) -> str:
    if not uri:
        return ""
    if "#" in uri:
        return uri.rsplit("#", 1)[-1]
    return uri.rstrip("/").rsplit("/", 1)[-1]


def _append_unique(items: list[str], value: str | None) -> None:
    if value and value not in items:
        items.append(value)


def _append_unique_related(
    items: list[RelatedDrugItem],
    uri: str | None,
    name: str | None,
) -> None:
    if not uri:
        return
    drug_id = _extract_id(uri)
    if any(item.uri == uri for item in items):
        return
    items.append(RelatedDrugItem(id=drug_id, uri=uri, name=name or drug_id))


def _parse_int(value: str | None) -> int | None:
    if not value:
        return None
    try:
        return int(float(value))
    except ValueError:
        return None


def _parse_float(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return round(float(value), 2)
    except ValueError:
        return None


def _parse_bool(value: str | None) -> bool | None:
    if not value:
        return None
    low = value.strip().lower()
    if low in ("true", "1"):
        return True
    if low in ("false", "0"):
        return False
    return None


@router.get("/health", response_model=SparqlAPIResponse)
async def health_check() -> SparqlAPIResponse:
    """Mengecek status FastAPI dan konektivitas ke Apache Jena Fuseki."""
    settings = get_settings()
    is_connected, detail = await sparql_client.check_health()
    health_data = HealthData(
        fastapi="ok",
        fuseki="connected" if is_connected else "disconnected",
        fuseki_detail=detail,
        fuseki_endpoint=settings.fuseki_query_endpoint,
    )
    return SparqlAPIResponse(
        status="success" if is_connected else "error",
        data=health_data.model_dump(),
        sparql_query_used=f"GET {settings.fuseki_ping_endpoint}",
    )


@router.get("/drugs/search", response_model=SparqlAPIResponse)
async def search_drugs(
    q: str | None = Query(default=None, description="Nama generik, nama dagang, UNII, ATC, atau keluhan"),
    indication: str | None = Query(
        default=None, description="Penyakit atau indikasi (termasuk skos:altLabel)"
    ),
    active_ingredient: str | None = Query(
        default=None, description="Zat aktif yang terkandung dalam obat"
    ),
    category: str | None = Query(
        default=None, description="Golongan obat Farmaplus / FDA"
    ),
    source: str | None = Query(
        default=None, description="Sumber katalog: IONI-ID atau OpenFDA"
    ),
    atc_prefix: str | None = Query(
        default=None, description="Filter awalan kode WHO ATC (mis. M01A, C09, A10)"
    ),
    pharm_class: str | None = Query(
        default=None, description="Filter kelas farmakologi FDA (EPC / MoA / PE / CS)"
    ),
    sort_by: str = Query(
        default="source_then_name",
        description="Urutan hasil: source_then_name | name | safety_score | faers_reports",
    ),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> SparqlAPIResponse:
    """Mencari obat dengan subquery berpaginasi (anti Cartesian truncation) & urutan Skor Keamanan Empiris."""
    filters: list[str] = []

    if q:
        safe_q = _escape_sparql_literal(q)
        filters.append(
            f'FILTER(CONTAINS(LCASE(STR(?label)), LCASE("{safe_q}")) '
            f'|| (BOUND(?brandName) && CONTAINS(LCASE(STR(?brandName)), LCASE("{safe_q}"))) '
            f'|| (BOUND(?indicationLabel) && CONTAINS(LCASE(STR(?indicationLabel)), LCASE("{safe_q}"))) '
            f'|| (BOUND(?indicationAltLabel) && CONTAINS(LCASE(STR(?indicationAltLabel)), LCASE("{safe_q}"))) '
            f'|| (BOUND(?atcCode) && CONTAINS(LCASE(STR(?atcCode)), LCASE("{safe_q}"))) '
            f'|| (BOUND(?unii) && CONTAINS(LCASE(STR(?unii)), LCASE("{safe_q}"))) '
            f'|| (BOUND(?pharmLabel) && CONTAINS(LCASE(STR(?pharmLabel)), LCASE("{safe_q}"))))'
        )

    if indication:
        safe_ind = _escape_sparql_literal(indication)
        filters.append(
            f'FILTER((BOUND(?indicationLabel) && CONTAINS(LCASE(STR(?indicationLabel)), LCASE("{safe_ind}"))) '
            f'|| (BOUND(?indicationAltLabel) && CONTAINS(LCASE(STR(?indicationAltLabel)), LCASE("{safe_ind}"))))'
        )

    if active_ingredient:
        safe_ing = _escape_sparql_literal(active_ingredient)
        filters.append(
            f'FILTER(BOUND(?ingredientLabel) && CONTAINS(LCASE(STR(?ingredientLabel)), LCASE("{safe_ing}")))'
        )

    if category:
        safe_cat = _escape_sparql_literal(category)
        filters.append(
            f'FILTER(BOUND(?drugCategory) && LCASE(STR(?drugCategory)) = LCASE("{safe_cat}"))'
        )

    if source:
        safe_src = _escape_sparql_literal(source)
        filters.append(
            f'FILTER(BOUND(?catalogSource) && LCASE(STR(?catalogSource)) = LCASE("{safe_src}"))'
        )

    if atc_prefix:
        safe_atc = _escape_sparql_literal(atc_prefix)
        filters.append(
            f'FILTER(BOUND(?atcCode) && STRSTARTS(UCASE(STR(?atcCode)), UCASE("{safe_atc}")))'
        )

    if pharm_class:
        safe_pc = _escape_sparql_literal(pharm_class)
        filters.append(
            f'FILTER(BOUND(?pharmLabel) && CONTAINS(LCASE(STR(?pharmLabel)), LCASE("{safe_pc}")))'
        )

    filter_block = "\n    ".join(filters)

    if sort_by == "safety_score":
        order_clause = "ORDER BY DESC(COALESCE(?safetyScore, 0)) ?label"
    elif sort_by == "faers_reports":
        order_clause = "ORDER BY DESC(COALESCE(?faersReports, 0)) ?label"
    elif sort_by == "name":
        order_clause = "ORDER BY ?label"
    else:
        # Prioritaskan katalog terkurasi Indonesia (IONI-ID) di bagian atas, lalu urut nama
        order_clause = 'ORDER BY IF(STR(?catalogSource) = "IONI-ID", 0, 1) ?label'

    query = f"""{SPARQL_PREFIXES}
SELECT
  ?obat ?label ?catalogSource ?therapeuticClass
  ?drugCategory ?dosageForm ?packaging ?hetPrice ?requiresPrescription
  ?atcCode ?drugbankId ?unii ?rxcui ?safetyScore ?faersReports ?faersFatal
  (GROUP_CONCAT(DISTINCT STR(?brandName); SEPARATOR="||") AS ?brandNames)
  (GROUP_CONCAT(DISTINCT STR(?ingredientLabel); SEPARATOR="||") AS ?ingredients)
  (GROUP_CONCAT(DISTINCT STR(?indicationLabel); SEPARATOR="||") AS ?indications)
  (GROUP_CONCAT(DISTINCT STR(?epcLabel); SEPARATOR="||") AS ?epcClasses)
  (GROUP_CONCAT(DISTINCT STR(?moaLabel); SEPARATOR="||") AS ?moaClasses)
WHERE {{
  {{
    SELECT DISTINCT ?obat ?label ?catalogSource ?safetyScore ?faersReports
    WHERE {{
      ?obat a schema:Drug ;
            rdfs:label ?label .
      OPTIONAL {{ ?obat obat:sumberKatalog ?catalogSource . }}
      OPTIONAL {{ ?obat obat:namaDagang ?brandName . }}
      OPTIONAL {{
        ?obat obat:mengandungZatAktif ?ingredient .
        OPTIONAL {{ ?ingredient rdfs:label ?ingredientLabel . }}
      }}
      OPTIONAL {{
        ?obat (obat:mengobatiPenyakit|obat:memilikiIndikasi) ?indNode .
        OPTIONAL {{ ?indNode rdfs:label ?indicationLabel . }}
        OPTIONAL {{ ?indNode skos:altLabel ?indicationAltLabel . }}
      }}
      OPTIONAL {{ ?obat obat:golonganObat ?drugCategory . }}
      OPTIONAL {{ ?obat obat:kodeATC ?atcCode . }}
      OPTIONAL {{ ?obat obat:kodeUNII ?unii . }}
      OPTIONAL {{ ?obat obat:skorKeamananEmpiris ?safetyScore . }}
      OPTIONAL {{ ?obat obat:jumlahLaporanFAERS ?faersReports . }}
      OPTIONAL {{
        ?obat obat:tergolongFarmakologi ?pharmNode .
        OPTIONAL {{ ?pharmNode rdfs:label ?pharmLabel . }}
      }}
      {filter_block}
    }}
    {order_clause}
    LIMIT {limit}
    OFFSET {offset}
  }}
  OPTIONAL {{ ?obat obat:namaDagang ?brandName . }}
  OPTIONAL {{
    ?obat obat:mengandungZatAktif ?ingredient .
    OPTIONAL {{ ?ingredient rdfs:label ?ingredientLabel . }}
  }}
  OPTIONAL {{
    ?obat (obat:mengobatiPenyakit|obat:memilikiIndikasi) ?indNode .
    OPTIONAL {{ ?indNode rdfs:label ?indicationLabel . }}
  }}
  OPTIONAL {{
    ?obat obat:termasukKelasTerapi ?classNode .
    OPTIONAL {{ ?classNode rdfs:label ?therapeuticClass . }}
  }}
  OPTIONAL {{ ?obat obat:golonganObat ?drugCategory . }}
  OPTIONAL {{ ?obat obat:bentukSediaan ?dosageForm . }}
  OPTIONAL {{ ?obat obat:kemasan ?packaging . }}
  OPTIONAL {{ ?obat obat:hargaHET ?hetPrice . }}
  OPTIONAL {{ ?obat obat:wajibResep ?requiresPrescription . }}
  OPTIONAL {{ ?obat obat:kodeATC ?atcCode . }}
  OPTIONAL {{ ?obat obat:drugbankId ?drugbankId . }}
  OPTIONAL {{ ?obat obat:kodeUNII ?unii . }}
  OPTIONAL {{ ?obat obat:kodeRxCUI ?rxcui . }}
  OPTIONAL {{ ?obat obat:jumlahKasusFatal ?faersFatal . }}
  OPTIONAL {{
    ?obat obat:tergolongFarmakologi ?epcNode .
    ?epcNode a obat:KelasEPC ; rdfs:label ?epcLabel .
  }}
  OPTIONAL {{
    ?obat obat:tergolongFarmakologi ?moaNode .
    ?moaNode a obat:MekanismeKerja ; rdfs:label ?moaLabel .
  }}
}}
GROUP BY
  ?obat ?label ?catalogSource ?therapeuticClass
  ?drugCategory ?dosageForm ?packaging ?hetPrice ?requiresPrescription
  ?atcCode ?drugbankId ?unii ?rxcui ?safetyScore ?faersReports ?faersFatal
{order_clause}
"""

    count_query = f"""{SPARQL_PREFIXES}
SELECT (COUNT(DISTINCT ?obat) AS ?total)
WHERE {{
  ?obat a schema:Drug ;
        rdfs:label ?label .
  OPTIONAL {{ ?obat obat:sumberKatalog ?catalogSource . }}
  OPTIONAL {{ ?obat obat:namaDagang ?brandName . }}
  OPTIONAL {{
    ?obat obat:mengandungZatAktif ?ingredient .
    OPTIONAL {{ ?ingredient rdfs:label ?ingredientLabel . }}
  }}
  OPTIONAL {{
    ?obat (obat:mengobatiPenyakit|obat:memilikiIndikasi) ?indNode .
    OPTIONAL {{ ?indNode rdfs:label ?indicationLabel . }}
    OPTIONAL {{ ?indNode skos:altLabel ?indicationAltLabel . }}
  }}
  OPTIONAL {{ ?obat obat:golonganObat ?drugCategory . }}
  OPTIONAL {{ ?obat obat:kodeATC ?atcCode . }}
  OPTIONAL {{ ?obat obat:kodeUNII ?unii . }}
  OPTIONAL {{
    ?obat obat:tergolongFarmakologi ?pharmNode .
    OPTIONAL {{ ?pharmNode rdfs:label ?pharmLabel . }}
  }}
  {filter_block}
}}
"""

    async def _safe_count() -> list[dict[str, str]]:
        try:
            return await sparql_client.select(count_query)
        except Exception:
            return []

    try:
        rows, count_rows = await asyncio.gather(
            sparql_client.select(query),
            _safe_count(),
        )
    except FusekiConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except FusekiQueryError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    grouped: dict[str, DrugSearchItem] = {}
    for row in rows:
        uri = row.get("obat", "")
        if not uri:
            continue
        if uri not in grouped:
            grouped[uri] = DrugSearchItem(
                id=_extract_id(uri),
                uri=uri,
                name=row.get("label", _extract_id(uri)),
                catalog_source=row.get("catalogSource") or None,
                therapeutic_class=row.get("therapeuticClass") or None,
                drug_category=row.get("drugCategory") or None,
                dosage_form=row.get("dosageForm") or None,
                packaging=row.get("packaging") or None,
                het_price_idr=_parse_int(row.get("hetPrice")),
                requires_prescription=_parse_bool(row.get("requiresPrescription")),
                atc_code=row.get("atcCode") or None,
                drugbank_id=row.get("drugbankId") or None,
                unii=row.get("unii") or None,
                rxcui=row.get("rxcui") or None,
                empirical_safety_score=_parse_float(row.get("safetyScore")),
                faers_report_count=_parse_int(row.get("faersReports")),
                faers_fatal_count=_parse_int(row.get("faersFatal")),
            )
        item = grouped[uri]
        # Dukung baik GROUP_CONCAT maupun baris datar (kompatibilitas unit test)
        for val in (row.get("brandNames") or "").split("||"):
            _append_unique(item.brand_names, val.strip())
        _append_unique(item.brand_names, row.get("brandName"))

        for val in (row.get("ingredients") or "").split("||"):
            _append_unique(item.active_ingredients, val.strip())
        _append_unique(item.active_ingredients, row.get("ingredientLabel"))

        for val in (row.get("indications") or "").split("||"):
            _append_unique(item.indications, val.strip())
        _append_unique(item.indications, row.get("indicationLabel"))

        for val in (row.get("epcClasses") or "").split("||"):
            _append_unique(item.pharmacologic_epc, val.strip())
        for val in (row.get("moaClasses") or "").split("||"):
            _append_unique(item.pharmacologic_moa, val.strip())

        if not item.therapeutic_class and row.get("therapeuticClass"):
            item.therapeutic_class = row["therapeuticClass"]

    parsed_total = (
        _parse_int(count_rows[0].get("total"))
        if count_rows and count_rows[0].get("total")
        else None
    )
    total_count = parsed_total if parsed_total is not None else len(grouped)
    current_page = (offset // limit) + 1
    total_pages = max(1, (total_count + limit - 1) // limit)

    return SparqlAPIResponse(
        status="success",
        data=[item.model_dump() for item in grouped.values()],
        pagination=PaginationMeta(
            total=total_count,
            limit=limit,
            offset=offset,
            page=current_page,
            total_pages=total_pages,
            has_next=offset + len(grouped) < total_count,
            has_prev=offset > 0,
        ),
        sparql_query_used=query,
    )


@router.get("/reactions/search", response_model=SparqlAPIResponse)
async def search_drugs_by_reaction(
    q: str = Query(..., min_length=2, description="Keluhan / gejala efek samping (MedDRA EN atau sinonim ID, mis. insomnia, nausea, mual)"),
    age_group: str | None = Query(default=None, description="Filter usia pasien: anak | dewasa | lansia"),
    sex: str | None = Query(default=None, description="Filter jenis kelamin: laki-laki | perempuan"),
    limit: int = Query(default=30, ge=1, le=100),
) -> SparqlAPIResponse:
    """Pencarian terbalik: mencari daftar obat yang paling sering dilaporkan memicu efek samping tertentu (FAERS + MedDRA)."""
    safe_q = _escape_sparql_literal(q)

    demo_clauses: list[str] = []
    if age_group:
        safe_age = _escape_sparql_literal(age_group.lower())
        demo_clauses.append(f'?prof a obat:ProfilEfekSampingDemografis ; obat:kelompokUsia ?ageGroup . FILTER(LCASE(STR(?ageGroup)) = "{safe_age}")')
    if sex:
        safe_sex = _escape_sparql_literal(sex.lower())
        demo_clauses.append(f'?prof a obat:ProfilEfekSampingDemografis ; obat:jenisKelamin ?sexVal . FILTER(LCASE(STR(?sexVal)) = "{safe_sex}")')

    if not demo_clauses:
        demo_block = 'FILTER NOT EXISTS { ?prof a obat:ProfilEfekSampingDemografis . }'
    else:
        demo_block = "\n  ".join(demo_clauses)

    query = f"""{SPARQL_PREFIXES}
SELECT DISTINCT
  ?obat ?label ?catalogSource ?safetyScore
  ?effLabel ?effAltLabel ?meddraCode ?meddraUri ?wikidataUri
  ?reportCount ?seriousCount ?deathCount ?hospCount ?ageGroup ?sexVal
WHERE {{
  ?obat a schema:Drug ;
        rdfs:label ?label ;
        obat:memilikiProfilEfekSamping ?prof .
  ?prof obat:merujukEfekSamping ?eff ;
        obat:jumlahLaporanFAERS ?reportCount .
  ?eff rdfs:label ?effLabel .
  OPTIONAL {{ ?eff skos:altLabel ?effAltLabel . }}
  OPTIONAL {{ ?eff obat:kodeMedDRA ?meddraCode . }}
  OPTIONAL {{
    ?eff rdfs:seeAlso ?meddraUri .
    FILTER(CONTAINS(STR(?meddraUri), "bioontology.org") || CONTAINS(STR(?meddraUri), "MEDDRA"))
  }}
  OPTIONAL {{ ?eff skos:exactMatch ?wikidataUri . }}
  OPTIONAL {{ ?prof obat:jumlahKasusSerius ?seriousCount . }}
  OPTIONAL {{ ?prof obat:jumlahKasusFatal ?deathCount . }}
  OPTIONAL {{ ?prof obat:jumlahKasusRawatInap ?hospCount . }}
  OPTIONAL {{ ?obat obat:sumberKatalog ?catalogSource . }}
  OPTIONAL {{ ?obat obat:skorKeamananEmpiris ?safetyScore . }}
  {demo_block}
  FILTER(
    CONTAINS(LCASE(STR(?effLabel)), LCASE("{safe_q}"))
    || (BOUND(?effAltLabel) && CONTAINS(LCASE(STR(?effAltLabel)), LCASE("{safe_q}")))
  )
}}
ORDER BY DESC(?reportCount) DESC(?seriousCount) ?label
LIMIT {limit}
"""

    try:
        rows = await sparql_client.select(query)
    except FusekiConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except FusekiQueryError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    seen: set[tuple[str, str]] = set()
    hits: list[ReactionDrugHit] = []
    for row in rows:
        uri = row.get("obat", "")
        eff = row.get("effLabel", "")
        if not uri or not eff:
            continue
        dedup_key = (uri, eff.lower())
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        stratum_parts = [p for p in (row.get("ageGroup"), row.get("sexVal")) if p]
        hits.append(
            ReactionDrugHit(
                drug_id=_extract_id(uri),
                drug_uri=uri,
                drug_name=row.get("label", _extract_id(uri)),
                catalog_source=row.get("catalogSource") or None,
                effect=eff,
                id_label=row.get("effAltLabel") or None,
                meddra_code=row.get("meddraCode") or None,
                meddra_uri=row.get("meddraUri") or None,
                wikidata_uri=row.get("wikidataUri") or None,
                report_count=_parse_int(row.get("reportCount")) or 0,
                serious_count=_parse_int(row.get("seriousCount")) or 0,
                death_count=_parse_int(row.get("deathCount")) or 0,
                hospitalization_count=_parse_int(row.get("hospCount")) or 0,
                empirical_safety_score=_parse_float(row.get("safetyScore")),
                stratum_info=", ".join(stratum_parts) if stratum_parts else None,
            )
        )

    return SparqlAPIResponse(
        status="success",
        data=[h.model_dump() for h in hits],
        sparql_query_used=query,
    )


@router.post("/interactions/check", response_model=SparqlAPIResponse)
async def check_multi_drug_interactions(payload: InteractionCheckRequest) -> SparqlAPIResponse:
    """Multi-Drug Interaction & Polypharmacy Checker (IONI BPOM + OpenFDA Drug Label SPL + FAERS)."""
    cleaned_terms = [_escape_sparql_literal(d) for d in payload.drug_ids if d.strip()]
    if len(cleaned_terms) < 2:
        raise HTTPException(status_code=400, detail="Minimal masukkan 2 obat untuk mengecek interaksi.")

    match_a = " || ".join(
        f'(LCASE(REPLACE(STR(?obatA), "^.*[/#]", "")) = LCASE("{t}") || CONTAINS(LCASE(STR(?labelA)), LCASE("{t}")))'
        for t in cleaned_terms
    )
    match_b = " || ".join(
        f'(LCASE(REPLACE(STR(?obatB), "^.*[/#]", "")) = LCASE("{t}") || CONTAINS(LCASE(STR(?labelB)), LCASE("{t}")))'
        for t in cleaned_terms
    )

    query = f"""{SPARQL_PREFIXES}
SELECT DISTINCT
  ?obatA ?labelA ?obatB ?labelB
  ?kind ?severity ?rolePattern ?desc ?source
  ?coCount ?deathCount ?hospCount ?topReactions
WHERE {{
  ?obatA a schema:Drug ; rdfs:label ?labelA ; obat:mengandungZatAktif ?zatA .
  FILTER({match_a})
  ?obatB a schema:Drug ; rdfs:label ?labelB ; obat:mengandungZatAktif ?zatB .
  FILTER({match_b})
  FILTER(STR(?obatA) < STR(?obatB) && ?zatA != ?zatB)
  {{
    ?node a obat:InteraksiObat ;
          obat:melibatkanZat ?zatA ;
          obat:melibatkanZat ?zatB ;
          obat:tingkatKeparahan ?severity ;
          obat:deskripsiInteraksi ?desc .
    OPTIONAL {{ ?node dc:source ?source . }}
    BIND("clinical_interaction" AS ?kind)
  }}
  UNION
  {{
    ?node a obat:PolaPolifarmasi ;
          obat:melibatkanZat ?zatA ;
          obat:melibatkanZat ?zatB ;
          obat:polaPeranObat ?rolePattern ;
          obat:jumlahLaporanPolifarmasi ?coCount .
    OPTIONAL {{ ?node obat:jumlahKasusFatal ?deathCount . }}
    OPTIONAL {{ ?node obat:jumlahKasusRawatInap ?hospCount . }}
    OPTIONAL {{ ?node obat:reaksiTerkait ?topReactions . }}
    OPTIONAL {{ ?node dc:source ?source . }}
    BIND("faers_polypharmacy" AS ?kind)
    BIND(IF(COALESCE(?deathCount, 0) > 0, "Berat", "Sedang") AS ?severity)
    BIND(CONCAT("Pola polifarmasi FAERS (", STR(?rolePattern), "): ", STR(?coCount), " laporan serius bersamaan.") AS ?desc)
  }}
}}
"""

    try:
        rows = await sparql_client.select(query)
    except FusekiConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except FusekiQueryError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    findings: list[InteractionCheckFinding] = []
    seen_keys: set[tuple[str, str, str, str]] = set()
    for row in rows:
        id_a = _extract_id(row.get("obatA", ""))
        id_b = _extract_id(row.get("obatB", ""))
        kind = row.get("kind", "clinical_interaction")
        source = row.get("source") or "MediFinder KG"
        key = (id_a, id_b, kind, source)
        if not id_a or not id_b or key in seen_keys:
            continue
        seen_keys.add(key)
        rxns = [r.strip() for r in (row.get("topReactions") or "").split(",") if r.strip()]
        findings.append(
            InteractionCheckFinding(
                drug_a_id=id_a,
                drug_a_name=row.get("labelA", id_a),
                drug_b_id=id_b,
                drug_b_name=row.get("labelB", id_b),
                kind="faers_polypharmacy" if kind == "faers_polypharmacy" else "clinical_interaction",
                severity=row.get("severity", "Sedang"),
                role_pattern=row.get("rolePattern") or None,
                description=row.get("desc", ""),
                source=source,
                co_report_count=_parse_int(row.get("coCount")),
                death_count=_parse_int(row.get("deathCount")),
                hospitalization_count=_parse_int(row.get("hospCount")),
                top_reactions=rxns,
            )
        )

    findings.sort(
        key=lambda f: (
            0 if f.kind == "clinical_interaction" else 1,
            SEVERITY_RANK.get(f.severity, 9),
            -(f.death_count or 0),
        )
    )

    return SparqlAPIResponse(
        status="success",
        data={
            "checked_inputs": payload.drug_ids,
            "total_findings": len(findings),
            "findings": [f.model_dump() for f in findings],
        },
        sparql_query_used=query,
    )


@router.get("/drugs/export/xml")
async def export_drugs_xml(
    xpath: str | None = Query(
        default=None,
        description="Ekspresi XPath opsional untuk memfilter elemen XML hasil ekspor",
    ),
) -> Response:
    """Mengekspor data obat ke XML dan mendukung filter berbasis XPath menggunakan lxml."""
    query = f"""{SPARQL_PREFIXES}
SELECT DISTINCT ?obat ?label ?brandName ?description ?ingredientLabel ?indicationLabel ?route ?adultDose ?sideEffect
WHERE {{
  ?obat a schema:Drug ;
        rdfs:label ?label .

  OPTIONAL {{ ?obat obat:namaDagang ?brandName . }}
  OPTIONAL {{ ?obat schema:description ?description . }}
  OPTIONAL {{
    ?obat obat:mengandungZatAktif ?ing .
    OPTIONAL {{ ?ing rdfs:label ?ingredientLabel . }}
  }}
  OPTIONAL {{
    ?obat (obat:mengobatiPenyakit|obat:memilikiIndikasi) ?ind .
    OPTIONAL {{ ?ind rdfs:label ?indicationLabel . }}
  }}
  OPTIONAL {{ ?obat obat:rutePemberian ?route . }}
  OPTIONAL {{ ?obat obat:dosisDewasa ?adultDose . }}
  OPTIONAL {{ ?obat obat:efekSamping ?sideEffect . }}
}}
ORDER BY ?label
LIMIT 200
"""

    try:
        rows = await sparql_client.select(query)
    except FusekiConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except FusekiQueryError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    drugs_map: dict[str, dict[str, Any]] = {}
    for row in rows:
        uri = row.get("obat", "")
        if not uri:
            continue
        if uri not in drugs_map:
            drugs_map[uri] = {
                "id": _extract_id(uri),
                "uri": uri,
                "name": row.get("label", _extract_id(uri)),
                "description": row.get("description", ""),
                "route": row.get("route", ""),
                "adult_dose": row.get("adultDose", ""),
                "brand_names": [],
                "active_ingredients": [],
                "indications": [],
                "side_effects": [],
            }
        entry = drugs_map[uri]
        _append_unique(entry["brand_names"], row.get("brandName"))
        _append_unique(entry["active_ingredients"], row.get("ingredientLabel"))
        _append_unique(entry["indications"], row.get("indicationLabel"))
        _append_unique(entry["side_effects"], row.get("sideEffect"))

    root = etree.Element("drugs")
    for entry in drugs_map.values():
        drug_el = etree.SubElement(root, "drug", id=entry["id"], uri=entry["uri"])
        etree.SubElement(drug_el, "name").text = entry["name"]
        if entry["description"]:
            etree.SubElement(drug_el, "description").text = entry["description"]
        if entry["route"]:
            etree.SubElement(drug_el, "route").text = entry["route"]
        if entry["adult_dose"]:
            etree.SubElement(drug_el, "adultDose").text = entry["adult_dose"]

        brands_el = etree.SubElement(drug_el, "brandNames")
        for brand in entry["brand_names"]:
            etree.SubElement(brands_el, "brandName").text = brand

        ingredients_el = etree.SubElement(drug_el, "activeIngredients")
        for ing in entry["active_ingredients"]:
            etree.SubElement(ingredients_el, "ingredient").text = ing

        indications_el = etree.SubElement(drug_el, "indications")
        for ind in entry["indications"]:
            etree.SubElement(indications_el, "indication").text = ind

        effects_el = etree.SubElement(drug_el, "sideEffects")
        for eff in entry["side_effects"]:
            etree.SubElement(effects_el, "sideEffect").text = eff

    if xpath:
        try:
            matched = root.xpath(xpath)
        except etree.XPathError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Ekspresi XPath tidak valid: {exc}",
            ) from exc

        filtered_root = etree.Element("drugs", xpath=xpath)
        if isinstance(matched, list):
            for node in matched:
                if isinstance(node, etree._Element):
                    filtered_root.append(node)
                else:
                    etree.SubElement(filtered_root, "result").text = str(node)
        else:
            etree.SubElement(filtered_root, "result").text = str(matched)
        output_root = filtered_root
    else:
        output_root = root

    xml_bytes = etree.tostring(
        output_root,
        xml_declaration=True,
        encoding="UTF-8",
        pretty_print=True,
    )
    return Response(content=xml_bytes, media_type="application/xml; charset=utf-8")


@router.get("/drugs/{drug_id}/safety-demographics", response_model=SparqlAPIResponse)
async def get_drug_safety_demographics(
    drug_id: str,
    age_group: str | None = Query(default=None, description="anak | dewasa | lansia"),
    sex: str | None = Query(default=None, description="laki-laki | perempuan"),
) -> SparqlAPIResponse:
    """Mengambil profil efek samping FAERS MedDRA berdasarkan kelompok usia dan jenis kelamin pasien."""
    safe_id = _escape_sparql_literal(drug_id)
    filters: list[str] = []
    if age_group:
        filters.append(f'FILTER(BOUND(?ageGroup) && LCASE(STR(?ageGroup)) = LCASE("{_escape_sparql_literal(age_group)}"))')
    if sex:
        filters.append(f'FILTER(BOUND(?sexVal) && LCASE(STR(?sexVal)) = LCASE("{_escape_sparql_literal(sex)}"))')
    extra_filter = "\n  ".join(filters)

    query = f"""{SPARQL_PREFIXES}
SELECT DISTINCT
  ?obat ?label ?ageGroup ?sexVal ?strataTotal ?effLabel ?effAltLabel ?reportCount ?seriousCount
WHERE {{
  ?obat a schema:Drug ;
        rdfs:label ?label ;
        obat:memilikiProfilEfekSamping ?prof .
  FILTER(
    LCASE(REPLACE(STR(?obat), "^.*[/#]", "")) = LCASE("{safe_id}")
    || CONTAINS(LCASE(STR(?label)), LCASE("{safe_id}"))
  )
  ?prof a obat:ProfilEfekSampingDemografis ;
        obat:merujukEfekSamping ?eff ;
        obat:jumlahLaporanFAERS ?reportCount .
  ?eff rdfs:label ?effLabel .
  OPTIONAL {{ ?eff skos:altLabel ?effAltLabel . }}
  OPTIONAL {{ ?prof obat:kelompokUsia ?ageGroup . }}
  OPTIONAL {{ ?prof obat:jenisKelamin ?sexVal . }}
  OPTIONAL {{ ?prof obat:totalLaporanStrata ?strataTotal . }}
  OPTIONAL {{ ?prof obat:jumlahKasusSerius ?seriousCount . }}
  {extra_filter}
}}
ORDER BY ?ageGroup ?sexVal DESC(?reportCount)
"""

    try:
        rows = await sparql_client.select(query)
    except FusekiConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except FusekiQueryError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    items: list[DemographicReactionItem] = []
    for row in rows:
        if not row.get("effLabel"):
            continue
        if row.get("ageGroup"):
            items.append(
                DemographicReactionItem(
                    stratum_type="age_group",
                    stratum_value=row["ageGroup"],
                    strata_total_reports=_parse_int(row.get("strataTotal")) or 0,
                    effect=row["effLabel"],
                    id_label=row.get("effAltLabel") or None,
                    report_count=_parse_int(row.get("reportCount")) or 0,
                    serious_count=_parse_int(row.get("seriousCount")) or 0,
                )
            )
        elif row.get("sexVal"):
            items.append(
                DemographicReactionItem(
                    stratum_type="sex",
                    stratum_value=row["sexVal"],
                    strata_total_reports=_parse_int(row.get("strataTotal")) or 0,
                    effect=row["effLabel"],
                    id_label=row.get("effAltLabel") or None,
                    report_count=_parse_int(row.get("reportCount")) or 0,
                    serious_count=_parse_int(row.get("seriousCount")) or 0,
                )
            )

    return SparqlAPIResponse(
        status="success",
        data=[i.model_dump() for i in items],
        sparql_query_used=query,
    )


@router.get("/drugs/{drug_id}", response_model=SparqlAPIResponse)
async def get_drug_detail(drug_id: str) -> SparqlAPIResponse:
    """Mengambil DrugCard lengkap bergaya DrugBank: monograf, SPL, hierarki ATC, MoA/EPC, interaksi reified, FAERS & demografi."""
    safe_id = _escape_sparql_literal(drug_id)

    core_query = f"""{SPARQL_PREFIXES}
SELECT DISTINCT
  ?obat ?label ?catalogSource ?brandName ?description
  ?ingredientLabel ?therapeuticClass
  ?adultDose ?childDose ?maxDailyDose ?route
  ?indicationLabel ?sideEffect ?secondarySideEffect ?foodInteraction
  ?dcTitle ?dcCreator ?dcPublisher ?dcSource ?dcDate ?dcLanguage ?dcDescription
  ?drugCategory ?dosageForm ?packaging ?hetPrice ?requiresPrescription
  ?dbpediaUri ?drugbankId ?drugbankUrl ?atcCode ?casNumber ?unii ?rxcui
  ?bioavailability ?halfLife
  ?splSetId ?fdaLabelUrl ?moaText ?clinPharm ?contraind ?warnings ?interSummary
  ?safetyScore ?faersReports ?faersSerious ?faersFatal ?faersHosp ?faersLt
  ?sameIngDrug ?sameIngLabel
  ?sameClassDrug ?sameClassLabel
WHERE {{
  ?obat a schema:Drug ;
        rdfs:label ?label .

  FILTER(
    LCASE(REPLACE(STR(?obat), "^.*[/#]", "")) = LCASE("{safe_id}")
    || CONTAINS(LCASE(STR(?label)), LCASE("{safe_id}"))
  )

  OPTIONAL {{ ?obat obat:sumberKatalog ?catalogSource . }}
  OPTIONAL {{ ?obat obat:namaDagang ?brandName . }}
  OPTIONAL {{ ?obat schema:description ?description . }}
  OPTIONAL {{
    ?obat obat:mengandungZatAktif ?ing .
    OPTIONAL {{ ?ing rdfs:label ?ingredientLabel . }}
    OPTIONAL {{
      ?sameIngDrug a schema:Drug ;
                   obat:mengandungZatAktif ?ing ;
                   rdfs:label ?sameIngLabel .
      FILTER(?sameIngDrug != ?obat)
    }}
  }}
  OPTIONAL {{
    ?obat obat:termasukKelasTerapi ?classNode .
    OPTIONAL {{ ?classNode rdfs:label ?therapeuticClass . }}
    OPTIONAL {{
      ?sameClassDrug a schema:Drug ;
                     obat:termasukKelasTerapi ?classNode ;
                     rdfs:label ?sameClassLabel .
      FILTER(?sameClassDrug != ?obat)
    }}
  }}
  OPTIONAL {{ ?obat obat:dosisDewasa ?adultDose . }}
  OPTIONAL {{ ?obat obat:dosisAnak ?childDose . }}
  OPTIONAL {{ ?obat obat:dosisMaksimalHarian ?maxDailyDose . }}
  OPTIONAL {{ ?obat obat:rutePemberian ?route . }}
  OPTIONAL {{
    ?obat (obat:mengobatiPenyakit|obat:memilikiIndikasi) ?indNode .
    OPTIONAL {{ ?indNode rdfs:label ?indicationLabel . }}
  }}
  OPTIONAL {{ ?obat obat:efekSamping ?sideEffect . }}
  OPTIONAL {{ ?obat obat:efekSampingSekunder ?secondarySideEffect . }}
  OPTIONAL {{
    ?obat obat:memilikiInteraksiMakanan ?fiNode .
    ?fiNode rdfs:label ?foodInteraction .
  }}
  OPTIONAL {{ ?obat dc:title ?dcTitle . }}
  OPTIONAL {{ ?obat dc:creator ?dcCreator . }}
  OPTIONAL {{ ?obat dc:publisher ?dcPublisher . }}
  OPTIONAL {{ ?obat dc:source ?dcSource . }}
  OPTIONAL {{ ?obat dc:date ?dcDate . }}
  OPTIONAL {{ ?obat dc:language ?dcLanguage . }}
  OPTIONAL {{ ?obat dc:description ?dcDescription . }}
  OPTIONAL {{ ?obat obat:golonganObat ?drugCategory . }}
  OPTIONAL {{ ?obat obat:bentukSediaan ?dosageForm . }}
  OPTIONAL {{ ?obat obat:kemasan ?packaging . }}
  OPTIONAL {{ ?obat obat:hargaHET ?hetPrice . }}
  OPTIONAL {{ ?obat obat:wajibResep ?requiresPrescription . }}
  OPTIONAL {{
    ?obat owl:sameAs ?dbpediaUri .
    FILTER(CONTAINS(STR(?dbpediaUri), "dbpedia.org"))
  }}
  OPTIONAL {{ ?obat obat:drugbankId ?drugbankId . }}
  OPTIONAL {{
    ?obat rdfs:seeAlso ?drugbankUrl .
    FILTER(CONTAINS(STR(?drugbankUrl), "drugbank.com"))
  }}
  OPTIONAL {{
    ?obat rdfs:seeAlso ?fdaLabelUrl .
    FILTER(CONTAINS(STR(?fdaLabelUrl), "dailymed.nlm.nih.gov"))
  }}
  OPTIONAL {{ ?obat obat:kodeATC ?atcCode . }}
  OPTIONAL {{ ?obat obat:nomorCAS ?casNumber . }}
  OPTIONAL {{ ?obat obat:kodeUNII ?unii . }}
  OPTIONAL {{ ?obat obat:kodeRxCUI ?rxcui . }}
  OPTIONAL {{ ?obat obat:bioavailabilitas ?bioavailability . }}
  OPTIONAL {{ ?obat obat:waktuParuhEliminasi ?halfLife . }}
  OPTIONAL {{ ?obat obat:splSetId ?splSetId . }}
  OPTIONAL {{ ?obat obat:mekanismeKerjaTeks ?moaText . }}
  OPTIONAL {{ ?obat obat:farmakologiKlinis ?clinPharm . }}
  OPTIONAL {{ ?obat obat:kontraindikasi ?contraind . }}
  OPTIONAL {{ ?obat obat:peringatanKlinis ?warnings . }}
  OPTIONAL {{ ?obat obat:ringkasanInteraksiFDA ?interSummary . }}
  OPTIONAL {{ ?obat obat:skorKeamananEmpiris ?safetyScore . }}
  OPTIONAL {{ ?obat obat:jumlahLaporanFAERS ?faersReports . }}
  OPTIONAL {{ ?obat obat:jumlahKasusSerius ?faersSerious . }}
  OPTIONAL {{ ?obat obat:jumlahKasusFatal ?faersFatal . }}
  OPTIONAL {{ ?obat obat:jumlahKasusRawatInap ?faersHosp . }}
  OPTIONAL {{ ?obat obat:jumlahKasusMengancamJiwa ?faersLt . }}
}}
"""

    try:
        rows = await sparql_client.select(core_query)
    except FusekiConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except FusekiQueryError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    if not rows:
        raise HTTPException(status_code=404, detail=f"Obat dengan ID '{drug_id}' tidak ditemukan.")

    first = rows[0]
    uri = first.get("obat", "")

    # Query sekunder paralel berfokus pada URI spesifik (bebas ledakan Cartesian!)
    uri_ref = f"<{uri}>"
    interactions_query = f"""{SPARQL_PREFIXES}
SELECT DISTINCT ?interNode ?targetZat ?targetLabel ?targetDrug ?targetDrugLabel ?severity ?desc ?source
WHERE {{
  {uri_ref} obat:mengandungZatAktif ?zat .
  ?interNode a obat:InteraksiObat ;
             obat:melibatkanZat ?zat ;
             obat:melibatkanZat ?targetZat ;
             obat:tingkatKeparahan ?severity ;
             obat:deskripsiInteraksi ?desc .
  FILTER(?targetZat != ?zat)
  OPTIONAL {{ ?targetZat rdfs:label ?targetLabel . }}
  OPTIONAL {{ ?interNode dc:source ?source . }}
  OPTIONAL {{
    ?targetDrug a schema:Drug ;
                obat:mengandungZatAktif ?targetZat ;
                rdfs:label ?targetDrugLabel .
    FILTER(?targetDrug != {uri_ref})
  }}
}}
LIMIT 60
"""

    taxonomy_query = f"""{SPARQL_PREFIXES}
SELECT DISTINCT ?atcNode ?atcCode ?atcLevel ?atcLabel ?sameAtcDrug ?sameAtcLabel ?pharmType ?pharmLabel ?samePharmDrug ?samePharmLabel
WHERE {{
  {{
    {uri_ref} obat:memilikiKelasATC ?leafAtc .
    ?leafAtc skos:broader* ?atcNode .
    ?atcNode obat:kodeATC ?atcCode ;
             obat:levelATC ?atcLevel ;
             skos:prefLabel ?atcLabel .
    OPTIONAL {{
      FILTER(?atcLevel = 3 || ?atcLevel = 4)
      ?otherAtc skos:broader* ?atcNode .
      ?sameAtcDrug a schema:Drug ;
                   obat:memilikiKelasATC ?otherAtc ;
                   rdfs:label ?sameAtcLabel .
      FILTER(?sameAtcDrug != {uri_ref})
    }}
  }}
  UNION
  {{
    {uri_ref} obat:tergolongFarmakologi ?pharmNode .
    ?pharmNode rdfs:label ?pharmLabel .
    ?pharmNode a ?pharmType .
    FILTER(?pharmType IN (obat:KelasEPC, obat:MekanismeKerja, obat:EfekFisiologis, obat:StrukturKimia))
    OPTIONAL {{
      ?samePharmDrug a schema:Drug ;
                     obat:tergolongFarmakologi ?pharmNode ;
                     rdfs:label ?samePharmLabel .
      FILTER(?samePharmDrug != {uri_ref})
    }}
  }}
}}
LIMIT 120
"""

    faers_query = f"""{SPARQL_PREFIXES}
SELECT DISTINCT
  ?profKind ?effLabel ?effAltLabel ?meddraCode ?meddraUri ?wikidataUri
  ?reportCount ?seriousCount ?deathCount ?hospCount
  ?ageGroup ?sexVal ?strataTotal
WHERE {{
  {uri_ref} obat:memilikiProfilEfekSamping ?prof .
  ?prof obat:merujukEfekSamping ?eff ;
        obat:jumlahLaporanFAERS ?reportCount .
  ?eff rdfs:label ?effLabel .
  OPTIONAL {{ ?eff skos:altLabel ?effAltLabel . }}
  OPTIONAL {{ ?eff obat:kodeMedDRA ?meddraCode . }}
  OPTIONAL {{
    ?eff rdfs:seeAlso ?meddraUri .
    FILTER(CONTAINS(STR(?meddraUri), "bioontology.org") || CONTAINS(STR(?meddraUri), "MEDDRA"))
  }}
  OPTIONAL {{ ?eff skos:exactMatch ?wikidataUri . }}
  OPTIONAL {{ ?prof obat:jumlahKasusSerius ?seriousCount . }}
  OPTIONAL {{ ?prof obat:jumlahKasusFatal ?deathCount . }}
  OPTIONAL {{ ?prof obat:jumlahKasusRawatInap ?hospCount . }}
  OPTIONAL {{ ?prof obat:kelompokUsia ?ageGroup . }}
  OPTIONAL {{ ?prof obat:jenisKelamin ?sexVal . }}
  OPTIONAL {{ ?prof obat:totalLaporanStrata ?strataTotal . }}
  BIND(IF(EXISTS {{ ?prof a obat:ProfilEfekSampingDemografis }}, "demo", "overall") AS ?profKind)
}}
ORDER BY DESC(?reportCount)
LIMIT 120
"""

    poly_query = f"""{SPARQL_PREFIXES}
SELECT DISTINCT ?polyNode ?partnerZat ?partnerLabel ?partnerDrug ?rolePattern ?coCount ?seriousCount ?deathCount ?hospCount ?topReactions
WHERE {{
  {uri_ref} obat:mengandungZatAktif ?zat .
  ?polyNode a obat:PolaPolifarmasi ;
            obat:melibatkanZat ?zat ;
            obat:melibatkanZat ?partnerZat ;
            obat:polaPeranObat ?rolePattern ;
            obat:jumlahLaporanPolifarmasi ?coCount .
  FILTER(?partnerZat != ?zat)
  OPTIONAL {{ ?partnerZat rdfs:label ?partnerLabel . }}
  OPTIONAL {{ ?polyNode obat:jumlahKasusSerius ?seriousCount . }}
  OPTIONAL {{ ?polyNode obat:jumlahKasusFatal ?deathCount . }}
  OPTIONAL {{ ?polyNode obat:jumlahKasusRawatInap ?hospCount . }}
  OPTIONAL {{ ?polyNode obat:reaksiTerkait ?topReactions . }}
  OPTIONAL {{
    ?partnerDrug a schema:Drug ;
                 obat:mengandungZatAktif ?partnerZat .
    FILTER(?partnerDrug != {uri_ref})
  }}
}}
ORDER BY DESC(?deathCount) DESC(?coCount)
LIMIT 30
"""

    async def _safe_select(q_str: str) -> list[dict[str, str]]:
        try:
            return await sparql_client.select(q_str)
        except Exception:
            return []

    inter_rows, tax_rows, faers_rows, poly_rows = await asyncio.gather(
        _safe_select(interactions_query),
        _safe_select(taxonomy_query),
        _safe_select(faers_query),
        _safe_select(poly_query),
    )

    detail = DrugDetail(
        id=_extract_id(uri) or drug_id,
        uri=uri,
        name=first.get("label", drug_id),
        catalog_source=first.get("catalogSource") or None,
        description=first.get("description") or None,
        therapeutic_class=first.get("therapeuticClass") or None,
        dosage=DosageInfo(
            adult=first.get("adultDose") or None,
            child=first.get("childDose") or None,
            max_daily=first.get("maxDailyDose") or None,
            route=first.get("route") or None,
        ),
        fda_label=FdaLabelMonograph(
            spl_set_id=first.get("splSetId") or None,
            fda_label_url=first.get("fdaLabelUrl") or None,
            mechanism_of_action=first.get("moaText") or None,
            clinical_pharmacology=first.get("clinPharm") or None,
            contraindications=first.get("contraind") or None,
            warnings=first.get("warnings") or None,
            drug_interactions_summary=first.get("interSummary") or None,
        ),
        faers_safety=FaersSafetySummary(
            empirical_safety_score=_parse_float(first.get("safetyScore")),
            primary_suspect_reports=_parse_int(first.get("faersReports")) or 0,
            serious_reports=_parse_int(first.get("faersSerious")) or 0,
            death_reports=_parse_int(first.get("faersFatal")) or 0,
            hospitalization_reports=_parse_int(first.get("faersHosp")) or 0,
            life_threatening_reports=_parse_int(first.get("faersLt")) or 0,
        ),
        dublin_core=DublinCoreMetadata(
            title=first.get("dcTitle") or None,
            creator=first.get("dcCreator") or None,
            publisher=first.get("dcPublisher") or None,
            source=first.get("dcSource") or None,
            date=first.get("dcDate") or None,
            language=first.get("dcLanguage") or None,
            description=first.get("dcDescription") or None,
        ),
        farmaplus_profile=FarmaplusProfile(
            drug_category=first.get("drugCategory") or None,
            dosage_form=first.get("dosageForm") or None,
            packaging=first.get("packaging") or None,
            het_price_idr=_parse_int(first.get("hetPrice")),
            requires_prescription=_parse_bool(first.get("requiresPrescription")),
        ),
        external_links=ExternalLinkedData(
            dbpedia_uri=first.get("dbpediaUri") or None,
            drugbank_id=first.get("drugbankId") or None,
            drugbank_url=first.get("drugbankUrl") or None,
            atc_code=first.get("atcCode") or None,
            cas_number=first.get("casNumber") or None,
            unii=first.get("unii") or None,
            rxcui=first.get("rxcui") or None,
            spl_set_id=first.get("splSetId") or None,
            fda_label_url=first.get("fdaLabelUrl") or None,
            bioavailability=first.get("bioavailability") or None,
            elimination_half_life=first.get("halfLife") or None,
        ),
        related_drugs=RelatedDrugs(),
    )

    for row in rows:
        _append_unique(detail.brand_names, row.get("brandName"))
        _append_unique(detail.active_ingredients, row.get("ingredientLabel"))
        _append_unique(detail.indications, row.get("indicationLabel"))
        _append_unique(detail.side_effects, row.get("sideEffect"))
        _append_unique(detail.secondary_side_effects, row.get("secondarySideEffect"))
        _append_unique(detail.food_interactions, row.get("foodInteraction"))
        _append_unique_related(
            detail.related_drugs.same_active_ingredient,
            row.get("sameIngDrug"),
            row.get("sameIngLabel"),
        )
        _append_unique_related(
            detail.related_drugs.same_therapeutic_class,
            row.get("sameClassDrug"),
            row.get("sameClassLabel"),
        )

    # Interaksi Klinis Reified (IONI BPOM + OpenFDA Drug Label SPL)
    seen_inter_keys: set[tuple[str, str]] = set()
    for row in inter_rows:
        if not row.get("interNode") or not row.get("targetZat"):
            continue
        t_uri = row["targetZat"]
        src = row.get("source") or "IONI BPOM"
        ikey = (t_uri, src)
        if ikey in seen_inter_keys:
            continue
        seen_inter_keys.add(ikey)
        t_drug_uri = row.get("targetDrug") or None
        t_name = row.get("targetDrugLabel") or row.get("targetLabel") or _extract_id(t_uri)
        detail.related_drugs.detailed_interactions.append(
            DetailedInteractionItem(
                target_id=_extract_id(t_uri),
                target_uri=t_uri,
                target_name=t_name,
                target_drug_id=_extract_id(t_drug_uri) if t_drug_uri else None,
                severity=row.get("severity", "Sedang"),
                description=row.get("desc", ""),
                source=src,
            )
        )
        _append_unique_related(
            detail.related_drugs.potential_interactions,
            t_drug_uri or t_uri,
            t_name,
        )
    detail.related_drugs.detailed_interactions.sort(
        key=lambda x: (0 if "IONI" in x.source else 1, SEVERITY_RANK.get(x.severity, 9), x.target_name)
    )

    # Hierarki WHO ATC 5-Level & Kelas Farmakologi FDA (EPC / MoA / PE / CS)
    seen_atc: dict[str, AtcLevelItem] = {}
    for row in tax_rows:
        if row.get("atcCode") and row.get("atcLevel"):
            code = row["atcCode"]
            if code not in seen_atc:
                seen_atc[code] = AtcLevelItem(
                    level=_parse_int(row.get("atcLevel")) or 1,
                    code=code,
                    label=row.get("atcLabel", code),
                )
        if row.get("sameAtcDrug"):
            _append_unique_related(
                detail.related_drugs.same_atc_class,
                row.get("sameAtcDrug"),
                row.get("sameAtcLabel"),
            )
        ptype = row.get("pharmType", "")
        plabel = row.get("pharmLabel", "")
        if ptype and plabel:
            if ptype.endswith("#KelasEPC"):
                _append_unique(detail.pharmacologic_classes.epc, plabel)
            elif ptype.endswith("#MekanismeKerja"):
                _append_unique(detail.pharmacologic_classes.moa, plabel)
            elif ptype.endswith("#EfekFisiologis"):
                _append_unique(detail.pharmacologic_classes.pe, plabel)
            elif ptype.endswith("#StrukturKimia"):
                _append_unique(detail.pharmacologic_classes.cs, plabel)
        if row.get("samePharmDrug"):
            _append_unique_related(
                detail.related_drugs.same_pharmacologic_class,
                row.get("samePharmDrug"),
                row.get("samePharmLabel"),
            )
    detail.atc_hierarchy = sorted(seen_atc.values(), key=lambda a: (a.level, a.code))

    # Profil FAERS MedDRA & Demografis
    seen_overall_eff: set[str] = set()
    seen_demo_eff: set[tuple[str, str, str]] = set()
    for row in faers_rows:
        eff = row.get("effLabel", "")
        if not eff:
            continue
        pkind = row.get("profKind", "")
        if pkind == "overall":
            if eff.lower() in seen_overall_eff:
                continue
            seen_overall_eff.add(eff.lower())
            detail.faers_safety.top_reactions.append(
                FaersReactionItem(
                    effect=eff,
                    id_label=row.get("effAltLabel") or None,
                    meddra_code=row.get("meddraCode") or None,
                    meddra_uri=row.get("meddraUri") or None,
                    wikidata_uri=row.get("wikidataUri") or None,
                    report_count=_parse_int(row.get("reportCount")) or 0,
                    serious_count=_parse_int(row.get("seriousCount")) or 0,
                    death_count=_parse_int(row.get("deathCount")) or 0,
                    hospitalization_count=_parse_int(row.get("hospCount")) or 0,
                )
            )
        elif pkind == "demo":
            if row.get("ageGroup"):
                dkey = ("age_group", row["ageGroup"], eff.lower())
                if dkey not in seen_demo_eff:
                    seen_demo_eff.add(dkey)
                    detail.faers_safety.demographics.append(
                        DemographicReactionItem(
                            stratum_type="age_group",
                            stratum_value=row["ageGroup"],
                            strata_total_reports=_parse_int(row.get("strataTotal")) or 0,
                            effect=eff,
                            id_label=row.get("effAltLabel") or None,
                            report_count=_parse_int(row.get("reportCount")) or 0,
                            serious_count=_parse_int(row.get("seriousCount")) or 0,
                        )
                    )
            elif row.get("sexVal"):
                dkey = ("sex", row["sexVal"], eff.lower())
                if dkey not in seen_demo_eff:
                    seen_demo_eff.add(dkey)
                    detail.faers_safety.demographics.append(
                        DemographicReactionItem(
                            stratum_type="sex",
                            stratum_value=row["sexVal"],
                            strata_total_reports=_parse_int(row.get("strataTotal")) or 0,
                            effect=eff,
                            id_label=row.get("effAltLabel") or None,
                            report_count=_parse_int(row.get("reportCount")) or 0,
                            serious_count=_parse_int(row.get("seriousCount")) or 0,
                        )
                    )

    # Pola Polifarmasi Berisiko FAERS
    seen_poly: set[str] = set()
    for row in poly_rows:
        pnode = row.get("polyNode", "")
        if not pnode or pnode in seen_poly:
            continue
        seen_poly.add(pnode)
        partner_uri = row.get("partnerZat", "")
        partner_drug = row.get("partnerDrug") or None
        rxns = [r.strip() for r in (row.get("topReactions") or "").split(",") if r.strip()]
        detail.faers_safety.polypharmacy_risks.append(
            PolypharmacyRiskItem(
                partner_name=row.get("partnerLabel") or _extract_id(partner_uri),
                partner_uri=partner_uri,
                partner_drug_id=_extract_id(partner_drug) if partner_drug else None,
                role_pattern=row.get("rolePattern", "Suspect+Concomitant"),
                co_report_count=_parse_int(row.get("coCount")) or 0,
                serious_count=_parse_int(row.get("seriousCount")) or 0,
                death_count=_parse_int(row.get("deathCount")) or 0,
                hospitalization_count=_parse_int(row.get("hospCount")) or 0,
                top_reactions=rxns,
            )
        )

    return SparqlAPIResponse(
        status="success",
        data=detail.model_dump(),
        sparql_query_used=core_query,
    )


@router.get("/drugs/{drug_id}/jsonld")
async def get_drug_jsonld(drug_id: str) -> JSONResponse:
    """Mengembalikan representasi JSON-LD (application/ld+json) sesuai kosakata https://schema.org/Drug."""
    safe_id = _escape_sparql_literal(drug_id)

    query = f"""{SPARQL_PREFIXES}
SELECT DISTINCT ?obat ?label ?brandName ?description ?ingredientLabel ?route ?indicationLabel ?sideEffect ?interactionLabel ?dosageForm ?requiresPrescription ?atcCode ?unii ?dbpediaUri ?drugbankUrl
WHERE {{
  ?obat a schema:Drug ;
        rdfs:label ?label .

  FILTER(
    LCASE(REPLACE(STR(?obat), "^.*[/#]", "")) = LCASE("{safe_id}")
    || CONTAINS(LCASE(STR(?label)), LCASE("{safe_id}"))
  )

  OPTIONAL {{ ?obat obat:namaDagang ?brandName . }}
  OPTIONAL {{ ?obat schema:description ?description . }}
  OPTIONAL {{
    ?obat obat:mengandungZatAktif ?ing .
    OPTIONAL {{ ?ing rdfs:label ?ingredientLabel . }}
    OPTIONAL {{
      ?interNode a obat:InteraksiObat ;
                 obat:melibatkanZat ?ing ;
                 obat:melibatkanZat ?targetZat .
      FILTER(?targetZat != ?ing)
      OPTIONAL {{ ?targetZat rdfs:label ?interactionLabel . }}
    }}
  }}
  OPTIONAL {{ ?obat obat:rutePemberian ?route . }}
  OPTIONAL {{ ?obat obat:bentukSediaan ?dosageForm . }}
  OPTIONAL {{ ?obat obat:wajibResep ?requiresPrescription . }}
  OPTIONAL {{ ?obat obat:kodeATC ?atcCode . }}
  OPTIONAL {{ ?obat obat:kodeUNII ?unii . }}
  OPTIONAL {{
    ?obat owl:sameAs ?dbpediaUri .
    FILTER(CONTAINS(STR(?dbpediaUri), "dbpedia.org"))
  }}
  OPTIONAL {{
    ?obat rdfs:seeAlso ?drugbankUrl .
    FILTER(CONTAINS(STR(?drugbankUrl), "drugbank.com"))
  }}
  OPTIONAL {{
    ?obat (obat:mengobatiPenyakit|obat:memilikiIndikasi) ?indNode .
    OPTIONAL {{ ?indNode rdfs:label ?indicationLabel . }}
  }}
  OPTIONAL {{ ?obat obat:efekSamping ?sideEffect . }}
}}
"""

    try:
        rows = await sparql_client.select(query)
    except FusekiConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except FusekiQueryError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    if not rows:
        raise HTTPException(status_code=404, detail=f"Obat dengan ID '{drug_id}' tidak ditemukan.")

    first = rows[0]
    uri = first.get("obat", f"http://medifinder.org/resource/obat/{drug_id}")
    brand_names: list[str] = []
    ingredients: list[str] = []
    indications: list[str] = []
    warnings: list[str] = []
    interactions: list[str] = []

    for row in rows:
        _append_unique(brand_names, row.get("brandName"))
        _append_unique(ingredients, row.get("ingredientLabel"))
        _append_unique(indications, row.get("indicationLabel"))
        _append_unique(warnings, row.get("sideEffect"))
        _append_unique(interactions, row.get("interactionLabel"))

    jsonld_payload: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "Drug",
        "@id": uri,
        "name": first.get("label", drug_id),
    }

    if brand_names:
        jsonld_payload["alternateName"] = brand_names
    if first.get("description"):
        jsonld_payload["description"] = first["description"]
    if ingredients:
        jsonld_payload["activeIngredient"] = ", ".join(ingredients)
    if first.get("route"):
        jsonld_payload["administrationRoute"] = first["route"]
    if first.get("dosageForm"):
        jsonld_payload["dosageForm"] = first["dosageForm"]
    req_rx = _parse_bool(first.get("requiresPrescription"))
    if req_rx is not None:
        jsonld_payload["prescriptionStatus"] = (
            "PrescriptionOnly" if req_rx else "OTC"
        )
    if first.get("atcCode"):
        jsonld_payload["code"] = {
            "@type": "MedicalCode",
            "codeValue": first["atcCode"],
            "codingSystem": "ATC",
        }
    if first.get("unii"):
        jsonld_payload["identifier"] = {
            "@type": "PropertyValue",
            "propertyID": "FDA-UNII",
            "value": first["unii"],
        }
    same_as_links = [
        link
        for link in (first.get("dbpediaUri"), first.get("drugbankUrl"))
        if link
    ]
    if same_as_links:
        jsonld_payload["sameAs"] = same_as_links
    if indications:
        jsonld_payload["indication"] = [
            {"@type": "MedicalIndication", "name": ind} for ind in indications
        ]
    if warnings:
        jsonld_payload["warning"] = "; ".join(warnings)
    if interactions:
        jsonld_payload["interactingDrug"] = [
            {"@type": "Drug", "name": name} for name in interactions
        ]

    return JSONResponse(
        content=jsonld_payload,
        media_type="application/ld+json",
    )
