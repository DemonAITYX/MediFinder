from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient
from openai import APITimeoutError, RateLimitError

from app.core.config import Settings
from app.main import app
from app.services.graphrag_service import (
    FALLBACK_MODEL,
    MEDICAL_DISCLAIMER,
    PRIMARY_MODEL,
    GraphRAGService,
    format_plain_text,
)

client = TestClient(app)


def _make_completion(text: str) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=text))]
    )


@pytest.mark.anyio
async def test_graphrag_uses_primary_model_and_returns_references() -> None:
    mock_rows = [
        {
            "obat": "http://medifinder.org/resource/obat/paracetamol-500mg",
            "label": "Paracetamol",
            "brandName": "Panadol",
            "description": "Pereda nyeri dan penurun demam.",
            "ingredientLabel": "Paracetamol",
            "adultDose": "500-1000 mg setiap 4-6 jam",
            "childDose": "10-15 mg/kgBB",
            "maxDailyDose": "4000 mg per hari",
            "route": "Oral",
            "indicationLabel": "Demam",
            "sideEffect": "Mual ringan",
            "interactionNote": "Warfarin (Sedang): Meningkatkan efek antikoagulan.",
            "similarDrugLabel": "Paracetamol + Kafein",
        }
    ]

    mock_sparql = MagicMock()
    mock_sparql.select = AsyncMock(return_value=mock_rows)

    mock_create = AsyncMock(
        return_value=_make_completion(
            "Paracetamol digunakan untuk meredakan demam dengan dosis dewasa 500-1000 mg."
        )
    )
    mock_llm = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=mock_create))
    )

    service = GraphRAGService(
        settings=Settings(_env_file=None, gemini_api_key="test-key"),
        client_sparql=mock_sparql,
    )
    with patch.object(service, "_create_llm_client", return_value=mock_llm):
        result = await service.answer_question("Apa dosis paracetamol untuk demam?")

    assert result.model_used == PRIMARY_MODEL
    assert MEDICAL_DISCLAIMER in result.answer
    assert len(result.referenced_drugs) == 1
    assert result.referenced_drugs[0].id == "paracetamol-500mg"
    assert "PREFIX obat:" in result.sparql_query_used


@pytest.mark.anyio
async def test_graphrag_fallback_to_lite_on_rate_limit() -> None:
    mock_rows = [
        {
            "obat": "http://medifinder.org/resource/obat/ibuprofen-400mg",
            "label": "Ibuprofen",
            "indicationLabel": "Nyeri Sendi",
        }
    ]

    mock_sparql = MagicMock()
    mock_sparql.select = AsyncMock(return_value=mock_rows)

    dummy_request = httpx.Request("POST", "https://example.com")
    dummy_response = httpx.Response(429, request=dummy_request)
    rate_limit_err = RateLimitError(
        message="Rate limit exceeded",
        response=dummy_response,
        body=None,
    )

    mock_create = AsyncMock(
        side_effect=[
            rate_limit_err,
            _make_completion("Ibuprofen meredakan nyeri sendi."),
        ]
    )
    mock_llm = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=mock_create))
    )

    service = GraphRAGService(
        settings=Settings(_env_file=None, gemini_api_key="test-key"),
        client_sparql=mock_sparql,
    )
    with patch.object(service, "_create_llm_client", return_value=mock_llm):
        result = await service.answer_question("Ibuprofen untuk nyeri sendi?")

    assert result.model_used == FALLBACK_MODEL
    assert mock_create.await_count == 2
    assert result.referenced_drugs[0].name == "Ibuprofen"


