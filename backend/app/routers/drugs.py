from typing import Any

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import JSONResponse
from lxml import etree

from app.core.config import get_settings
from app.schemas.drug import (
    DosageInfo,
    DrugDetail,
    DrugSearchItem,
    DublinCoreMetadata,
    ExternalLinkedData,
    FarmaplusProfile,
    HealthData,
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


def _parse_int(value: str | None) -> int | None:
    if not value:
        return None
    try:
        return int(float(value))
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


@router.get("/drugs/search", response_model=SparqlAPIResponse)
async def search_drugs(
    q: str | None = Query(default=None, description="Nama generik atau nama dagang obat"),
    indication: str | None = Query(
        default=None, description="Penyakit atau indikasi (termasuk skos:altLabel)"
    ),
    active_ingredient: str | None = Query(
        default=None, description="Zat aktif yang terkandung dalam obat"
    ),
    category: str | None = Query(
        default=None, description="Golongan obat Farmaplus (Obat Bebas, Obat Bebas Terbatas, Obat Keras)"
    ),
) -> SparqlAPIResponse:
    """Mencari obat berdasarkan nama generik/dagang, indikasi (skos:altLabel), zat aktif, atau golongan obat."""
    filters: list[str] = []

    if q:
        safe_q = _escape_sparql_literal(q)
        filters.append(
            f'FILTER(CONTAINS(LCASE(STR(?label)), LCASE("{safe_q}")) '
            f'|| (BOUND(?brandName) && CONTAINS(LCASE(STR(?brandName)), LCASE("{safe_q}"))) '
            f'|| (BOUND(?indicationLabel) && CONTAINS(LCASE(STR(?indicationLabel)), LCASE("{safe_q}"))) '
            f'|| (BOUND(?indicationAltLabel) && CONTAINS(LCASE(STR(?indicationAltLabel)), LCASE("{safe_q}"))))'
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

    filter_block = "\n  ".join(filters)

    query = f"""{SPARQL_PREFIXES}
SELECT DISTINCT
  ?obat ?label ?brandName ?ingredientLabel ?indicationLabel ?indicationAltLabel ?therapeuticClass
  ?drugCategory ?dosageForm ?packaging ?hetPrice ?requiresPrescription ?atcCode ?drugbankId
WHERE {{
  ?obat a schema:Drug ;
        rdfs:label ?label .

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
  {filter_block}
}}
ORDER BY ?label
LIMIT 150
"""

    try:
        rows = await sparql_client.select(query)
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
                therapeutic_class=row.get("therapeuticClass") or None,
                drug_category=row.get("drugCategory") or None,
                dosage_form=row.get("dosageForm") or None,
                packaging=row.get("packaging") or None,
                het_price_idr=_parse_int(row.get("hetPrice")),
                requires_prescription=_parse_bool(row.get("requiresPrescription")),
                atc_code=row.get("atcCode") or None,
                drugbank_id=row.get("drugbankId") or None,
            )
        item = grouped[uri]
        _append_unique(item.brand_names, row.get("brandName"))
        _append_unique(item.active_ingredients, row.get("ingredientLabel"))
        _append_unique(item.indications, row.get("indicationLabel"))
        if not item.therapeutic_class and row.get("therapeuticClass"):
            item.therapeutic_class = row["therapeuticClass"]

    return SparqlAPIResponse(
        status="success",
        data=[item.model_dump() for item in grouped.values()],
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
    ?obat obat:memilikiIndikasi ?ind .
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


@router.get("/drugs/{drug_id}", response_model=SparqlAPIResponse)
async def get_drug_detail(drug_id: str) -> SparqlAPIResponse:
    """Mengambil detail lengkap obat, dosis, indikasi, efek samping, Dublin Core, dan obat terkait."""
    safe_id = _escape_sparql_literal(drug_id)

    query = f"""{SPARQL_PREFIXES}
SELECT DISTINCT
  ?obat ?label ?brandName ?description
  ?ingredientLabel ?therapeuticClass
  ?adultDose ?childDose ?maxDailyDose ?route
  ?indicationLabel ?sideEffect ?secondarySideEffect
  ?dcTitle ?dcCreator ?dcPublisher ?dcSource ?dcDate ?dcLanguage ?dcDescription
  ?drugCategory ?dosageForm ?packaging ?hetPrice ?requiresPrescription
  ?dbpediaUri ?drugbankId ?drugbankUrl ?atcCode ?casNumber ?bioavailability ?halfLife
  ?sameIngDrug ?sameIngLabel
  ?sameClassDrug ?sameClassLabel
  ?interactionDrug ?interactionLabel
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
      ?sameIngDrug obat:mengandungZatAktif ?ing ;
                   rdfs:label ?sameIngLabel .
      FILTER(?sameIngDrug != ?obat)
    }}
  }}
  OPTIONAL {{
    ?obat obat:termasukKelasTerapi ?classNode .
    OPTIONAL {{ ?classNode rdfs:label ?therapeuticClass . }}
    OPTIONAL {{
      ?sameClassDrug obat:termasukKelasTerapi ?classNode ;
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
  OPTIONAL {{ ?obat obat:kodeATC ?atcCode . }}
  OPTIONAL {{ ?obat obat:nomorCAS ?casNumber . }}
  OPTIONAL {{ ?obat obat:bioavailabilitas ?bioavailability . }}
  OPTIONAL {{ ?obat obat:waktuParuhEliminasi ?halfLife . }}
  OPTIONAL {{
    ?obat obat:berinteraksiDengan ?interactionDrug .
    OPTIONAL {{ ?interactionDrug rdfs:label ?interactionLabel . }}
  }}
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
    uri = first.get("obat", "")
    detail = DrugDetail(
        id=_extract_id(uri) or drug_id,
        uri=uri,
        name=first.get("label", drug_id),
        description=first.get("description") or None,
        therapeutic_class=first.get("therapeuticClass") or None,
        dosage=DosageInfo(
            adult=first.get("adultDose") or None,
            child=first.get("childDose") or None,
            max_daily=first.get("maxDailyDose") or None,
            route=first.get("route") or None,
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
        _append_unique_related(
            detail.related_drugs.potential_interactions,
            row.get("interactionDrug"),
            row.get("interactionLabel"),
        )

    return SparqlAPIResponse(
        status="success",
        data=detail.model_dump(),
        sparql_query_used=query,
    )


@router.get("/drugs/{drug_id}/jsonld")
async def get_drug_jsonld(drug_id: str) -> JSONResponse:
    """Mengembalikan representasi JSON-LD (application/ld+json) sesuai kosakata https://schema.org/Drug."""
    safe_id = _escape_sparql_literal(drug_id)

    query = f"""{SPARQL_PREFIXES}
SELECT DISTINCT ?obat ?label ?brandName ?description ?ingredientLabel ?route ?indicationLabel ?sideEffect ?interactionLabel ?dosageForm ?requiresPrescription ?atcCode ?dbpediaUri ?drugbankUrl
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
  }}
  OPTIONAL {{ ?obat obat:rutePemberian ?route . }}
  OPTIONAL {{ ?obat obat:bentukSediaan ?dosageForm . }}
  OPTIONAL {{ ?obat obat:wajibResep ?requiresPrescription . }}
  OPTIONAL {{ ?obat obat:kodeATC ?atcCode . }}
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
  OPTIONAL {{
    ?obat obat:berinteraksiDengan ?interactionDrug .
    OPTIONAL {{ ?interactionDrug rdfs:label ?interactionLabel . }}
  }}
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
