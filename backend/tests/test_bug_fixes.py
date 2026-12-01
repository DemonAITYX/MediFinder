from __future__ import annotations

from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.main import app
from app.services.graphrag_service import GraphRAGService, detect_query_signals
from app.services.nl2sparql_guard import strip_sparql_fences, validate_sparql_guard

client = TestClient(app)


def test_therapeutic_group_blocks_sparql_iriref_injection() -> None:
    resp = client.get(
        "/api/drugs/search",
        params={"therapeutic_group": "x> . ?a ?b ?c . <http://evil"},
    )
    assert resp.status_code == 400
    assert "therapeutic_group" in resp.json()["detail"]


def test_nl2sparql_guard_rejects_subquery_only_limit() -> None:
    query = """
    PREFIX schema: <https://schema.org/>
    SELECT ?o ?x WHERE {
      { SELECT ?o WHERE { ?o a schema:Drug } LIMIT 5 }
      ?x a schema:Drug .
    }
    """
    ok, reason = validate_sparql_guard(query)
    assert not ok
    assert "LIMIT" in reason


def test_nl2sparql_guard_rejects_federated_service_ssrf() -> None:
    query = """
    PREFIX schema: <https://schema.org/>
    SELECT ?s WHERE {
      BIND(IRI("http://169.254.169.254/latest/meta-data/") AS ?ep)
      SERVICE ?ep { ?s a schema:Drug }
    } LIMIT 5
    """
    ok, reason = validate_sparql_guard(query)
    assert not ok
    assert "ServiceGraphPattern" in reason or "terlarang" in reason.lower()


def test_strip_sparql_fences_handles_prose_and_trailing_fence() -> None:
    raw = (
        "<think>cek skema dulu</think>\n"
        "Berikut query SPARQL untuk permintaan Anda:\n"
        "```sparql\n"
        "PREFIX schema: <https://schema.org/>\n"
        "SELECT ?o WHERE { ?o a schema:Drug } LIMIT 5\n"
        "```\n"
        "Semoga membantu."
    )
    cleaned = strip_sparql_fences(raw)
    assert "```" not in cleaned
    ok, reason = validate_sparql_guard(cleaned)
    assert ok, reason


def test_interactions_check_rejects_duplicate_single_drug() -> None:
    resp = client.post(
        "/api/interactions/check",
        json={"drug_ids": ["ibuprofen-400mg", "IBUPROFEN-400MG"]},
    )
    assert resp.status_code == 400


def test_chat_rejects_whitespace_only_message() -> None:
    resp = client.post("/api/chat", json={"message": "    "})
    assert resp.status_code == 422


def test_chat_accepts_long_history_up_to_4000_chars() -> None:
    with patch(
        "app.routers.chat.graphrag_service.answer_question",
        new_callable=AsyncMock,
    ) as mock_ans:
        from app.services.graphrag_service import GraphRAGResult

        mock_ans.return_value = GraphRAGResult(
            answer="Ringkasan aman.",
            referenced_drugs=[],
            sparql_query_used="SELECT ?x WHERE {}",
            model_used="mock",
        )
        long_reply = "A" * 2400
        resp = client.post(
            "/api/chat",
            json={
                "message": "Lanjutkan info dosisnya",
                "history": [{"role": "assistant", "content": long_reply}],
            },
        )
        assert resp.status_code == 200


def test_graphrag_unknown_rx_status_not_mislabeled_as_otc() -> None:
    assert GraphRAGService._format_rx_label(True) == "Wajib Resep"
    assert GraphRAGService._format_rx_label(False) == "Bebas/Bebas Terbatas"
    assert GraphRAGService._format_rx_label(None) == "Status Resep Tidak Diketahui"


def test_graphrag_detects_explicit_interaction_question() -> None:
    sig = detect_query_signals("Bolehkah minum Ibuprofen bersama Captopril?")
    assert sig["intent"] == "interaction_check"


def test_export_drugs_xml_xpath_does_not_mutate_elements_and_rejects_control_chars() -> None:
    mock_rows = [
        {
            "obat": "http://medifinder.org/resource/obat/ibuprofen-400mg",
            "label": "Ibuprofen",
            "description": "OAINS",
            "route": "Oral",
            "adultDose": "200-400 mg",
            "brandNames": "Proris",
            "ingredients": "Ibuprofen",
            "indications": "Demam",
            "sideEffects": "Nyeri ulu hati",
        }
    ]
    with patch("app.routers.drugs.sparql_client.select", new_callable=AsyncMock) as mock_sel:
        mock_sel.return_value = mock_rows
        r_ok = client.get("/api/drugs/export/xml", params={"xpath": "//*"})
        assert r_ok.status_code == 200
        assert "<name>Ibuprofen</name>" in r_ok.text

        r_bad = client.get("/api/drugs/export/xml", params={"xpath": "//drug\x07"})
        assert r_bad.status_code == 400


def test_rdf_content_disposition_handles_unicode_drug_id_without_500() -> None:
    from rdflib import Graph, Literal, Namespace
    from rdflib.namespace import RDF, RDFS

    g = Graph()
    schema = Namespace("https://schema.org/")
    data = Namespace("http://medifinder.org/resource/obat/")
    g.add((data["paracetamol-500mg"], RDF.type, schema.Drug))
    g.add((data["paracetamol-500mg"], RDFS.label, Literal("Paracetamol")))

    with patch("app.routers.drugs.sparql_client.construct", new_callable=AsyncMock) as mock_c:
        mock_c.return_value = g
        resp = client.get("/api/drugs/paracetamol–500mg/rdf")
        assert resp.status_code == 200
        assert "paracetamol_500mg.ttl" in resp.headers.get("content-disposition", "")


def test_reactions_search_supports_combined_age_and_sex_via_union() -> None:
    captured: list[str] = []

    async def fake_select(q: str) -> list[dict[str, str]]:
        captured.append(q)
        return [
            {
                "obat": "http://medifinder.org/resource/obat/ibuprofen-400mg",
                "label": "Ibuprofen",
                "effLabel": "Nausea",
                "reportCount": "10",
                "ageGroup": "lansia",
            },
            {
                "obat": "http://medifinder.org/resource/obat/ibuprofen-400mg",
                "label": "Ibuprofen",
                "effLabel": "Nausea",
                "reportCount": "12",
                "sexVal": "perempuan",
            },
        ]

    with patch("app.routers.drugs.sparql_client.select", side_effect=fake_select):
        resp = client.get(
            "/api/reactions/search",
            params={"q": "Nausea", "age_group": "lansia", "sex": "perempuan"},
        )
        assert resp.status_code == 200
        assert "UNION" in captured[0]
        assert len(resp.json()["data"]) == 2