def test_post_chat_endpoint_returns_expected_schema() -> None:
    mock_result = SimpleNamespace(
        answer=f"Amoxicillin adalah antibiotik penisilin.\n\n{MEDICAL_DISCLAIMER}",
        referenced_drugs=[
            SimpleNamespace(id="amoxicillin-500mg", name="Amoxicillin")
        ],
        sparql_query_used="PREFIX obat: <http://medifinder.org/ontology/obat#> SELECT ...",
        model_used=PRIMARY_MODEL,
    )

    with patch(
        "app.routers.chat.graphrag_service.answer_question",
        new=AsyncMock(return_value=mock_result),
    ):
        response = client.post(
            "/api/chat",
            json={"message": "Jelaskan kegunaan amoxicillin"},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "success"
    assert body["data"]["model_used"] == PRIMARY_MODEL
    assert body["data"]["referenced_drugs"][0]["id"] == "amoxicillin-500mg"
    assert "PREFIX obat:" in body["sparql_query_used"]


@pytest.mark.anyio
async def test_graphrag_recommender_flags_interacting_drug_as_avoided() -> None:
    cand_rows = [
        {
            "obat": "http://medifinder.org/resource/obat/paracetamol-500mg",
            "label": "Paracetamol",
            "requiresPrescription": "false",
            "safetyScore": "86.0",
            "indications": "Demam||Sakit Kepala",
        },
        {
            "obat": "http://medifinder.org/resource/obat/ibuprofen-400mg",
            "label": "Ibuprofen",
            "requiresPrescription": "false",
            "safetyScore": "78.0",
            "indications": "Demam||Nyeri Sendi",
        },
    ]
    warn_rows = [
        {
            "candObat": "http://medifinder.org/resource/obat/ibuprofen-400mg",
            "candLabel": "Ibuprofen",
            "curZatLabel": "Captopril",
            "kind": "clinical_interaction",
            "severity": "Sedang",
            "desc": "OAINS menurunkan efek antihipertensi ACE inhibitor.",
            "source": "IONI BPOM",
        }
    ]
    mock_sparql = MagicMock()
    mock_sparql.select = AsyncMock(side_effect=[cand_rows, warn_rows])
    mock_create = AsyncMock(
        return_value=_make_completion(
            "Untuk demam saat rutin mengonsumsi Captopril, Paracetamol lebih disarankan dan hindari Ibuprofen."
        )
    )
    mock_llm = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=mock_create))
    )

    service = GraphRAGService(
        settings=Settings(_env_file=None, gemini_api_key="test-key"),
        client_sparql=mock_sparql,
    )
    with patch.object(service, "_create_llm_client", return_value=mock_llm):
        result = await service.answer_question(
            "Saya demam tapi sedang rutin minum Captopril, obat apa yang disarankan?"
        )

    assert result.intent_detected == "recommend_drug"
    assert any(d.id == "paracetamol-500mg" for d in result.recommended_drugs)
    assert any(d.id == "ibuprofen-400mg" for d in result.avoided_drugs)


@pytest.mark.anyio
async def test_graphrag_demographic_safety_query() -> None:
    demo_rows = [
        {
            "obat": "http://medifinder.org/resource/obat/paracetamol-500mg",
            "label": "Paracetamol",
            "ageGroup": "lansia",
            "strataTotal": "45",
            "effLabel": "Acute kidney injury",
            "effAltLabel": "Gangguan Ginjal Akut",
            "reportCount": "5",
            "seriousCount": "5",
        }
    ]
    mock_sparql = MagicMock()
    mock_sparql.select = AsyncMock(return_value=demo_rows)
    mock_create = AsyncMock(
        return_value=_make_completion("Pada pasien lansia, efek samping yang tercatat antara lain Acute kidney injury.")
    )
    mock_llm = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=mock_create))
    )

    service = GraphRAGService(
        settings=Settings(_env_file=None, gemini_api_key="test-key"),
        client_sparql=mock_sparql,
    )
    with patch.object(service, "_create_llm_client", return_value=mock_llm):
        result = await service.answer_question(
            "Apa efek samping paracetamol yang paling sering terjadi pada lansia di atas 60 tahun?"
        )

    assert result.intent_detected == "demographic_safety"
    assert "obat:ProfilEfekSampingDemografis" in result.sparql_query_used
    assert result.referenced_drugs[0].id == "paracetamol-500mg"
    assert "http://medifinder.org/resource/obat/paracetamol-500mg" in result.source_iris


