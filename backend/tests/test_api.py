from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from lxml import etree

from app.main import app

client = TestClient(app)


def test_health_endpoint_when_fuseki_connected() -> None:
    with patch(
        "app.routers.drugs.sparql_client.check_health",
        new=AsyncMock(return_value=(True, "connected")),
    ):
        response = client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "success"
    assert body["data"]["fastapi"] == "ok"
    assert body["data"]["fuseki"] == "connected"
    assert "sparql_query_used" in body


def test_health_endpoint_when_fuseki_disconnected() -> None:
    with patch(
        "app.routers.drugs.sparql_client.check_health",
        new=AsyncMock(
            return_value=(False, "Fuseki server tidak aktif atau tidak dapat dijangkau")
        ),
    ):
        response = client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "error"
    assert body["data"]["fastapi"] == "ok"
    assert body["data"]["fuseki"] == "disconnected"
    assert "sparql_query_used" in body


def test_drug_jsonld_schema_org_structure() -> None:
    mock_rows = [
        {
            "obat": "http://medifinder.org/resource/obat/paracetamol",
            "label": "Paracetamol",
            "brandName": "Panadol",
            "description": "Analgesik dan antipiretik untuk meredakan nyeri dan demam.",
            "ingredientLabel": "Paracetamol 500 mg",
            "route": "Oral",
            "indicationLabel": "Demam",
            "sideEffect": "Gangguan fungsi hati pada dosis berlebih",
            "interactionLabel": "Warfarin",
        },
        {
            "obat": "http://medifinder.org/resource/obat/paracetamol",
            "label": "Paracetamol",
            "brandName": "Sanmol",
            "description": "Analgesik dan antipiretik untuk meredakan nyeri dan demam.",
            "ingredientLabel": "Paracetamol 500 mg",
            "route": "Oral",
            "indicationLabel": "Sakit Kepala",
            "sideEffect": "Gangguan fungsi hati pada dosis berlebih",
            "interactionLabel": "Warfarin",
        },
    ]

    with patch(
        "app.routers.drugs.sparql_client.select",
        new=AsyncMock(return_value=mock_rows),
    ):
        response = client.get("/api/drugs/paracetamol/jsonld")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/ld+json")

    payload = response.json()
    assert isinstance(payload["@context"], list)
    assert payload["@context"][0] == "https://schema.org"
    assert payload["@context"][1]["@language"] in ("id", "en")
    assert "Drug" in payload["@type"]
    assert payload["@id"] == "http://medifinder.org/resource/obat/paracetamol"
    assert payload["name"] == "Paracetamol"
    assert payload["activeIngredient"] == "Paracetamol 500 mg"
    assert payload["administrationRoute"] == "Oral"
    assert "Panadol" in payload["alternateName"]
    assert "Sanmol" in payload["alternateName"]
    assert any(ind["name"] == "Demam" for ind in payload["indication"])
    assert any(drug["name"] == "Warfarin" for drug in payload["interactingDrug"])


def test_export_xml_and_xpath_filtering() -> None:
    mock_rows = [
        {
            "obat": "http://medifinder.org/resource/obat/paracetamol",
            "label": "Paracetamol",
            "brandName": "Panadol",
            "description": "Pereda nyeri dan penurun demam.",
            "ingredientLabel": "Paracetamol",
            "indicationLabel": "Demam",
            "route": "Oral",
            "adultDose": "500 mg setiap 4-6 jam",
            "sideEffect": "Mual ringan",
        },
        {
            "obat": "http://medifinder.org/resource/obat/ibuprofen",
            "label": "Ibuprofen",
            "brandName": "Proris",
            "description": "Obat antiinflamasi nonsteroid (OAINS).",
            "ingredientLabel": "Ibuprofen",
            "indicationLabel": "Nyeri Sendi",
            "route": "Oral",
            "adultDose": "400 mg setiap 6-8 jam",
            "sideEffect": "Iritasi lambung",
        },
    ]

    with patch(
        "app.routers.drugs.sparql_client.select",
        new=AsyncMock(return_value=mock_rows),
    ):
        # 1. Tanpa filter XPath: semua obat terekspor
        full_resp = client.get("/api/drugs/export/xml")
        assert full_resp.status_code == 200
        assert full_resp.headers["content-type"].startswith("application/xml")
        full_tree = etree.fromstring(full_resp.content)
        assert len(full_tree.findall("drug")) == 2

        # 2. Dengan filter XPath: hanya mengembalikan Paracetamol
        filtered_resp = client.get(
            "/api/drugs/export/xml",
            params={"xpath": "//drug[activeIngredients/ingredient='Paracetamol']"},
        )
        assert filtered_resp.status_code == 200
        assert filtered_resp.headers["content-type"].startswith("application/xml")
        filtered_tree = etree.fromstring(filtered_resp.content)
        matched_drugs = filtered_tree.findall("drug")
        assert len(matched_drugs) == 1
        assert matched_drugs[0].findtext("name") == "Paracetamol"

        # 3. Dengan ekspresi XPath tidak valid: mengembalikan HTTP 400
        invalid_resp = client.get(
            "/api/drugs/export/xml",
            params={"xpath": "//drug[invalid("},
        )
        assert invalid_resp.status_code == 400


