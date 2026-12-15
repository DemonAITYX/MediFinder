import asyncio
import copy
from functools import lru_cache
import re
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
    DrugReasoningSummary,
    DrugSearchItem,
    DrugSuggestItem,
    DublinCoreMetadata,
    ExternalLinkedData,
    FaersReactionItem,
    FaersSafetySummary,
    FarmaplusProfile,
    FdaLabelMonograph,
    HealthData,
    InteractionAskData,
    InteractionCheckFinding,
    InteractionCheckRequest,
    PaginationMeta,
    PharmacologicClasses,
    PolypharmacyRiskItem,
    QualityAnalyticsData,
    ReactionDrugHit,
    RelatedDrugItem,
    RelatedDrugs,
    SparqlAPIResponse,
    TherapeuticGroupItem,
)
from app.services.fuzzy_search import (
    fuzzy_search_index,
    rank_search_items_by_query,
)
from app.services.nl2sparql_guard import resolve_project_file
from app.services.sparql_client import (
    FusekiConnectionError,
    FusekiError,
    FusekiQueryError,
    sparql_client,
)

router = APIRouter(prefix="/api", tags=["drugs"])

SPARQL_PREFIXES = """PREFIX rdf:    <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs:   <http://www.w3.org/2000/01/rdf-schema#>
PREFIX owl:    <http://www.w3.org/2002/07/owl#>
PREFIX skos:   <http://www.w3.org/2004/02/skos/core#>
PREFIX dc:     <http://purl.org/dc/elements/1.1/>
PREFIX dct:    <http://purl.org/dc/terms/>
PREFIX prov:   <http://www.w3.org/ns/prov#>
PREFIX schema: <https://schema.org/>
PREFIX obat:   <http://medifinder.org/ontology/obat#>
PREFIX data:   <http://medifinder.org/resource/obat/>
"""

SEVERITY_RANK = {
    "Kontraindikasi": 0,
    "Berat": 1,
    "Sedang": 2,
    "Ringan": 3,
}


_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_UNSAFE_IRI_RE = re.compile(r'[<>"\'{}\|^`\\\s]')


def _escape_sparql_literal(value: str) -> str:
    """Sanitasi literal string untuk mencegah SPARQL Injection."""
    return (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", " ")
        .replace("\r", " ")
        .strip()
    )


def _validate_group_iri(value: str) -> str:
    """Memvalidasi parameter therapeutic_group agar bebas dari SPARQL IRIREF Injection."""
    raw = value.strip()
    if raw.startswith(("http://", "https://")):
        if _UNSAFE_IRI_RE.search(raw):
            raise HTTPException(status_code=400, detail="Parameter therapeutic_group berisi IRI tidak valid.")
        return f"<{raw}>"
    if not _SAFE_ID_RE.fullmatch(raw):
        raise HTTPException(status_code=400, detail="Parameter therapeutic_group hanya boleh memuat huruf, angka, titik, strip, atau garis bawah.")
    return f"<http://medifinder.org/resource/obat/{raw}>"