def test_nl2sparql_guard_enforces_p13_security_rules() -> None:
    from app.services.nl2sparql_guard import build_nl2sparql_prompt, load_semantic_layer, validate_sparql_guard

    layer = load_semantic_layer()
    assert len(layer.kosakata) > 30

    # 1. Valid SELECT dengan LIMIT & predikat valid -> DITERIMA
    valid_q = """
    PREFIX schema: <https://schema.org/>
    PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
    PREFIX obat: <http://medifinder.org/ontology/obat#>
    SELECT ?obat ?label ?het WHERE {
      ?obat a schema:Drug ; rdfs:label ?label ; obat:hargaHET ?het .
      FILTER(?het < 10000)
    } LIMIT 10
    """
    ok, msg = validate_sparql_guard(valid_q, kosakata=layer.kosakata)
    assert ok is True, msg

    # 2. Query mutasi DELETE -> DITOLAK
    delete_q = "DELETE WHERE { ?s ?p ?o }"
    ok_del, _ = validate_sparql_guard(delete_q, kosakata=layer.kosakata)
    assert ok_del is False

    # 3. Query ASK (bukan SELECT) -> DITOLAK
    ask_q = "PREFIX schema: <https://schema.org/> ASK { ?s a schema:Drug }"
    ok_ask, _ = validate_sparql_guard(ask_q, kosakata=layer.kosakata)
    assert ok_ask is False

    # 4. Query tanpa LIMIT -> DITOLAK
    no_limit_q = """
    PREFIX schema: <https://schema.org/>
    SELECT ?obat WHERE { ?obat a schema:Drug . }
    """
    ok_nolim, _ = validate_sparql_guard(no_limit_q, kosakata=layer.kosakata)
    assert ok_nolim is False

    # 5. Query LIMIT > 50 -> DITOLAK
    over_limit_q = """
    PREFIX schema: <https://schema.org/>
    SELECT ?obat WHERE { ?obat a schema:Drug . } LIMIT 100
    """
    ok_over, _ = validate_sparql_guard(over_limit_q, kosakata=layer.kosakata)
    assert ok_over is False

    # 6. Query dengan predikat halusinasi -> DITOLAK
    hallucinated_q = """
    PREFIX schema: <https://schema.org/>
    PREFIX obat: <http://medifinder.org/ontology/obat#>
    SELECT ?obat ?x WHERE { ?obat a schema:Drug ; obat:propertiHalusinasi ?x . } LIMIT 5
    """
    ok_hal, reason_hal = validate_sparql_guard(hallucinated_q, kosakata=layer.kosakata)
    assert ok_hal is False
    assert "kosakata" in reason_hal.lower()

    # 7. Prompt builder pakai .replace() (aman terhadap karakter '{' dan '}')
    prompt = build_nl2sparql_prompt("Obat {demam} < Rp 10.000?", layer.summary_text)
    assert "Obat {demam} < Rp 10.000?" in prompt


@pytest.mark.anyio
async def test_nl2sparql_empty_result_never_calls_llm_synthesis() -> None:
    valid_generated_sparql = """
    PREFIX schema: <https://schema.org/>
    PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
    PREFIX obat: <http://medifinder.org/ontology/obat#>
    SELECT ?obat ?label ?het WHERE {
      ?obat a schema:Drug ; rdfs:label ?label ; obat:hargaHET ?het .
      FILTER(?het < 100)
    } LIMIT 10
    """
    mock_sparql = MagicMock()
    mock_sparql.select = AsyncMock(return_value=[])

    # LLM hanya dipanggil 1 kali untuk menghasilkan SPARQL, TIDAK dipanggil lagi saat hasil kosong
    mock_create = AsyncMock(return_value=_make_completion(valid_generated_sparql))
    mock_llm = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=mock_create))
    )

    service = GraphRAGService(
        settings=Settings(_env_file=None, gemini_api_key="test-key"),
        client_sparql=mock_sparql,
    )
    with patch.object(service, "_create_llm_client", return_value=mock_llm):
        result = await service.answer_question("Obat apa yang harga HET di bawah Rp 100?")

    assert result.intent_detected == "analytical_nl2sparql"
    assert result.retrieval_mode == "nl2sparql_guarded"
    assert result.guard_status == "passed_empty_result"
    assert result.model_used == "none"
    assert result.source_iris == []
    assert mock_create.await_count == 1
    assert MEDICAL_DISCLAIMER in result.answer


@pytest.mark.anyio
async def test_nl2sparql_guard_reject_falls_back_safely_and_attaches_source_iris() -> None:
    bad_sparql = "DELETE WHERE { ?s ?p ?o }"
    fallback_rows = [
        {
            "obat": "http://medifinder.org/resource/obat/amlodipine-5mg",
            "label": "Amlodipine",
            "hetPrice": "5500",
            "requiresPrescription": "true",
            "indications": "Hipertensi",
        }
    ]
    mock_sparql = MagicMock()
    mock_sparql.select = AsyncMock(return_value=fallback_rows)
    mock_create = AsyncMock(
        side_effect=[
            _make_completion(bad_sparql),
            _make_completion("Amlodipine memiliki estimasi HET Rp 5.500 untuk hipertensi."),
        ]
    )
    mock_llm = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=mock_create))
    )

    service = GraphRAGService(
        settings=Settings(_env_file=None, gemini_api_key="test-key"),
        client_sparql=mock_sparql,
    )
    with patch.object(service, "_create_llm_client", return_value=mock_llm):
        result = await service.answer_question("Obat hipertensi termurah di bawah Rp 10000?")

    assert result.retrieval_mode == "hybrid_graphrag_fallback"
    assert result.guard_status.startswith("rejected_fallback:")
    assert "http://medifinder.org/resource/obat/amlodipine-5mg" in result.source_iris
    assert MEDICAL_DISCLAIMER in result.answer


