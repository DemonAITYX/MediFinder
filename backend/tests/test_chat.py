from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient
from openai import RateLimitError

from app.core.config import Settings
from app.main import app
from app.services.graphrag_service import (
    FALLBACK_MODEL,
    MEDICAL_DISCLAIMER,
    PRIMARY_MODEL,
    GraphRAGService,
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
        settings=Settings(gemini_api_key="test-key"),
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
        settings=Settings(gemini_api_key="test-key"),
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