def test_search_drugs_response_format_and_sparql_standards() -> None:
    mock_rows = [
        {
            "obat": "http://medifinder.org/resource/obat/paracetamol",
            "label": "Paracetamol",
            "brandName": "Panadol",
            "ingredientLabel": "Paracetamol",
            "indicationLabel": "Demam",
            "indicationAltLabel": "Panas Tinggi",
            "therapeuticClass": "Analgesik & Antipiretik",
        }
    ]

    with patch(
        "app.routers.drugs.sparql_client.select",
        new=AsyncMock(return_value=mock_rows),
    ):
        response = client.get(
            "/api/drugs/search",
            params={"q": "para", "indication": "panas"},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "success"
    assert len(body["data"]) == 1
    assert body["data"][0]["name"] == "Paracetamol"
    assert body["pagination"]["total"] == 1
    assert body["pagination"]["page"] == 1
    assert body["pagination"]["total_pages"] == 1
    assert "PREFIX obat:" in body["sparql_query_used"]
    assert "OPTIONAL" in body["sparql_query_used"]
    assert "FILTER(CONTAINS(LCASE(STR(?label))" in body["sparql_query_used"]
    assert "skos:altLabel" in body["sparql_query_used"]


def test_get_drug_detail_endpoint() -> None:
    mock_rows = [
        {
            "obat": "http://medifinder.org/resource/obat/paracetamol-500mg",
            "label": "Paracetamol",
            "brandName": "Panadol",
            "description": "Analgesik dan antipiretik.",
            "ingredientLabel": "Paracetamol",
            "therapeuticClass": "Analgesik dan Antipiretik",
            "adultDose": "500-1000 mg setiap 4-6 jam",
            "childDose": "10-15 mg/kgBB setiap 4-6 jam",
            "maxDailyDose": "4000 mg per hari",
            "route": "Oral",
            "indicationLabel": "Demam",
            "sideEffect": "Mual ringan",
            "secondarySideEffect": "Ruam kulit alergi",
            "dcTitle": "Monograf Obat Paracetamol 500 mg",
            "dcPublisher": "MediFinder Semantic Health Data",
            "dcSource": "IONI BPOM",
            "dcDate": "2026-11-25",
            "dcLanguage": "id",
            "sameIngDrug": "http://medifinder.org/resource/obat/paracetamol-caffeine-500mg",
            "sameIngLabel": "Paracetamol + Kafein",
        }
    ]

    with patch(
        "app.routers.drugs.sparql_client.select",
        new=AsyncMock(return_value=mock_rows),
    ):
        response = client.get("/api/drugs/paracetamol-500mg")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "success"
    data = body["data"]
    assert data["name"] == "Paracetamol"
    assert data["dosage"]["route"] == "Oral"
    assert data["dublin_core"]["publisher"] == "MediFinder Semantic Health Data"
    assert data["dublin_core"]["language"] == "id"
    assert len(data["related_drugs"]["same_active_ingredient"]) == 1


def test_reactions_reverse_search_endpoint() -> None:
    mock_rows = [
        {
            "obat": "http://medifinder.org/resource/obat/paracetamol-500mg",
            "label": "Paracetamol",
            "catalogSource": "IONI-ID",
            "safetyScore": "82.5",
            "effLabel": "Insomnia",
            "effAltLabel": "Susah Tidur (Insomnia)",
            "meddraCode": "10022437",
            "meddraUri": "http://purl.bioontology.org/ontology/MEDDRA/10022437",
            "wikidataUri": "http://www.wikidata.org/entity/Q176741",
            "reportCount": "14",
            "seriousCount": "10",
            "deathCount": "0",
            "hospCount": "3",
        }
    ]
    with patch(
        "app.routers.drugs.sparql_client.select",
        new=AsyncMock(return_value=mock_rows),
    ):
        response = client.get("/api/reactions/search", params={"q": "insomnia"})

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "success"
    assert len(body["data"]) == 1
    assert body["data"][0]["meddra_code"] == "10022437"
    assert body["data"][0]["wikidata_uri"].endswith("Q176741")
    assert body["data"][0]["report_count"] == 14


def test_multi_drug_interaction_and_polypharmacy_checker() -> None:
    mock_rows = [
        {
            "obatA": "http://medifinder.org/resource/obat/ibuprofen-400mg",
            "labelA": "Ibuprofen",
            "obatB": "http://medifinder.org/resource/obat/captopril-25mg",
            "labelB": "Captopril",
            "kind": "clinical_interaction",
            "severity": "Sedang",
            "desc": "OAINS menurunkan efek antihipertensi ACE inhibitor.",
            "source": "IONI BPOM",
        },
        {
            "obatA": "http://medifinder.org/resource/obat/ibuprofen-400mg",
            "labelA": "Ibuprofen",
            "obatB": "http://medifinder.org/resource/obat/captopril-25mg",
            "kind": "faers_polypharmacy",
            "severity": "Berat",
            "rolePattern": "Suspect+Concomitant",
            "desc": "Pola polifarmasi FAERS (Suspect+Concomitant): 5 laporan serius.",
            "source": "OpenFDA FAERS Polypharmacy",
            "coCount": "5",
            "deathCount": "1",
            "hospCount": "4",
            "topReactions": "Acute kidney injury, Hypotension",
        },
    ]
    with patch(
        "app.routers.drugs.sparql_client.select",
        new=AsyncMock(return_value=mock_rows),
    ):
        response = client.post(
            "/api/interactions/check",
            json={"drug_ids": ["ibuprofen-400mg", "captopril-25mg"]},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "success"
    assert body["data"]["total_findings"] == 2
    kinds = {f["kind"] for f in body["data"]["findings"]}
    assert kinds == {"clinical_interaction", "faers_polypharmacy"}


def test_drug_safety_demographics_endpoint() -> None:
    mock_rows = [
        {
            "obat": "http://medifinder.org/resource/obat/ibuprofen-400mg",
            "label": "Ibuprofen",
            "ageGroup": "lansia",
            "strataTotal": "32",
            "effLabel": "Acute kidney injury",
            "effAltLabel": "Gangguan Ginjal Akut",
            "reportCount": "6",
            "seriousCount": "6",
        }
    ]
    with patch(
        "app.routers.drugs.sparql_client.select",
        new=AsyncMock(return_value=mock_rows),
    ):
        response = client.get(
            "/api/drugs/ibuprofen-400mg/safety-demographics",
            params={"age_group": "lansia"},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "success"
    assert body["data"][0]["stratum_value"] == "lansia"
    assert body["data"][0]["effect"] == "Acute kidney injury"


def test_taxonomy_groups_property_path_endpoint() -> None:
    mock_rows = [
        {
            "group": "http://medifinder.org/resource/obat/kelas_top_antibiotik",
            "groupLabel": "Antibiotik & Antiinfeksi Bakteri",
            "drugCount": "12",
        }
    ]
    with patch(
        "app.routers.drugs.sparql_client.select",
        new=AsyncMock(return_value=mock_rows),
    ):
        response = client.get("/api/taxonomy/groups", params={"source": "IONI-ID"})

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "success"
    assert body["data"][0]["id"] == "kelas_top_antibiotik"
    assert body["data"][0]["drug_count"] == 12
    assert "skos:broader*" in body["sparql_query_used"]


def test_search_with_therapeutic_group_uses_skos_property_path() -> None:
    mock_rows = [
        {
            "obat": "http://medifinder.org/resource/obat/amoxicillin-500mg",
            "label": "Amoxicillin",
            "catalogSource": "IONI-ID",
        }
    ]
    with patch(
        "app.routers.drugs.sparql_client.select",
        new=AsyncMock(return_value=mock_rows),
    ):
        response = client.get(
            "/api/drugs/search",
            params={"therapeutic_group": "kelas_top_antibiotik", "source": "IONI-ID"},
        )

    assert response.status_code == 200
    body = response.json()
    assert "obat:termasukKelasTerapi/skos:broader*" in body["sparql_query_used"]
    assert body["data"][0]["name"] == "Amoxicillin"


def test_interactions_ask_open_world_assumption() -> None:
    with patch(
        "app.routers.drugs.sparql_client.ask",
        new=AsyncMock(return_value=False),
    ):
        response = client.get(
            "/api/interactions/ask",
            params={"drug_a": "paracetamol-500mg", "drug_b": "cetirizine-10mg"},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["data"]["has_recorded_interaction"] is False
    assert "Open World Assumption" in body["data"]["open_world_note"]
    assert "ASK" in body["sparql_query_used"]


def test_drug_rdf_construct_multi_format() -> None:
    from rdflib import Graph, Literal, Namespace
    from rdflib.namespace import RDF, RDFS

    g = Graph()
    data_ns = Namespace("http://medifinder.org/resource/obat/")
    schema_ns = Namespace("https://schema.org/")
    g.add((data_ns["paracetamol-500mg"], RDF.type, schema_ns.Drug))
    g.add((data_ns["paracetamol-500mg"], RDFS.label, Literal("Paracetamol", lang="id")))

    with patch(
        "app.routers.drugs.sparql_client.construct",
        new=AsyncMock(return_value=g),
    ):
        for fmt, expected_ct in [
            ("turtle", "text/turtle"),
            ("jsonld", "application/ld+json"),
            ("xml", "application/rdf+xml"),
            ("nt", "application/n-triples"),
        ]:
            resp = client.get(f"/api/drugs/paracetamol-500mg/rdf?format={fmt}")
            assert resp.status_code == 200
            assert resp.headers["content-type"].startswith(expected_ct)
            assert "Paracetamol" in resp.text

        bad = client.get("/api/drugs/paracetamol-500mg/rdf?format=yaml")
        assert bad.status_code == 400


def test_single_drug_drugbank_xml_endpoint() -> None:
    # Pastikan berhasil murni via XPath pada drugs.xml + drugs_drugbank.xml tanpa memerlukan Fuseki (aman di CI)
    with patch(
        "app.routers.drugs.sparql_client.select",
        new=AsyncMock(side_effect=AssertionError("Fuseki tidak boleh dipanggil untuk obat yang ada di drugs_drugbank.xml")),
    ):
        resp = client.get("/api/drugs/paracetamol-500mg/xml")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/xml")
    tree = etree.fromstring(resp.content)
    assert tree.tag.endswith("drug")
    assert tree.findtext("{http://www.drugbank.ca}drugbank-id") == "DB00316"


def test_quality_analytics_filter_not_exists_endpoint() -> None:
    sum_rows = [
        {
            "totalDrugs": "1443",
            "ioniCount": "100",
            "openfdaCount": "1343",
            "missingAtc": "12",
            "missingDosage": "20",
            "missingMoaIdIoni": "0",
            "missingInter": "15",
        }
    ]
    grp_rows = [
        {
            "group": "http://medifinder.org/resource/obat/kelas_top_kardiovaskular",
            "groupLabel": "Kardiovaskular",
            "drugCount": "15",
        }
    ]
    with patch(
        "app.routers.drugs.sparql_client.select",
        new=AsyncMock(side_effect=[sum_rows, grp_rows]),
    ):
        resp = client.get("/api/analytics/quality")

    assert resp.status_code == 200
    body = resp.json()
    assert body["data"]["ioni_curated_count"] == 100
    assert body["data"]["missing_moa_id_ioni_count"] == 0
    assert "FILTER NOT EXISTS" in body["sparql_query_used"]


def test_drug_reasoning_trace_endpoint() -> None:
    mock_rows = [
        {
            "obat": "http://medifinder.org/resource/obat/amoxicillin-500mg",
            "label": "Amoxicillin",
            "tclassLabel": "Antibiotik Penisilin",
            "topGroupLabel": "Antibiotik & Antiinfeksi Bakteri",
            "indLabel": "Infeksi Saluran Pernapasan Atas",
            "symTargetLabel": "Warfarin",
            "equivDrugLabel": "Ampicillin",
            "atcCode": "J01CA04",
            "atcLabel": "Amoxicillin",
        }
    ]
    with patch(
        "app.routers.drugs.sparql_client.select",
        new=AsyncMock(return_value=mock_rows),
    ):
        resp = client.get("/api/drugs/amoxicillin-500mg/reasoning")

    assert resp.status_code == 200
    body = resp.json()
    assert body["data"]["drug_name"] == "Amoxicillin"
    assert "Antibiotik & Antiinfeksi Bakteri" in body["data"]["inferred_relations"]["skos_top_groups_property_path"]
    assert "Warfarin" in body["data"]["inferred_relations"]["symmetric_berinteraksiDengan_targets"]