@pytest.mark.anyio
async def test_graphrag_supports_local_router_deepseek_and_strips_think_tags() -> None:
    mock_rows = [
        {
            "obat": "http://medifinder.org/resource/obat/paracetamol-500mg",
            "label": "Paracetamol",
            "indications": "Demam",
            "requiresPrescription": "false",
        }
    ]
    mock_sparql = MagicMock()
    mock_sparql.select = AsyncMock(return_value=mock_rows)
    mock_create = AsyncMock(
        return_value=_make_completion(
            "<think>Analisis internal model deepseek...</think>\nParacetamol merupakan obat bebas untuk meredakan demam."
        )
    )
    mock_llm = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=mock_create))
    )

    service = GraphRAGService(
        settings=Settings(
            _env_file=None,
            llm_base_url="http://host.docker.internal:4000/v1",
            llm_api_key="router-key",
            llm_model="deepseek-r1",
        ),
        client_sparql=mock_sparql,
    )
    with patch.object(service, "_create_llm_client", return_value=mock_llm):
        result = await service.answer_question("Obat bebas untuk demam?")

    assert result.model_used == "deepseek-r1"
    assert "<think>" not in result.answer
    assert "Paracetamol merupakan obat bebas" in result.answer
    assert MEDICAL_DISCLAIMER in result.answer


def test_detect_signals_does_not_misclassify_ibuprofen_as_female_or_tapi_as_entity() -> None:
    from app.services.graphrag_service import detect_query_signals

    sig_demo = detect_query_signals("Apa efek samping ibuprofen yang sering terjadi pada lansia?")
    assert sig_demo["intent"] == "demographic_safety"
    assert sig_demo["age_group"] == "lansia"
    assert sig_demo["sex"] is None
    assert "ibuprofen" in sig_demo["entities"]

    sig_rec = detect_query_signals("Saya demam tapi sedang rutin minum Captopril, obat apa yang aman?")
    assert "tapi" not in sig_rec["entities"]
    assert "demam" in sig_rec["entities"]
    assert "captopril" in sig_rec["entities"]

    sig_ht = detect_query_signals("AKU DARAH TINGGI")
    assert sig_ht["entities"] == ["hipertensi"]

    from app.services.nl2sparql_guard import strip_sparql_fences

    raw_with_prose = "<think>ok</think>\nBerikut query-nya:\n```sparql\nPREFIX schema: <https://schema.org/>\nSELECT ?o WHERE { ?o a schema:Drug } LIMIT 5\n```"
    stripped = strip_sparql_fences(raw_with_prose)
    assert stripped.startswith("PREFIX schema:")


@pytest.mark.anyio
async def test_graphrag_falls_back_gracefully_when_router_quota_exhausted() -> None:
    mock_rows = [
        {
            "obat": "http://medifinder.org/resource/obat/semaglutide",
            "label": "Semaglutide",
            "indications": "Diabetes Melitus Tipe 2",
            "requiresPrescription": "true",
        }
    ]
    mock_sparql = MagicMock()
    mock_sparql.select = AsyncMock(return_value=mock_rows)

    dummy_request = httpx.Request("POST", "https://example.com")
    dummy_response = httpx.Response(429, request=dummy_request)
    quota_err = RateLimitError(
        message="Kuota API key sudah habis.",
        response=dummy_response,
        body=None,
    )
    mock_create = AsyncMock(side_effect=quota_err)
    mock_llm = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=mock_create))
    )

    service = GraphRAGService(
        settings=Settings(
            _env_file=None,
            llm_base_url="http://host.docker.internal:4000/v1",
            llm_api_key="exhausted-key",
            llm_model="deepseek-v4.1-flash",
        ),
        client_sparql=mock_sparql,
    )
    with patch.object(service, "_create_llm_client", return_value=mock_llm):
        result = await service.answer_question("Apa kegunaan Semaglutide?")

    assert result.retrieval_mode == "hybrid_graphrag_quota_fallback"
    assert result.referenced_drugs[0].id == "semaglutide"
    assert MEDICAL_DISCLAIMER in result.answer


