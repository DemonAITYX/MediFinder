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
    assert payload["@context"] == "https://schema.org"
    assert payload["@type"] == "Drug"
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