def _sanitize_header_filename(value: str) -> str:
    """Membersihkan nama file untuk header Content-Disposition agar bebas Header Injection & UnicodeEncodeError."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", value.strip()).strip("._")
    return cleaned[:80] or "drug"


def _single_drug_selector(safe_id: str) -> str:
    """Subquery pemilih tepat 1 obat dengan prioritas exact drug_id match sebelum substring label."""
    return (
        "{\n"
        "    SELECT DISTINCT ?obat ?label\n"
        "    WHERE {\n"
        "      ?obat a schema:Drug ;\n"
        "            rdfs:label ?label .\n"
        "      FILTER(\n"
        f'        LCASE(REPLACE(STR(?obat), "^.*[/#]", "")) = LCASE("{safe_id}")\n'
        f'        || CONTAINS(LCASE(STR(?label)), LCASE("{safe_id}"))\n'
        "      )\n"
        "    }\n"
        f'    ORDER BY IF(LCASE(REPLACE(STR(?obat), "^.*[/#]", "")) = LCASE("{safe_id}"), 0, 1) ?label\n'
        "    LIMIT 1\n"
        "  }"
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


@router.get("/drugs/suggest", response_model=SparqlAPIResponse)
async def suggest_drugs(
    q: str = Query(..., min_length=1, max_length=120, description="Awalan nama obat, merek dagang, zat aktif, atau ejaan typo"),
    source: str | None = Query(default="ID", description="Sumber katalog: ID | IONI-ID | FDA-SPL-ID | OpenFDA | ALL"),
    limit: int = Query(default=8, ge=1, le=20),
) -> SparqlAPIResponse:
    """Autocomplete cepat untuk kolom pencarian: mendukung awalan/prefix ('para') dan toleransi typo ('practamol', 'parstamol')."""
    cleaned = q.strip()
    if not cleaned:
        return SparqlAPIResponse(
            status="success",
            data=[],
            fuzzy_matched=False,
            corrected_terms=[],
            sparql_query_used="IN_MEMORY_FUSEKI_LEXICON",
        )

    loaded = await fuzzy_search_index.ensure_loaded()
    if not loaded:
        return SparqlAPIResponse(
            status="success",
            data=[],
            fuzzy_matched=False,
            corrected_terms=[],
            sparql_query_used="IN_MEMORY_FUSEKI_LEXICON_UNAVAILABLE",
        )

    hits = fuzzy_search_index.search_drugs_ranked(
        cleaned,
        source=source,
        limit=limit,
        allow_fuzzy=True,
    )
    items = [
        DrugSuggestItem(
            id=h.entry.id,
            uri=h.entry.uri,
            name=h.entry.name,
            catalog_source=h.entry.catalog_source or None,
            drug_category=h.entry.drug_category,
            het_price_idr=h.entry.het_price_idr,
            atc_code=h.entry.atc_code,
            matched_text=h.matched_text,
            match_type=h.match_type if h.match_type in ("exact", "prefix", "contains", "token", "fuzzy") else "contains",
            score=h.score,
        ).model_dump()
        for h in hits
    ]
    has_direct = any(h.match_type != "fuzzy" for h in hits)
    is_fuzzy = bool(hits) and not has_direct
    corrected = list(dict.fromkeys(h.matched_text for h in hits[:3] if h.matched_text)) if is_fuzzy else []

    return SparqlAPIResponse(
        status="success",
        data=items,
        fuzzy_matched=is_fuzzy,
        corrected_terms=corrected,
        sparql_query_used="IN_MEMORY_FUSEKI_LEXICON",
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
    therapeutic_group: str | None = Query(
        default=None,
        description="Filter grup terapi SKOS Top Concept menggunakan Property Path skos:broader* (mis. kelas_top_antibiotik)",
    ),
    sort_by: str = Query(
        default="source_then_name",
        description="Urutan hasil: source_then_name | name | safety_score | faers_reports",
    ),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> SparqlAPIResponse:
    """Mencari obat dengan subquery berpaginasi (anti Cartesian truncation), SKOS Property Path, & urutan Skor Keamanan Empiris."""
    filters: list[str] = []
    extra_patterns: list[str] = []

    if therapeutic_group:
        grp_iri = _validate_group_iri(therapeutic_group)
        extra_patterns.append(
            f"?obat obat:termasukKelasTerapi/skos:broader* {grp_iri} ."
        )

    if q:
        safe_q = _escape_sparql_literal(q)
        filters.append(
            f'FILTER(CONTAINS(LCASE(STR(?label)), LCASE("{safe_q}")) '
            f'|| (BOUND(?brandName) && CONTAINS(LCASE(STR(?brandName)), LCASE("{safe_q}"))) '
            f'|| (BOUND(?ingredientLabel) && CONTAINS(LCASE(STR(?ingredientLabel)), LCASE("{safe_q}"))) '
            f'|| (BOUND(?moaId) && CONTAINS(LCASE(STR(?moaId)), LCASE("{safe_q}"))) '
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
        if safe_src.upper() == "ID":
            extra_patterns.append(
                '?obat obat:sumberKatalog ?catalogSource .\n      FILTER(LCASE(STR(?catalogSource)) IN ("ioni-id", "fda-spl-id"))'
            )
        else:
            extra_patterns.append(
                f'?obat obat:sumberKatalog ?catalogSource .\n      FILTER(LCASE(STR(?catalogSource)) = LCASE("{safe_src}"))'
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

    early_pattern_block = "\n      ".join(extra_patterns)
    filter_block = "\n      ".join(filters)

    # Hanya sertakan OPTIONAL penyaring yang benar-benar diperlukan pada subquery agar bebas ledakan Cartesian di Jena ARQ
    inner_optionals: list[str] = []
    if not source:
        inner_optionals.append("OPTIONAL { ?obat obat:sumberKatalog ?catalogSource . }")
    if q:
        inner_optionals.append("OPTIONAL { ?obat obat:namaDagang ?brandName . }")
        inner_optionals.append("OPTIONAL { ?obat obat:mekanismeKerjaID ?moaId . }")
    if q or active_ingredient:
        inner_optionals.append(
            "OPTIONAL { ?obat obat:mengandungZatAktif ?ingredient . OPTIONAL { ?ingredient rdfs:label ?ingredientLabel . } }"
        )
    if q or indication:
        inner_optionals.append(
            "OPTIONAL { ?obat (obat:mengobatiPenyakit|obat:memilikiIndikasi) ?indNode . OPTIONAL { ?indNode rdfs:label ?indicationLabel . } OPTIONAL { ?indNode skos:altLabel ?indicationAltLabel . } }"
        )
    if category:
        inner_optionals.append("OPTIONAL { ?obat obat:golonganObat ?drugCategory . }")
    if q or atc_prefix:
        inner_optionals.append("OPTIONAL { ?obat obat:kodeATC ?atcCode . }")
    if q:
        inner_optionals.append("OPTIONAL { ?obat obat:kodeUNII ?unii . }")
    if q or pharm_class:
        inner_optionals.append(
            "OPTIONAL { ?obat obat:tergolongFarmakologi ?pharmNode . OPTIONAL { ?pharmNode rdfs:label ?pharmLabel . } }"
        )
    inner_opt_block = "\n      ".join(inner_optionals)

    if sort_by == "safety_score":
        order_clause = "ORDER BY DESC(COALESCE(?safetyScore, 0)) ?label"
    elif sort_by == "faers_reports":
        order_clause = "ORDER BY DESC(COALESCE(?faersReports, 0)) ?label"
    elif sort_by == "name":
        order_clause = "ORDER BY ?label"
    elif q:
        safe_q_ord = _escape_sparql_literal(q)
        # Saat user mengetik q (mis. "para"), prioritaskan exact -> prefix (diawali) -> contains di nama -> katalog ID -> alfabet
        order_clause = (
            f'ORDER BY '
            f'IF(LCASE(STR(?label)) = LCASE("{safe_q_ord}"), 0, '
            f'IF(STRSTARTS(LCASE(STR(?label)), LCASE("{safe_q_ord}")), 1, '
            f'IF(CONTAINS(LCASE(STR(?label)), LCASE("{safe_q_ord}")), 2, 3))) '
            f'IF(COALESCE(STR(?catalogSource), "") = "IONI-ID", 0, IF(COALESCE(STR(?catalogSource), "") = "FDA-SPL-ID", 1, 2)) ?label'
        )
    else:
        # Prioritaskan katalog terkurasi IONI-ID, lalu lokalisasi FDA-SPL-ID, lalu OpenFDA Global
        order_clause = 'ORDER BY IF(COALESCE(STR(?catalogSource), "") = "IONI-ID", 0, IF(COALESCE(STR(?catalogSource), "") = "FDA-SPL-ID", 1, 2)) ?label'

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
      {early_pattern_block}
      {inner_opt_block}
      OPTIONAL {{ ?obat obat:skorKeamananEmpiris ?safetyScore . }}
      OPTIONAL {{ ?obat obat:jumlahLaporanFAERS ?faersReports . }}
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
  {early_pattern_block}
  {inner_opt_block}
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

    def _group_search_rows(raw_rows: list[dict[str, str]]) -> dict[str, DrugSearchItem]:
        out: dict[str, DrugSearchItem] = {}
        for row in raw_rows:
            uri = row.get("obat", "")
            if not uri:
                continue
            if uri not in out:
                out[uri] = DrugSearchItem(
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
            item = out[uri]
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
        return out

    grouped = _group_search_rows(rows)
    fuzzy_matched = False
    corrected_terms: list[str] = []
    ordered_items: list[DrugSearchItem] = list(grouped.values())

    # Fuzzy / typo fallback otomatis jika pencarian q atau indication tidak menemukan kecocokan langsung
    if not ordered_items and offset == 0 and ((q and len(q.strip()) >= 3) or (indication and len(indication.strip()) >= 3)):
        loaded = await fuzzy_search_index.ensure_loaded()
        if loaded and q and len(q.strip()) >= 3:
            fuzzy_hits = fuzzy_search_index.search_drugs_ranked(
                q.strip(),
                source=source,
                category=category,
                atc_prefix=atc_prefix,
                limit=min(limit, 50),
                allow_fuzzy=True,
            )
            if fuzzy_hits:
                uri_order = [h.entry.uri for h in fuzzy_hits]
                values_block = " ".join(f"<{u}>" for u in uri_order)
                fuzzy_query = f"""{SPARQL_PREFIXES}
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
  VALUES ?obat {{ {values_block} }}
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
  OPTIONAL {{ ?obat obat:skorKeamananEmpiris ?safetyScore . }}
  OPTIONAL {{ ?obat obat:jumlahLaporanFAERS ?faersReports . }}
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
"""
                try:
                    fuzzy_rows = await sparql_client.select(fuzzy_query)
                    fuzzy_grouped = _group_search_rows(fuzzy_rows)
                    ordered_items = [fuzzy_grouped[u] for u in uri_order if u in fuzzy_grouped]
                    if ordered_items:
                        fuzzy_matched = True
                        corrected_terms = list(
                            dict.fromkeys(h.matched_text for h in fuzzy_hits[:4] if h.matched_text)
                        )
                        query = fuzzy_query
                except FusekiError:
                    pass
        elif loaded and indication and len(indication.strip()) >= 3:
            resolved_inds = fuzzy_search_index.resolve_fuzzy_indication(indication.strip(), limit=3)
            if resolved_inds:
                ind_or = " || ".join(
                    f'(BOUND(?indicationLabel) && CONTAINS(LCASE(STR(?indicationLabel)), LCASE("{_escape_sparql_literal(term)}"))) '
                    f'|| (BOUND(?indicationAltLabel) && CONTAINS(LCASE(STR(?indicationAltLabel)), LCASE("{_escape_sparql_literal(term)}")))'
                    for term in resolved_inds
                )
                fuzzy_ind_filter = f"FILTER({ind_or})"
                fuzzy_ind_query = query.replace(filter_block, fuzzy_ind_filter, 1)
                try:
                    fuzzy_rows = await sparql_client.select(fuzzy_ind_query)
                    fuzzy_grouped = _group_search_rows(fuzzy_rows)
                    ordered_items = list(fuzzy_grouped.values())
                    if ordered_items:
                        fuzzy_matched = True
                        corrected_terms = resolved_inds
                        query = fuzzy_ind_query
                except FusekiError:
                    pass

    # Urutkan ulang hasil langsung berdasarkan relevansi prefix/merek saat sort default dipakai dengan q
    if q and not fuzzy_matched and sort_by == "source_then_name" and ordered_items:
        ordered_items = rank_search_items_by_query(ordered_items, q)

    parsed_total = (
        _parse_int(count_rows[0].get("total"))
        if count_rows and count_rows[0].get("total")
        else None
    )
    if fuzzy_matched:
        total_count = len(ordered_items)
    else:
        total_count = parsed_total if parsed_total is not None else (offset + len(ordered_items))
    current_page = (offset // limit) + 1
    total_pages = max(1, (total_count + limit - 1) // limit)

    return SparqlAPIResponse(
        status="success",
        data=[item.model_dump() for item in ordered_items],
        pagination=PaginationMeta(
            total=total_count,
            limit=limit,
            offset=offset,
            page=current_page,
            total_pages=total_pages,
            has_next=offset + len(ordered_items) < total_count,
            has_prev=offset > 0,
        ),
        fuzzy_matched=fuzzy_matched,
        corrected_terms=corrected_terms,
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

    demo_branches: list[str] = []
    if age_group:
        safe_age = _escape_sparql_literal(age_group.lower())
        demo_branches.append(
            f'{{ ?prof a obat:ProfilEfekSampingDemografis ; obat:kelompokUsia ?ageGroup . FILTER(LCASE(STR(?ageGroup)) = "{safe_age}") }}'
        )
    if sex:
        safe_sex = _escape_sparql_literal(sex.lower())
        demo_branches.append(
            f'{{ ?prof a obat:ProfilEfekSampingDemografis ; obat:jenisKelamin ?sexVal . FILTER(LCASE(STR(?sexVal)) = "{safe_sex}") }}'
        )

    if not demo_branches:
        demo_block = 'FILTER NOT EXISTS { ?prof a obat:ProfilEfekSampingDemografis . }'
    elif len(demo_branches) == 1:
        demo_block = demo_branches[0][1:-1].strip()
    else:
        demo_block = " UNION ".join(demo_branches)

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

    def _parse_reaction_rows(raw_rows: list[dict[str, str]]) -> list[ReactionDrugHit]:
        seen: set[tuple[str, str, str]] = set()
        out_hits: list[ReactionDrugHit] = []
        for row in raw_rows:
            uri = row.get("obat", "")
            eff = row.get("effLabel", "")
            if not uri or not eff:
                continue
            stratum_parts = [p for p in (row.get("ageGroup"), row.get("sexVal")) if p]
            stratum_str = ", ".join(stratum_parts)
            dedup_key = (uri, eff.lower(), stratum_str.lower())
            if dedup_key in seen:
                continue
            seen.add(dedup_key)
            out_hits.append(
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
                    stratum_info=stratum_str if stratum_parts else None,
                )
            )
        return out_hits

    hits = _parse_reaction_rows(rows)
    rxn_fuzzy = False
    rxn_corrected: list[str] = []

    if not hits and len(q.strip()) >= 3:
        loaded = await fuzzy_search_index.ensure_loaded()
        if loaded:
            resolved_rxns = fuzzy_search_index.resolve_fuzzy_reaction(q.strip(), limit=3)
            if resolved_rxns:
                or_clause = " || ".join(
                    f'CONTAINS(LCASE(STR(?effLabel)), LCASE("{_escape_sparql_literal(term)}")) '
                    f'|| (BOUND(?effAltLabel) && CONTAINS(LCASE(STR(?effAltLabel)), LCASE("{_escape_sparql_literal(term)}")))'
                    for term in resolved_rxns
                )
                fuzzy_rxn_query = query.replace(
                    f'CONTAINS(LCASE(STR(?effLabel)), LCASE("{safe_q}"))\n    || (BOUND(?effAltLabel) && CONTAINS(LCASE(STR(?effAltLabel)), LCASE("{safe_q}")))',
                    or_clause,
                    1,
                )
                try:
                    fuzzy_rows = await sparql_client.select(fuzzy_rxn_query)
                    fuzzy_hits = _parse_reaction_rows(fuzzy_rows)
                    if fuzzy_hits:
                        hits = fuzzy_hits
                        rxn_fuzzy = True
                        rxn_corrected = resolved_rxns
                        query = fuzzy_rxn_query
                except FusekiError:
                    pass

    return SparqlAPIResponse(
        status="success",
        data=[h.model_dump() for h in hits],
        fuzzy_matched=rxn_fuzzy,
        corrected_terms=rxn_corrected,
        sparql_query_used=query,
    )


@router.post("/interactions/check", response_model=SparqlAPIResponse)
async def check_multi_drug_interactions(payload: InteractionCheckRequest) -> SparqlAPIResponse:
    """Multi-Drug Interaction & Polypharmacy Checker (IONI BPOM + OpenFDA Drug Label SPL + FAERS)."""
    deduped_terms: list[str] = []
    seen_input_lower: set[str] = set()
    for raw in payload.drug_ids:
        cleaned = _escape_sparql_literal(raw)
        if len(cleaned) < 2:
            continue
        low = cleaned.lower()
        if low not in seen_input_lower:
            seen_input_lower.add(low)
            deduped_terms.append(cleaned)

    if len(deduped_terms) < 2:
        raise HTTPException(
            status_code=400,
            detail="Minimal masukkan 2 obat berbeda (minimal 2 karakter per nama/ID) untuk mengecek interaksi.",
        )

    values_rows = " ".join(
        f'({idx} "{t}")' for idx, t in enumerate(deduped_terms)
    )

    query = f"""{SPARQL_PREFIXES}