def test_format_plain_text_strips_markdown_tables_headings_bold_and_emoji() -> None:
    md_text = (
        "MediFinder: ### **Rekomendasi Obat Batuk** 💊\n\n"
        "> Prioritaskan *Obat Bebas* berikut (`guaifenesin_100mg`):\n\n"
        "| Obat | Status | Dosis Dewasa | Estimasi HET |\n"
        "|---|---|---|---|\n"
        "| **Guaifenesin** | Obat Bebas | 200-400 mg tiap 4 jam | IDR 2.500 |\n\n"
        "---\n"
        "* Lihat detail pada [IONI BPOM](https://ioni.pom.go.id)\n"
        "- Dosis maksimal: __2400 mg/hari__ untuk _dewasa_.\n"
    )
    plain = format_plain_text(md_text)

    assert "MediFinder:" not in plain
    assert "###" not in plain
    assert "**" not in plain
    assert "__" not in plain
    assert "`" not in plain
    assert "|---|" not in plain
    assert "|" not in plain
    assert "💊" not in plain
    assert "[IONI BPOM]" not in plain
    assert "https://ioni.pom.go.id" not in plain
    assert "Rekomendasi Obat Batuk" in plain
    assert "guaifenesin_100mg" in plain
    assert "Guaifenesin: Status: Obat Bebas; Dosis Dewasa: 200-400 mg tiap 4 jam; Estimasi HET: IDR 2.500" in plain
    assert "- Lihat detail pada IONI BPOM" in plain
    assert "- Dosis maksimal: 2400 mg/hari untuk dewasa." in plain


def test_post_chat_accepts_long_history_without_422() -> None:
    captured_history: list[dict[str, str]] = []

    async def _fake_answer(question: str, history: list[dict[str, str]] | None = None) -> SimpleNamespace:
        captured_history.extend(history or [])
        return SimpleNamespace(
            answer=f"Jawaban teks biasa untuk {question}.\n\n{MEDICAL_DISCLAIMER}",
            referenced_drugs=[],
            sparql_query_used="PREFIX obat: <http://medifinder.org/ontology/obat#> SELECT ...",
            model_used=PRIMARY_MODEL,
        )

    long_assistant_reply = "Paracetamol untuk demam. " * 150  # > 3500 karakter (sebelumnya 422)
    with patch("app.routers.chat.graphrag_service.answer_question", side_effect=_fake_answer):
        response = client.post(
            "/api/chat",
            json={
                "message": "  Obat batuk berdahak tanpa resep?  ",
                "history": [
                    {"role": "user", "content": "Saya demam tapi rutin minum Captopril"},
                    {"role": "assistant", "content": long_assistant_reply},
                    {"role": "assistant", "content": "   "},
                ],
            },
        )

    assert response.status_code == 200
    assert response.json()["status"] == "success"
    assert len(captured_history) == 2
    assert len(captured_history[1]["content"]) <= 2000


@pytest.mark.anyio
async def test_graphrag_converts_markdown_llm_output_to_plain_text() -> None:
    mock_rows = [
        {
            "obat": "http://medifinder.org/resource/obat/paracetamol-500mg",
            "label": "Paracetamol",
            "indications": "Demam",
            "adultDose": "500-1000 mg setiap 4-6 jam",
            "requiresPrescription": "false",
        }
    ]
    mock_sparql = MagicMock()
    mock_sparql.select = AsyncMock(return_value=mock_rows)
    mock_create = AsyncMock(
        return_value=_make_completion(
            "### **Paracetamol (Obat Bebas)**\n\n"
            "| Parameter | Nilai |\n"
            "|---|---|\n"
            "| Dosis | **500-1000 mg** tiap 4-6 jam |\n"
        )
    )
    mock_llm = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=mock_create))
    )

    service = GraphRAGService(
        settings=Settings(_env_file=None, gemini_api_key="test-key"),
        client_sparql=mock_sparql,
    )
    with patch.object(service, "_create_llm_client", return_value=mock_llm):
        result = await service.answer_question("Apa dosis paracetamol?")

    assert "**" not in result.answer
    assert "###" not in result.answer
    assert "|" not in result.answer
    assert "Paracetamol (Obat Bebas)" in result.answer
    assert "500-1000 mg" in result.answer
    assert MEDICAL_DISCLAIMER in result.answer


@pytest.mark.anyio
async def test_graphrag_falls_back_gracefully_on_non_quota_llm_error() -> None:
    mock_rows = [
        {
            "obat": "http://medifinder.org/resource/obat/guaifenesin-100mg",
            "label": "Guaifenesin",
            "indications": "Batuk Berdahak",
            "adultDose": "200-400 mg setiap 4 jam",
            "hetPrice": "2500",
            "requiresPrescription": "false",
        }
    ]
    mock_sparql = MagicMock()
    mock_sparql.select = AsyncMock(return_value=mock_rows)

    timeout_err = APITimeoutError(request=httpx.Request("POST", "https://example.com"))
    mock_create = AsyncMock(side_effect=timeout_err)
    mock_llm = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=mock_create))
    )

    service = GraphRAGService(
        settings=Settings(
            _env_file=None,
            llm_base_url="http://host.docker.internal:4000/v1",
            llm_api_key="router-key",
            llm_model="deepseek-chat",
        ),
        client_sparql=mock_sparql,
    )
    with patch.object(service, "_create_llm_client", return_value=mock_llm):
        result = await service.answer_question("Obat batuk berdahak tanpa resep?")

    assert result.retrieval_mode == "hybrid_graphrag_llm_fallback"
    assert result.model_used == "none (llm_fallback)"
    assert result.referenced_drugs[0].id == "guaifenesin-100mg"
    assert "Guaifenesin" in result.answer
    assert "**" not in result.answer
    assert MEDICAL_DISCLAIMER in result.answer


@pytest.mark.anyio
async def test_nl2sparql_synthesis_failure_returns_deterministic_plain_text() -> None:
    valid_sparql = """
    PREFIX schema: <https://schema.org/>
    PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
    PREFIX obat: <http://medifinder.org/ontology/obat#>
    SELECT ?obat ?label ?het WHERE {
      ?obat a schema:Drug ; rdfs:label ?label ; obat:hargaHET ?het .
      FILTER(?het < 10000)
    } LIMIT 10
    """
    sparql_rows = [
        {
            "obat": "http://medifinder.org/resource/obat/captopril-25mg",
            "label": "Captopril",
            "het": "4000",
        }
    ]
    mock_sparql = MagicMock()
    mock_sparql.select = AsyncMock(return_value=sparql_rows)

    timeout_err = APITimeoutError(request=httpx.Request("POST", "https://example.com"))
    mock_create = AsyncMock(
        side_effect=[
            _make_completion(valid_sparql),
            timeout_err,
            timeout_err,
        ]
    )
    mock_llm = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=mock_create))
    )

    service = GraphRAGService(
        settings=Settings(_env_file=None, gemini_api_key="test-key"),
        client_sparql=mock_sparql,
    )
    with patch.object(service, "_create_llm_client", return_value=mock_llm):
        result = await service.answer_question("Daftar obat hipertensi dengan harga HET di bawah Rp 10.000")

    assert result.retrieval_mode == "nl2sparql_guarded_fallback"
    assert "Captopril" in result.answer
    assert "Rp 4.000" in result.answer
    assert "**" not in result.answer
    assert "http://medifinder.org/resource/obat/captopril-25mg" in result.source_iris
    assert MEDICAL_DISCLAIMER in result.answer


@pytest.mark.anyio
async def test_combo_model_retries_non_streaming_when_stream_truncates() -> None:
    mock_rows = [
        {
            "obat": "http://medifinder.org/resource/obat/guaifenesin-100mg",
            "label": "Guaifenesin",
            "indications": "Batuk Berdahak",
            "requiresPrescription": "false",
        }
    ]
    mock_sparql = MagicMock()
    mock_sparql.select = AsyncMock(return_value=mock_rows)

    async def _truncated_stream():
        yield SimpleNamespace(
            choices=[
                SimpleNamespace(
                    delta=SimpleNamespace(content="Guaifenesin diminum dengan segelas"),
                    finish_reason="length",
                )
            ]
        )

    mock_create = AsyncMock(
        side_effect=[
            _truncated_stream(),
            _make_completion("Guaifenesin adalah obat bebas untuk batuk berdahak. Minum dengan segelas air penuh."),
        ]
    )
    mock_llm = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=mock_create))
    )

    service = GraphRAGService(
        settings=Settings(
            _env_file=None,
            llm_base_url="https://api.example.test/v1",
            llm_api_key="router-key",
            llm_model="combo:rollback",
        ),
        client_sparql=mock_sparql,
    )
    with patch.object(service, "_create_llm_client", return_value=mock_llm):
        result = await service.answer_question("Obat batuk berdahak?")

    assert mock_create.await_count == 2
    assert "Minum dengan segelas air penuh." in result.answer
    assert MEDICAL_DISCLAIMER in result.answer