SELECT DISTINCT
  ?node ?obatA ?labelA ?obatB ?labelB
  ?kind ?severity ?rolePattern ?desc ?source
  ?coCount ?deathCount ?hospCount ?topReactions
WHERE {{
  VALUES (?slotA ?termA) {{ {values_rows} }}
  ?obatA a schema:Drug ; rdfs:label ?labelA ; obat:mengandungZatAktif ?zatA .
  FILTER(
    LCASE(REPLACE(STR(?obatA), "^.*[/#]", "")) = LCASE(?termA)
    || CONTAINS(LCASE(STR(?labelA)), LCASE(?termA))
  )

  VALUES (?slotB ?termB) {{ {values_rows} }}
  ?obatB a schema:Drug ; rdfs:label ?labelB ; obat:mengandungZatAktif ?zatB .
  FILTER(
    LCASE(REPLACE(STR(?obatB), "^.*[/#]", "")) = LCASE(?termB)
    || CONTAINS(LCASE(STR(?labelB)), LCASE(?termB))
  )

  FILTER(?slotA < ?slotB && ?obatA != ?obatB && ?zatA != ?zatB)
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
    ?zatA obat:berinteraksiDengan ?zatB .
    FILTER NOT EXISTS {{
      ?existingInter a obat:InteraksiObat ;
                     obat:melibatkanZat ?zatA ;
                     obat:melibatkanZat ?zatB .
    }}
    BIND(CONCAT("direct:", STR(?zatA), "|", STR(?zatB)) AS ?node)
    BIND("clinical_interaction" AS ?kind)
    BIND("Sedang" AS ?severity)
    BIND("Tercatat adanya potensi interaksi antara zat aktif kedua obat ini pada Knowledge Graph. Konsultasikan dengan dokter atau apoteker sebelum mengonsumsi bersamaan." AS ?desc)
    BIND("MediFinder KG" AS ?source)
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
    seen_keys: set[tuple[str, str, str, str, str, str]] = set()
    for row in rows:
        id_a = _extract_id(row.get("obatA", ""))
        id_b = _extract_id(row.get("obatB", ""))
        kind = row.get("kind", "clinical_interaction")
        source = row.get("source") or "MediFinder KG"
        node_uri = row.get("node") or ""
        role_pat = row.get("rolePattern") or ""
        key = (id_a, id_b, kind, source, node_uri, role_pat)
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


@router.get("/taxonomy/groups", response_model=SparqlAPIResponse)
async def get_therapeutic_groups(
    source: str | None = Query(default="ID", description="Filter sumber katalog (ID | IONI-ID | FDA-SPL-ID | OpenFDA | ALL)"),
) -> SparqlAPIResponse:
    """Mengambil grup terapi SKOS Top Concept beserta jumlah obat via SPARQL 1.1 Property Path skos:broader* & GROUP BY."""
    src_filter = ""
    if source and source.upper() != "ALL":
        safe_src = _escape_sparql_literal(source)
        if safe_src.upper() == "ID":
            src_filter = '?obat obat:sumberKatalog ?catSrc . FILTER(LCASE(STR(?catSrc)) IN ("ioni-id", "fda-spl-id"))'
        else:
            src_filter = f'?obat obat:sumberKatalog ?catSrc . FILTER(LCASE(STR(?catSrc)) = LCASE("{safe_src}"))'

    query = f"""{SPARQL_PREFIXES}
SELECT ?group ?groupLabel (COUNT(DISTINCT ?obat) AS ?drugCount)
WHERE {{
  ?group skos:topConceptOf data:SkemaTaksonomiMediFinder ;
         skos:prefLabel ?groupLabel .
  OPTIONAL {{
    ?obat a schema:Drug ;
          obat:termasukKelasTerapi/skos:broader* ?group .
    {src_filter}
  }}
}}
GROUP BY ?group ?groupLabel
ORDER BY DESC(?drugCount) ?groupLabel
"""
    try:
        rows = await sparql_client.select(query)
    except FusekiConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except FusekiQueryError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    groups = [
        TherapeuticGroupItem(
            id=_extract_id(r.get("group", "")),
            uri=r.get("group", ""),
            label=r.get("groupLabel", _extract_id(r.get("group", ""))),
            drug_count=_parse_int(r.get("drugCount")) or 0,
        )
        for r in rows
        if r.get("group")
    ]
    return SparqlAPIResponse(
        status="success",
        data=[g.model_dump() for g in groups],
        sparql_query_used=query,
    )


@router.get("/interactions/ask", response_model=SparqlAPIResponse)
async def ask_drug_interaction(
    drug_a: str = Query(..., min_length=2, description="ID atau nama obat pertama"),
    drug_b: str = Query(..., min_length=2, description="ID atau nama obat kedua"),
) -> SparqlAPIResponse:
    """Pengecekan cepat interaksi dua obat dengan SPARQL ASK (Pertemuan 9: Open World Assumption)."""
    safe_a = _escape_sparql_literal(drug_a)
    safe_b = _escape_sparql_literal(drug_b)

    query = f"""{SPARQL_PREFIXES}
ASK {{
  ?obatA a schema:Drug ; rdfs:label ?labelA ; obat:mengandungZatAktif ?zatA .
  FILTER(
    LCASE(REPLACE(STR(?obatA), "^.*[/#]", "")) = LCASE("{safe_a}")
    || CONTAINS(LCASE(STR(?labelA)), LCASE("{safe_a}"))
  )
  ?obatB a schema:Drug ; rdfs:label ?labelB ; obat:mengandungZatAktif ?zatB .
  FILTER(
    LCASE(REPLACE(STR(?obatB), "^.*[/#]", "")) = LCASE("{safe_b}")
    || CONTAINS(LCASE(STR(?labelB)), LCASE("{safe_b}"))
  )
  FILTER(?zatA != ?zatB)
  {{
    ?zatA obat:berinteraksiDengan ?zatB .
  }}
  UNION
  {{
    ?inter a obat:InteraksiObat ;
           obat:melibatkanZat ?zatA ;
           obat:melibatkanZat ?zatB .
  }}
}}
"""
    try:
        has_inter = await sparql_client.ask(query)
    except FusekiConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except FusekiQueryError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    note = (
        "Ditemukan catatan interaksi obat pada Knowledge Graph (IONI BPOM / OpenFDA SPL). Gunakan tab Cek Interaksi untuk melihat tingkat keparahan dan mekanismenya."
        if has_inter
        else "Berdasarkan Open World Assumption (OWA), hasil ASK=false berarti interaksi antara kedua obat belum tercatat di Knowledge Graph saat ini, bukan jaminan klinis bebas interaksi."
    )
    data = InteractionAskData(
        drug_a=drug_a,
        drug_b=drug_b,
        has_recorded_interaction=has_inter,
        open_world_note=note,
    )
    return SparqlAPIResponse(
        status="success",
        data=data.model_dump(),
        sparql_query_used=query,
    )


@router.get("/analytics/quality", response_model=SparqlAPIResponse)
async def get_quality_analytics() -> SparqlAPIResponse:
    """Audit kelengkapan Knowledge Graph menggunakan FILTER NOT EXISTS, GROUP BY, dan COUNT(DISTINCT) (Pertemuan 10)."""
    summary_query = f"""{SPARQL_PREFIXES}
SELECT
  (COUNT(DISTINCT ?allDrug) AS ?totalDrugs)
  (COUNT(DISTINCT ?ioniDrug) AS ?ioniCount)
  (COUNT(DISTINCT ?fdaSplIdDrug) AS ?fdaSplIdCount)
  (COUNT(DISTINCT ?fdaDrug) AS ?openfdaCount)
  (COUNT(DISTINCT ?noAtc) AS ?missingAtc)
  (COUNT(DISTINCT ?noDose) AS ?missingDosage)
  (COUNT(DISTINCT ?noMoaId) AS ?missingMoaIdIoni)
  (COUNT(DISTINCT ?noInter) AS ?missingInter)
WHERE {{
  {{ ?allDrug a schema:Drug . }}
  UNION
  {{ ?ioniDrug a schema:Drug ; obat:sumberKatalog "IONI-ID" . }}
  UNION
  {{ ?fdaSplIdDrug a schema:Drug ; obat:sumberKatalog "FDA-SPL-ID" . }}
  UNION
  {{ ?fdaDrug a schema:Drug ; obat:sumberKatalog "OpenFDA" . }}
  UNION
  {{
    ?noAtc a schema:Drug .
    FILTER NOT EXISTS {{ ?noAtc obat:kodeATC ?c . }}
  }}
  UNION
  {{
    ?noDose a schema:Drug .
    FILTER NOT EXISTS {{ ?noDose obat:dosisDewasa ?d . }}
  }}
  UNION
  {{
    ?noMoaId a schema:Drug ; obat:sumberKatalog ?idSrc .
    FILTER(?idSrc IN ("IONI-ID", "FDA-SPL-ID"))
    FILTER NOT EXISTS {{ ?noMoaId obat:mekanismeKerjaID ?m . }}
  }}
  UNION
  {{
    ?noInter a schema:Drug .
    FILTER NOT EXISTS {{ ?noInter obat:mengandungZatAktif ?z . ?z obat:berinteraksiDengan ?other . }}
  }}
}}
"""
    groups_query = f"""{SPARQL_PREFIXES}
SELECT ?group ?groupLabel (COUNT(DISTINCT ?obat) AS ?drugCount)
WHERE {{
  ?group skos:topConceptOf data:SkemaTaksonomiMediFinder ;
         skos:prefLabel ?groupLabel .
  ?obat a schema:Drug ;
        obat:sumberKatalog ?idSrc ;
        obat:termasukKelasTerapi/skos:broader* ?group .
  FILTER(?idSrc IN ("IONI-ID", "FDA-SPL-ID"))
}}
GROUP BY ?group ?groupLabel
HAVING (COUNT(DISTINCT ?obat) > 0)
ORDER BY DESC(?drugCount) ?groupLabel
"""
    try:
        sum_rows, grp_rows = await asyncio.gather(
            sparql_client.select(summary_query),
            sparql_client.select(groups_query),
        )
    except FusekiConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except FusekiQueryError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    srow = sum_rows[0] if sum_rows else {}
    analytics = QualityAnalyticsData(
        total_drugs=_parse_int(srow.get("totalDrugs")) or 0,
        ioni_curated_count=_parse_int(srow.get("ioniCount")) or 0,
        fda_spl_localized_count=_parse_int(srow.get("fdaSplIdCount")) or 0,
        openfda_count=_parse_int(srow.get("openfdaCount")) or 0,
        missing_atc_count=_parse_int(srow.get("missingAtc")) or 0,
        missing_dosage_count=_parse_int(srow.get("missingDosage")) or 0,
        missing_moa_id_ioni_count=_parse_int(srow.get("missingMoaIdIoni")) or 0,
        missing_interactions_count=_parse_int(srow.get("missingInter")) or 0,
        by_therapeutic_group=[
            TherapeuticGroupItem(
                id=_extract_id(r.get("group", "")),
                uri=r.get("group", ""),
                label=r.get("groupLabel", ""),
                drug_count=_parse_int(r.get("drugCount")) or 0,
            )
            for r in grp_rows
            if r.get("group")
        ],
    )
    return SparqlAPIResponse(
        status="success",
        data=analytics.model_dump(),
        sparql_query_used=summary_query,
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
SELECT
  ?obat ?label ?description ?route ?adultDose
  (GROUP_CONCAT(DISTINCT STR(?brandName); SEPARATOR="||") AS ?brandNames)
  (GROUP_CONCAT(DISTINCT STR(?ingredientLabel); SEPARATOR="||") AS ?ingredients)
  (GROUP_CONCAT(DISTINCT STR(?indicationLabel); SEPARATOR="||") AS ?indications)
  (GROUP_CONCAT(DISTINCT STR(?sideEffect); SEPARATOR="||") AS ?sideEffects)
WHERE {{
  {{
    SELECT DISTINCT ?obat ?label
    WHERE {{
      ?obat a schema:Drug ;
            rdfs:label ?label .
    }}
    ORDER BY ?label
    LIMIT 200
  }}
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
GROUP BY ?obat ?label ?description ?route ?adultDose
ORDER BY ?label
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
        for val in (row.get("brandNames") or "").split("||"):
            _append_unique(entry["brand_names"], val.strip())
        _append_unique(entry["brand_names"], row.get("brandName"))
        for val in (row.get("ingredients") or "").split("||"):
            _append_unique(entry["active_ingredients"], val.strip())
        _append_unique(entry["active_ingredients"], row.get("ingredientLabel"))
        for val in (row.get("indications") or "").split("||"):
            _append_unique(entry["indications"], val.strip())
        _append_unique(entry["indications"], row.get("indicationLabel"))
        for val in (row.get("sideEffects") or "").split("||"):
            _append_unique(entry["side_effects"], val.strip())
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
            filtered_root = etree.Element("drugs", xpath=xpath)
        except (etree.XPathError, ValueError) as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Ekspresi XPath tidak valid: {exc}",
            ) from exc

        if isinstance(matched, list):
            for node in matched:
                if isinstance(node, etree._Element):
                    filtered_root.append(copy.deepcopy(node))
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
    demo_conds: list[str] = []
    if age_group:
        demo_conds.append(f'(BOUND(?ageGroup) && LCASE(STR(?ageGroup)) = LCASE("{_escape_sparql_literal(age_group)}"))')
    if sex:
        demo_conds.append(f'(BOUND(?sexVal) && LCASE(STR(?sexVal)) = LCASE("{_escape_sparql_literal(sex)}"))')
    extra_filter = f"FILTER({' || '.join(demo_conds)})" if demo_conds else ""

    query = f"""{SPARQL_PREFIXES}
SELECT DISTINCT
  ?obat ?label ?ageGroup ?sexVal ?strataTotal ?effLabel ?effAltLabel ?reportCount ?seriousCount
WHERE {{
  {_single_drug_selector(safe_id)}
  ?obat obat:memilikiProfilEfekSamping ?prof .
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


@router.get("/drugs/{drug_id}/rdf")
async def get_drug_rdf(
    drug_id: str,
    format: str = Query(
        default="turtle",
        description="Format serialisasi RDF: turtle | jsonld | xml | nt",
    ),
) -> Response:
    """Mengekspor graf RDF satu obat via SPARQL CONSTRUCT dalam 4 format serialisasi (Pertemuan 7 & 11)."""
    fmt_key = format.strip().lower()
    format_map = {
        "turtle": ("turtle", "text/turtle; charset=utf-8", "ttl"),
        "ttl": ("turtle", "text/turtle; charset=utf-8", "ttl"),
        "jsonld": ("json-ld", "application/ld+json; charset=utf-8", "jsonld"),
        "json-ld": ("json-ld", "application/ld+json; charset=utf-8", "jsonld"),
        "xml": ("xml", "application/rdf+xml; charset=utf-8", "rdf"),
        "rdfxml": ("xml", "application/rdf+xml; charset=utf-8", "rdf"),
        "nt": ("nt", "application/n-triples; charset=utf-8", "nt"),
        "ntriples": ("nt", "application/n-triples; charset=utf-8", "nt"),
    }
    if fmt_key not in format_map:
        raise HTTPException(
            status_code=400,
            detail="Format RDF tidak didukung. Pilih: turtle, jsonld, xml, atau nt.",
        )

    safe_id = _escape_sparql_literal(drug_id)
    construct_query = f"""{SPARQL_PREFIXES}
CONSTRUCT {{
  ?obat a schema:Drug, obat:Obat ;
        rdfs:label ?label ;
        schema:description ?description ;
        obat:sumberKatalog ?catalogSource ;
        obat:mekanismeKerjaID ?moaId ;
        obat:namaDagang ?brandName ;
        obat:golonganObat ?drugCategory ;
        obat:hargaHET ?hetPrice ;
        obat:wajibResep ?requiresPrescription ;
        obat:dosisDewasa ?adultDose ;
        obat:dosisAnak ?childDose ;
        obat:dosisMaksimalHarian ?maxDailyDose ;
        obat:rutePemberian ?route ;
        obat:kodeATC ?atcCode ;
        obat:kodeUNII ?unii ;
        obat:drugbankId ?drugbankId ;
        obat:mengandungZatAktif ?ing ;
        obat:mengobatiPenyakit ?indNode ;
        obat:termasukKelasTerapi ?classNode ;
        dc:title ?dcTitle ;
        dc:source ?dcSource ;
        dc:publisher ?dcPublisher ;
        dc:creator ?dcCreator ;
        dc:date ?dcDate ;
        dc:language ?dcLanguage ;
        dct:identifier ?dctId ;
        prov:wasDerivedFrom ?provSrc ;
        owl:sameAs ?dbpediaUri ;
        rdfs:seeAlso ?seeAlsoUri .
  ?ing a obat:ZatAktif ; rdfs:label ?ingLabel .
  ?indNode a obat:Penyakit ; rdfs:label ?indLabel .
  ?classNode a obat:KelasTerapi ; rdfs:label ?classLabel ; skos:broader ?broaderClass .
}}
WHERE {{
  {_single_drug_selector(safe_id)}
  OPTIONAL {{ ?obat schema:description ?description . }}
  OPTIONAL {{ ?obat obat:sumberKatalog ?catalogSource . }}
  OPTIONAL {{ ?obat obat:mekanismeKerjaID ?moaId . }}
  OPTIONAL {{ ?obat obat:namaDagang ?brandName . }}
  OPTIONAL {{ ?obat obat:golonganObat ?drugCategory . }}
  OPTIONAL {{ ?obat obat:hargaHET ?hetPrice . }}
  OPTIONAL {{ ?obat obat:wajibResep ?requiresPrescription . }}
  OPTIONAL {{ ?obat obat:dosisDewasa ?adultDose . }}
  OPTIONAL {{ ?obat obat:dosisAnak ?childDose . }}
  OPTIONAL {{ ?obat obat:dosisMaksimalHarian ?maxDailyDose . }}
  OPTIONAL {{ ?obat obat:rutePemberian ?route . }}
  OPTIONAL {{ ?obat obat:kodeATC ?atcCode . }}
  OPTIONAL {{ ?obat obat:kodeUNII ?unii . }}
  OPTIONAL {{ ?obat obat:drugbankId ?drugbankId . }}
  OPTIONAL {{
    ?obat obat:mengandungZatAktif ?ing .
    OPTIONAL {{ ?ing rdfs:label ?ingLabel . }}
  }}
  OPTIONAL {{
    ?obat obat:mengobatiPenyakit ?indNode .
    OPTIONAL {{ ?indNode rdfs:label ?indLabel . }}
  }}
  OPTIONAL {{
    ?obat obat:termasukKelasTerapi ?classNode .
    OPTIONAL {{ ?classNode rdfs:label ?classLabel . }}
    OPTIONAL {{ ?classNode skos:broader ?broaderClass . }}
  }}
  OPTIONAL {{ ?obat dc:title ?dcTitle . }}
  OPTIONAL {{ ?obat dc:source ?dcSource . }}
  OPTIONAL {{ ?obat dc:publisher ?dcPublisher . }}
  OPTIONAL {{ ?obat dc:creator ?dcCreator . }}
  OPTIONAL {{ ?obat dc:date ?dcDate . }}
  OPTIONAL {{ ?obat dc:language ?dcLanguage . }}
  OPTIONAL {{ ?obat dct:identifier ?dctId . }}
  OPTIONAL {{ ?obat prov:wasDerivedFrom ?provSrc . }}
  OPTIONAL {{ ?obat owl:sameAs ?dbpediaUri . }}
  OPTIONAL {{ ?obat rdfs:seeAlso ?seeAlsoUri . }}
}}
"""
    try:
        graph = await sparql_client.construct(construct_query)
    except FusekiConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except FusekiQueryError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    if len(graph) == 0:
        raise HTTPException(status_code=404, detail=f"Graf RDF untuk obat '{drug_id}' tidak ditemukan.")

    graph.bind("obat", "http://medifinder.org/ontology/obat#")
    graph.bind("data", "http://medifinder.org/resource/obat/")
    graph.bind("schema", "https://schema.org/")
    graph.bind("skos", "http://www.w3.org/2004/02/skos/core#")
    graph.bind("dc", "http://purl.org/dc/elements/1.1/")
    graph.bind("dct", "http://purl.org/dc/terms/")
    graph.bind("prov", "http://www.w3.org/ns/prov#")

    rdflib_fmt, media_type, ext = format_map[fmt_key]
    serialized = graph.serialize(format=rdflib_fmt)
    content = serialized.encode("utf-8") if isinstance(serialized, str) else serialized
    safe_fname = _sanitize_header_filename(drug_id)
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'inline; filename="{safe_fname}.{ext}"'},
    )


@lru_cache(maxsize=1)
def _load_catalog_xml_lookup(xml_path_str: str) -> dict[str, tuple[str | None, str | None]]:
    """Indeks ringan drug_id -> (drugbank_id, generic_name_lower) agar drugs.xml (24 MB) tidak diparse ulang tiap request."""
    lookup: dict[str, tuple[str | None, str | None]] = {}
    tree = etree.parse(xml_path_str)
    for node in tree.findall(".//drug"):
        did = (node.findtext("drug_id") or "").strip().lower()
        if not did:
            continue
        dbid = (node.findtext("external_links/drugbank_id") or "").strip() or None
        gname = (node.findtext("generic_name") or "").strip().lower() or None
        lookup[did] = (dbid, gname)
    return lookup


@lru_cache(maxsize=1)
def _load_drugbank_xml_index(xml_path_str: str) -> tuple[dict[str, bytes], dict[str, bytes]]:
    """Indeks ringan DrugBank ID & nama -> bytes XML per obat agar drugs_drugbank.xml tidak diparse ulang tiap request."""
    by_id: dict[str, bytes] = {}
    by_name: dict[str, bytes] = {}
    ns = {"db": "http://www.drugbank.ca"}
    tree = etree.parse(xml_path_str)
    for drug_el in tree.xpath("//db:drug", namespaces=ns):
        if not isinstance(drug_el, etree._Element):
            continue
        xml_bytes = etree.tostring(
            drug_el,
            xml_declaration=True,
            encoding="UTF-8",
            pretty_print=True,
        )
        for dbid_el in drug_el.xpath("db:drugbank-id", namespaces=ns):
            if isinstance(dbid_el, etree._Element) and dbid_el.text:
                by_id.setdefault(dbid_el.text.strip(), xml_bytes)
        name_el = drug_el.find("{http://www.drugbank.ca}name")
        if name_el is not None and name_el.text:
            by_name.setdefault(name_el.text.strip().lower(), xml_bytes)
    return by_id, by_name


def _lookup_cached_drugbank_xml(drug_id: str) -> bytes | None:
    target_dbid = drug_id.strip()
    target_name_low = drug_id.strip().lower()

    catalog_xml_path = resolve_project_file("data/processed/drugs.xml")
    if catalog_xml_path and catalog_xml_path.exists():
        try:
            cat_lookup = _load_catalog_xml_lookup(str(catalog_xml_path))
            mapped = cat_lookup.get(target_name_low)
            if mapped:
                if mapped[0]:
                    target_dbid = mapped[0]
                if mapped[1]:
                    target_name_low = mapped[1]
        except Exception:
            pass

    db_xml_path = resolve_project_file("data/processed/drugs_drugbank.xml")
    if db_xml_path and db_xml_path.exists():
        try:
            by_id, by_name = _load_drugbank_xml_index(str(db_xml_path))
            return (
                by_id.get(target_dbid)
                or by_id.get(drug_id.strip())
                or by_name.get(target_name_low)
            )
        except Exception:
            pass
    return None


@router.get("/drugs/{drug_id}/xml")
async def get_single_drug_drugbank_xml(drug_id: str) -> Response:
    """Mengekspor 1 obat dalam format XML terstandar DrugBank (drugbank.xsd) menggunakan XPath lxml (Pertemuan 2)."""
    safe_fname = _sanitize_header_filename(drug_id)
    cached_xml = await asyncio.to_thread(_lookup_cached_drugbank_xml, drug_id)
    if cached_xml is not None:
        return Response(
            content=cached_xml,
            media_type="application/xml; charset=utf-8",
            headers={"Content-Disposition": f'inline; filename="{safe_fname}.xml"'},
        )

    # Fallback: bangun XML DrugBank dari SPARQL Fuseki (mis. untuk obat OpenFDA Global)
    detail_resp = await get_drug_detail(drug_id)
    d = detail_resp.data
    drug_el = etree.Element(
        "drug",
        nsmap={None: "http://www.drugbank.ca"},
        type="small molecule",
    )
    etree.SubElement(drug_el, "drugbank-id", primary="true").text = (
        d.get("external_links", {}).get("drugbank_id") or d["id"]
    )
    etree.SubElement(drug_el, "name").text = d["name"]
    if d.get("description"):
        etree.SubElement(drug_el, "description").text = d["description"]
    if d.get("external_links", {}).get("cas_number"):
        etree.SubElement(drug_el, "cas-number").text = d["external_links"]["cas_number"]
    if d.get("external_links", {}).get("unii"):
        etree.SubElement(drug_el, "unii").text = d["external_links"]["unii"]
    if d.get("indications"):
        etree.SubElement(drug_el, "indication").text = "; ".join(d["indications"])
    moa = d.get("mechanism_of_action_id") or d.get("fda_label", {}).get("mechanism_of_action")
    if moa:
        etree.SubElement(drug_el, "mechanism-of-action").text = moa
    if d.get("external_links", {}).get("elimination_half_life"):
        etree.SubElement(drug_el, "half-life").text = d["external_links"]["elimination_half_life"]
    xml_bytes = etree.tostring(
        drug_el,
        xml_declaration=True,
        encoding="UTF-8",
        pretty_print=True,
    )
    return Response(
        content=xml_bytes,
        media_type="application/xml; charset=utf-8",
        headers={"Content-Disposition": f'inline; filename="{safe_fname}.xml"'},
    )


@router.get("/drugs/{drug_id}/reasoning", response_model=SparqlAPIResponse)
async def get_drug_reasoning_trace(drug_id: str) -> SparqlAPIResponse:
    """Menampilkan jejak fakta Asserted vs hasil Inferensi OWL 2 RL untuk 1 obat (Pertemuan 12)."""
    safe_id = _escape_sparql_literal(drug_id)
    query = f"""{SPARQL_PREFIXES}
SELECT DISTINCT
  ?obat ?label ?tclassLabel ?topGroupLabel
  ?indLabel ?symTargetLabel ?equivDrugLabel ?atcCode ?atcLabel
WHERE {{
  {_single_drug_selector(safe_id)}
  OPTIONAL {{
    ?obat obat:termasukKelasTerapi ?tc .
    OPTIONAL {{ ?tc rdfs:label ?tclassLabel . }}
    OPTIONAL {{
      ?tc skos:broader+ ?topG .
      ?topG skos:topConceptOf data:SkemaTaksonomiMediFinder ;
            skos:prefLabel ?topGroupLabel .
    }}
  }}
  OPTIONAL {{
    ?ind obat:diobatiOleh ?obat ;
         rdfs:label ?indLabel .
  }}
  OPTIONAL {{
    ?obat obat:mengandungZatAktif ?zat .
    ?zat obat:berinteraksiDengan ?symTarget .
    FILTER(?symTarget != ?zat)
    OPTIONAL {{ ?symTarget rdfs:label ?symTargetLabel . }}
  }}
  OPTIONAL {{
    ?obat obat:memilikiEfekSamaDengan ?eqDrug .
    FILTER(?eqDrug != ?obat)
    OPTIONAL {{ ?eqDrug rdfs:label ?equivDrugLabel . }}
  }}
  OPTIONAL {{
    ?obat obat:memilikiKelasATC ?leafAtc .
    ?leafAtc skos:broader* ?atcNode .
    ?atcNode obat:kodeATC ?atcCode ;
             skos:prefLabel ?atcLabel .
  }}
}}
LIMIT 120
"""
    try:
        rows = await sparql_client.select(query)
    except FusekiConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except FusekiQueryError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    if not rows:
        raise HTTPException(status_code=404, detail=f"Obat '{drug_id}' tidak ditemukan.")

    first = rows[0]
    uri = first.get("obat", "")
    tclasses: list[str] = []
    top_groups: list[str] = []
    inverse_indications: list[str] = []
    symmetric_interactions: list[str] = []
    transitive_equivalents: list[str] = []
    atc_ancestors: list[str] = []

    for r in rows:
        if uri and r.get("obat") and r.get("obat") != uri:
            continue
        _append_unique(tclasses, r.get("tclassLabel"))
        _append_unique(top_groups, r.get("topGroupLabel"))
        _append_unique(inverse_indications, r.get("indLabel"))
        _append_unique(symmetric_interactions, r.get("symTargetLabel"))
        _append_unique(transitive_equivalents, r.get("equivDrugLabel"))
        if r.get("atcCode") and r.get("atcLabel"):
            _append_unique(atc_ancestors, f"{r['atcCode']} ({r['atcLabel']})")

    summary = DrugReasoningSummary(
        drug_id=_extract_id(uri) or drug_id,
        drug_uri=uri,
        drug_name=first.get("label", drug_id),
        asserted_facts={
            "rdf_type_asserted": "obat:Obat",
            "therapeutic_classes": tclasses,
        },
        inferred_relations={
            "superclass_entailment": ["schema:Drug (via obat:Obat rdfs:subClassOf schema:Drug)"],
            "skos_top_groups_property_path": top_groups,
            "inverse_diobatiOleh_indications": inverse_indications,
            "symmetric_berinteraksiDengan_targets": symmetric_interactions[:15],
            "transitive_memilikiEfekSamaDengan": transitive_equivalents[:12],
            "atc_skos_broader_ancestors": atc_ancestors,
        },
        axioms_applied=[
            "rdfs:subClassOf (obat:Obat -> schema:Drug)",
            "owl:inverseOf (obat:mengobatiPenyakit <-> obat:diobatiOleh)",
            "owl:SymmetricProperty (obat:berinteraksiDengan)",
            "owl:SymmetricProperty + owl:TransitiveProperty (obat:memilikiEfekSamaDengan)",
            "owl:propertyChainAxiom (memilikiKomposisi o merujukZatAktif -> mengandungZatAktif)",
            "SPARQL 1.1 Property Path (skos:broader* / skos:broader+)",
        ],
    )
    return SparqlAPIResponse(
        status="success",
        data=summary.model_dump(),
        sparql_query_used=query,
    )


@router.get("/drugs/{drug_id}", response_model=SparqlAPIResponse)
async def get_drug_detail(drug_id: str) -> SparqlAPIResponse:
    """Mengambil DrugCard lengkap bergaya DrugBank: monograf, SPL, hierarki ATC, MoA/EPC, interaksi reified, FAERS & demografi."""
    safe_id = _escape_sparql_literal(drug_id)

    core_query = f"""{SPARQL_PREFIXES}
SELECT
  ?obat ?label ?catalogSource ?description ?moaId
  ?therapeuticClass
  ?adultDose ?childDose ?maxDailyDose ?route
  ?dcTitle ?dcCreator ?dcSubject ?dcPublisher ?dcSource ?dcDate ?dcLanguage ?dcDescription ?dcType ?dcFormat ?dcIdentifier ?dcRights
  ?drugCategory ?dosageForm ?packaging ?hetPrice ?requiresPrescription
  ?dbpediaUri ?drugbankId ?drugbankUrl ?atcCode ?casNumber ?unii ?rxcui
  ?bioavailability ?halfLife
  ?splSetId ?fdaLabelUrl ?moaText ?clinPharm ?contraind ?warnings ?interSummary
  ?safetyScore ?faersReports ?faersSerious ?faersFatal ?faersHosp ?faersLt
  (GROUP_CONCAT(DISTINCT STR(?brandName); SEPARATOR="||") AS ?brandNames)
  (GROUP_CONCAT(DISTINCT STR(?ingredientLabel); SEPARATOR="||") AS ?ingredients)
  (GROUP_CONCAT(DISTINCT STR(?indicationLabel); SEPARATOR="||") AS ?indications)
  (GROUP_CONCAT(DISTINCT STR(?sideEffect); SEPARATOR="||") AS ?sideEffects)
  (GROUP_CONCAT(DISTINCT STR(?secondarySideEffect); SEPARATOR="||") AS ?secondarySideEffects)
  (GROUP_CONCAT(DISTINCT STR(?foodInteraction); SEPARATOR="||") AS ?foodInteractions)
WHERE {{
  {_single_drug_selector(safe_id)}

  OPTIONAL {{ ?obat obat:sumberKatalog ?catalogSource . }}
  OPTIONAL {{ ?obat obat:namaDagang ?brandName . }}
  OPTIONAL {{ ?obat schema:description ?description . }}
  OPTIONAL {{ ?obat obat:mekanismeKerjaID ?moaId . }}
  OPTIONAL {{
    ?obat obat:mengandungZatAktif ?ing .
    OPTIONAL {{ ?ing rdfs:label ?ingredientLabel . }}
  }}
  OPTIONAL {{
    ?obat obat:termasukKelasTerapi ?classNode .
    OPTIONAL {{ ?classNode rdfs:label ?therapeuticClass . }}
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
  OPTIONAL {{ ?obat dc:subject ?dcSubject . }}
  OPTIONAL {{ ?obat dc:publisher ?dcPublisher . }}
  OPTIONAL {{ ?obat dc:source ?dcSource . }}
  OPTIONAL {{ ?obat dc:date ?dcDate . }}
  OPTIONAL {{ ?obat dc:language ?dcLanguage . }}
  OPTIONAL {{ ?obat dc:description ?dcDescription . }}
  OPTIONAL {{ ?obat dc:type ?dcType . }}
  OPTIONAL {{ ?obat dc:format ?dcFormat . }}
  OPTIONAL {{ ?obat dc:identifier ?dcIdentifier . }}
  OPTIONAL {{ ?obat dc:rights ?dcRights . }}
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
GROUP BY
  ?obat ?label ?catalogSource ?description ?moaId
  ?therapeuticClass
  ?adultDose ?childDose ?maxDailyDose ?route
  ?dcTitle ?dcCreator ?dcSubject ?dcPublisher ?dcSource ?dcDate ?dcLanguage ?dcDescription ?dcType ?dcFormat ?dcIdentifier ?dcRights
  ?drugCategory ?dosageForm ?packaging ?hetPrice ?requiresPrescription
  ?dbpediaUri ?drugbankId ?drugbankUrl ?atcCode ?casNumber ?unii ?rxcui
  ?bioavailability ?halfLife
  ?splSetId ?fdaLabelUrl ?moaText ?clinPharm ?contraind ?warnings ?interSummary
  ?safetyScore ?faersReports ?faersSerious ?faersFatal ?faersHosp ?faersLt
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
ORDER BY ?source ?severity ?targetLabel ?targetDrugLabel
LIMIT 120
"""

    related_query = f"""{SPARQL_PREFIXES}
SELECT DISTINCT ?relKind ?relDrug ?relLabel
WHERE {{
  {{
    {uri_ref} obat:mengandungZatAktif ?ing .
    ?relDrug a schema:Drug ;
             obat:mengandungZatAktif ?ing ;
             rdfs:label ?relLabel .
    FILTER(?relDrug != {uri_ref})
    BIND("ing" AS ?relKind)
  }}
  UNION
  {{
    {uri_ref} obat:termasukKelasTerapi ?classNode .
    ?relDrug a schema:Drug ;
             obat:termasukKelasTerapi ?classNode ;
             rdfs:label ?relLabel .
    FILTER(?relDrug != {uri_ref})
    BIND("class" AS ?relKind)
  }}
}}
ORDER BY ?relKind ?relLabel
LIMIT 80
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

    inter_rows, tax_rows, faers_rows, poly_rows, rel_rows = await asyncio.gather(
        _safe_select(interactions_query),
        _safe_select(taxonomy_query),
        _safe_select(faers_query),
        _safe_select(poly_query),
        _safe_select(related_query),
    )

    detail = DrugDetail(
        id=_extract_id(uri) or drug_id,
        uri=uri,
        name=first.get("label", drug_id),
        catalog_source=first.get("catalogSource") or None,
        description=first.get("description") or None,
        mechanism_of_action_id=first.get("moaId") or None,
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
            subject=first.get("dcSubject") or None,
            publisher=first.get("dcPublisher") or None,
            source=first.get("dcSource") or None,
            date=first.get("dcDate") or None,
            language=first.get("dcLanguage") or None,
            description=first.get("dcDescription") or None,
            type=first.get("dcType") or None,
            format=first.get("dcFormat") or None,
            identifier=first.get("dcIdentifier") or None,
            rights=first.get("dcRights") or None,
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
        if uri and row.get("obat") and row.get("obat") != uri:
            continue
        for val in (row.get("brandNames") or "").split("||"):
            _append_unique(detail.brand_names, val.strip())
        _append_unique(detail.brand_names, row.get("brandName"))
        for val in (row.get("ingredients") or "").split("||"):
            _append_unique(detail.active_ingredients, val.strip())
        _append_unique(detail.active_ingredients, row.get("ingredientLabel"))
        for val in (row.get("indications") or "").split("||"):
            _append_unique(detail.indications, val.strip())
        _append_unique(detail.indications, row.get("indicationLabel"))
        for val in (row.get("sideEffects") or "").split("||"):
            _append_unique(detail.side_effects, val.strip())
        _append_unique(detail.side_effects, row.get("sideEffect"))
        for val in (row.get("secondarySideEffects") or "").split("||"):
            _append_unique(detail.secondary_side_effects, val.strip())
        _append_unique(detail.secondary_side_effects, row.get("secondarySideEffect"))
        for val in (row.get("foodInteractions") or "").split("||"):
            _append_unique(detail.food_interactions, val.strip())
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

    for rrow in rel_rows:
        rkind = rrow.get("relKind")
        if rkind == "ing":
            _append_unique_related(
                detail.related_drugs.same_active_ingredient,
                rrow.get("relDrug"),
                rrow.get("relLabel"),
            )
        elif rkind == "class":
            _append_unique_related(
                detail.related_drugs.same_therapeutic_class,
                rrow.get("relDrug"),
                rrow.get("relLabel"),
            )

    # Interaksi Klinis Reified (IONI BPOM + OpenFDA Drug Label SPL)
    seen_inter_keys: set[tuple[str, str, str]] = set()
    for row in inter_rows:
        if not row.get("interNode") or not row.get("targetZat"):
            continue
        t_uri = row["targetZat"]
        src = row.get("source") or "IONI BPOM"
        ikey = (row["interNode"], t_uri, src)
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
    """Mengembalikan representasi JSON-LD (application/ld+json) multi-kosakata (schema.org + dct + obat + prov, Pertemuan 3 & 4)."""
    safe_id = _escape_sparql_literal(drug_id)

    query = f"""{SPARQL_PREFIXES}
SELECT
  ?obat ?label ?catalogSource ?description ?moaId
  ?route ?dosageForm ?requiresPrescription
  ?atcCode ?unii ?dbpediaUri ?drugbankUrl
  ?dcCreator ?dcPublisher ?dcSource ?dcDate ?dcLanguage ?dcRights ?dcIdentifier
  (GROUP_CONCAT(DISTINCT STR(?brandName); SEPARATOR="||") AS ?brandNames)
  (GROUP_CONCAT(DISTINCT CONCAT(STR(?ing), "::", COALESCE(STR(?ingredientLabel), "")); SEPARATOR="||") AS ?ingPairs)
  (GROUP_CONCAT(DISTINCT CONCAT(STR(?indNode), "::", COALESCE(STR(?indicationLabel), "")); SEPARATOR="||") AS ?indPairs)
  (GROUP_CONCAT(DISTINCT STR(?sideEffect); SEPARATOR="||") AS ?sideEffects)
  (GROUP_CONCAT(DISTINCT CONCAT(STR(?targetZat), "::", COALESCE(STR(?interactionLabel), "")); SEPARATOR="||") AS ?interPairs)
  (GROUP_CONCAT(DISTINCT STR(?provSrc); SEPARATOR="||") AS ?provSources)
WHERE {{
  {_single_drug_selector(safe_id)}

  OPTIONAL {{ ?obat obat:sumberKatalog ?catalogSource . }}
  OPTIONAL {{ ?obat obat:namaDagang ?brandName . }}
  OPTIONAL {{ ?obat schema:description ?description . }}
  OPTIONAL {{ ?obat obat:mekanismeKerjaID ?moaId . }}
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
  OPTIONAL {{ ?obat dc:creator ?dcCreator . }}
  OPTIONAL {{ ?obat dc:publisher ?dcPublisher . }}
  OPTIONAL {{ ?obat dc:source ?dcSource . }}
  OPTIONAL {{ ?obat dc:date ?dcDate . }}
  OPTIONAL {{ ?obat dc:language ?dcLanguage . }}
  OPTIONAL {{ ?obat dc:rights ?dcRights . }}
  OPTIONAL {{ ?obat dc:identifier ?dcIdentifier . }}
  OPTIONAL {{ ?obat prov:wasDerivedFrom ?provSrc . }}
}}
GROUP BY
  ?obat ?label ?catalogSource ?description ?moaId
  ?route ?dosageForm ?requiresPrescription
  ?atcCode ?unii ?dbpediaUri ?drugbankUrl
  ?dcCreator ?dcPublisher ?dcSource ?dcDate ?dcLanguage ?dcRights ?dcIdentifier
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
    lang = first.get("dcLanguage") or ("id" if first.get("catalogSource") == "IONI-ID" else "en")
    brand_names: list[str] = []
    ingredients: list[str] = []
    ingredient_nodes: list[dict[str, str]] = []
    seen_ing_iris: set[str] = set()
    indications: list[dict[str, str]] = []
    seen_ind_names: set[str] = set()
    warnings: list[str] = []
    interactions: list[dict[str, str]] = []
    seen_inter_names: set[str] = set()
    prov_sources: list[str] = []

    for row in rows:
        if uri and row.get("obat") and row.get("obat") != uri:
            continue
        for val in (row.get("brandNames") or "").split("||"):
            _append_unique(brand_names, val.strip())
        _append_unique(brand_names, row.get("brandName"))

        for pair in (row.get("ingPairs") or "").split("||"):
            if "::" in pair:
                ing_iri, ing_lbl = pair.split("::", 1)
                ing_iri, ing_lbl = ing_iri.strip(), ing_lbl.strip()
                if ing_lbl:
                    _append_unique(ingredients, ing_lbl)
                if ing_iri and ing_lbl and ing_iri not in seen_ing_iris:
                    seen_ing_iris.add(ing_iri)
                    ingredient_nodes.append({"@id": ing_iri, "@type": "Substance", "name": ing_lbl})
        _append_unique(ingredients, row.get("ingredientLabel"))
        if row.get("ing") and row.get("ingredientLabel") and row["ing"] not in seen_ing_iris:
            seen_ing_iris.add(row["ing"])
            ingredient_nodes.append(
                {"@id": row["ing"], "@type": "Substance", "name": row["ingredientLabel"]}
            )

        for pair in (row.get("indPairs") or "").split("||"):
            if "::" in pair:
                ind_iri, ind_lbl = pair.split("::", 1)
                ind_iri, ind_lbl = ind_iri.strip(), ind_lbl.strip()
                if ind_lbl and ind_lbl not in seen_ind_names:
                    seen_ind_names.add(ind_lbl)
                    ind_obj: dict[str, str] = {"@type": "MedicalIndication", "name": ind_lbl}
                    if ind_iri:
                        ind_obj["@id"] = ind_iri
                    indications.append(ind_obj)
        ind_lbl = row.get("indicationLabel")
        if ind_lbl and ind_lbl not in seen_ind_names:
            seen_ind_names.add(ind_lbl)
            ind_obj = {"@type": "MedicalIndication", "name": ind_lbl}
            if row.get("indNode"):
                ind_obj["@id"] = row["indNode"]
            indications.append(ind_obj)

        for val in (row.get("sideEffects") or "").split("||"):
            _append_unique(warnings, val.strip())
        _append_unique(warnings, row.get("sideEffect"))

        for pair in (row.get("interPairs") or "").split("||"):
            if "::" in pair:
                tgt_iri, inter_lbl = pair.split("::", 1)
                tgt_iri, inter_lbl = tgt_iri.strip(), inter_lbl.strip()
                if inter_lbl and inter_lbl not in seen_inter_names:
                    seen_inter_names.add(inter_lbl)
                    inter_obj: dict[str, str] = {"@type": "Drug", "name": inter_lbl}
                    if tgt_iri:
                        inter_obj["@id"] = tgt_iri
                    interactions.append(inter_obj)
        inter_lbl = row.get("interactionLabel")
        if inter_lbl and inter_lbl not in seen_inter_names:
            seen_inter_names.add(inter_lbl)
            inter_obj = {"@type": "Drug", "name": inter_lbl}
            if row.get("targetZat"):
                inter_obj["@id"] = row["targetZat"]
            interactions.append(inter_obj)

        for val in (row.get("provSources") or "").split("||"):
            _append_unique(prov_sources, val.strip())
        _append_unique(prov_sources, row.get("provSrc"))

    jsonld_payload: dict[str, Any] = {
        "@context": [
            "https://schema.org",
            {
                "@language": lang,
                "dct": "http://purl.org/dc/terms/",
                "obat": "http://medifinder.org/ontology/obat#",
                "prov": "http://www.w3.org/ns/prov#",
            },
        ],
        "@type": ["Drug", "obat:Obat"],
        "@id": uri,
        "name": first.get("label", drug_id),
    }

    if brand_names:
        jsonld_payload["alternateName"] = brand_names
    if first.get("description"):
        jsonld_payload["description"] = first["description"]
    if first.get("moaId"):
        jsonld_payload["obat:mekanismeKerjaID"] = {
            "@value": first["moaId"],
            "@language": "id",
        }
    if ingredients:
        jsonld_payload["activeIngredient"] = ", ".join(ingredients)
    if ingredient_nodes:
        jsonld_payload["obat:mengandungZatAktif"] = ingredient_nodes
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
        jsonld_payload["indication"] = indications
    if warnings:
        jsonld_payload["warning"] = "; ".join(warnings)
    if interactions:
        jsonld_payload["interactingDrug"] = interactions

    # Metadata Dublin Core & Provenance (Pertemuan 4 & 7)
    if first.get("dcCreator"):
        jsonld_payload["dct:creator"] = first["dcCreator"]
    if first.get("dcPublisher"):
        jsonld_payload["dct:publisher"] = first["dcPublisher"]
    if first.get("dcSource"):
        jsonld_payload["dct:source"] = first["dcSource"]
    if first.get("dcDate"):
        jsonld_payload["dct:modified"] = first["dcDate"]
    if first.get("dcIdentifier"):
        jsonld_payload["dct:identifier"] = first["dcIdentifier"]
    if first.get("dcRights"):
        jsonld_payload["dct:license"] = first["dcRights"]
    if prov_sources:
        jsonld_payload["prov:wasDerivedFrom"] = [{"@id": s} for s in prov_sources]

    return JSONResponse(
        content=jsonld_payload,
        media_type="application/ld+json",
    )
