from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.config import Settings
from app.services.graphrag_service import (
    MEDICAL_DISCLAIMER,
    GraphRAGService,
    detect_query_signals,
    extract_candidate_entities,
)


def _make_completion(text: str) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=text))]
    )


def test_detect_new_intents_and_lay_synonyms() -> None:
    sig_inter = detect_query_signals("Bolehkah minum ibuprofen bersamaan dengan captopril?")
    assert sig_inter["intent"] == "interaction_check"
    assert "ibuprofen" in sig_inter["entities"]
    assert "captopril" in sig_inter["entities"]

    sig_cmp = detect_query_signals("Apa bedanya paracetamol dan ibuprofen untuk demam?")
    assert sig_cmp["intent"] == "compare_drugs"
    assert "paracetamol" in sig_cmp["entities"]
    assert "ibuprofen" in sig_cmp["entities"]

    sig_preg = detect_query_signals("Apakah paracetamol aman untuk ibu hamil?")
    assert sig_preg["intent"] == "special_population"
    assert "paracetamol" in sig_preg["entities"]

    sig_edu = detect_query_signals("Kenapa antibiotik seperti amox harus dihabiskan?")
    assert sig_edu["intent"] == "clinical_education"
    assert "amoxicillin" in sig_edu["entities"]

    sig_er = detect_query_signals("Pasien mengalami bengkak di bibir dan sesak napas setelah minum obat, harus bagaimana?")
    assert sig_er["intent"] == "emergency_triage"
    assert len(sig_er["red_flags"]) >= 1

    # Normalisasi typo bahasa Indonesia
    ents = extract_candidate_entities("dosis parasetamol untuk maag dan kencing manis")
    assert "paracetamol" in ents
    assert "diabetes" in ents


@pytest.mark.anyio
async def test_interaction_check_runs_pairwise_sparql_query() -> None:
    cand_rows = [
        {
            "obat": "http://medifinder.org/resource/obat/ibuprofen-400mg",
            "label": "Ibuprofen",
            "requiresPrescription": "false",
            "safetyScore": "78.0",
        },
        {
            "obat": "http://medifinder.org/resource/obat/captopril-25mg",
            "label": "Captopril",
            "requiresPrescription": "true",
            "safetyScore": "85.0",
        },
    ]
    pairwise_rows = [
        {
            "candObat": "http://medifinder.org/resource/obat/ibuprofen-400mg",
            "candLabel": "Ibuprofen",
            "curZatLabel": "Captopril",
            "kind": "clinical_interaction",
            "severity": "Sedang",
            "desc": "Ibuprofen menurunkan efek antihipertensi Captopril dan meningkatkan beban ginjal.",
            "source": "IONI BPOM",
        }
    ]
    mock_sparql = MagicMock()
    mock_sparql.select = AsyncMock(side_effect=[cand_rows, pairwise_rows])

    mock_create = AsyncMock(
        return_value=_make_completion(
            "Mengonsumsi Ibuprofen bersamaan dengan Captopril sebaiknya dihindari karena interaksi tingkat sedang dapat menurunkan efektivitas kontrol tekanan darah dan membebani fungsi ginjal."
        )
    )
    mock_llm = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=mock_create)))

    service = GraphRAGService(
        settings=Settings(_env_file=None, gemini_api_key="test-key"),
        client_sparql=mock_sparql,
    )
    with patch.object(service, "_create_llm_client", return_value=mock_llm):
        result = await service.answer_question("Bolehkah minum ibuprofen bersamaan dengan captopril?")

    assert result.intent_detected == "interaction_check"
    assert mock_sparql.select.await_count == 2
    assert any(d.id == "ibuprofen-400mg" for d in result.avoided_drugs)
    assert "hindari" in result.answer.lower() or "interaksi" in result.answer.lower()
    assert MEDICAL_DISCLAIMER in result.answer


@pytest.mark.anyio
async def test_multi_turn_coreference_inherits_previous_drug_entity() -> None:
    mock_rows = [
        {
            "obat": "http://medifinder.org/resource/obat/amoxicillin-500mg",
            "label": "Amoxicillin",
            "sideEffect": "Diare ringan, mual",
            "adultDose": "500 mg tiap 8 jam",
        }
    ]
    mock_sparql = MagicMock()
    mock_sparql.select = AsyncMock(return_value=mock_rows)
    mock_create = AsyncMock(
        return_value=_make_completion("Efek samping Amoxicillin yang paling sering muncul meliputi mual atau diare ringan.")
    )
    mock_llm = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=mock_create)))

    service = GraphRAGService(
        settings=Settings(_env_file=None, gemini_api_key="test-key"),
        client_sparql=mock_sparql,
    )
    history = [
        {"role": "user", "content": "Jelaskan kegunaan Amoxicillin 500 mg"},
        {"role": "assistant", "content": "Amoxicillin adalah antibiotik penisilin untuk infeksi bakteri."},
    ]
    with patch.object(service, "_create_llm_client", return_value=mock_llm):
        result = await service.answer_question("Efek sampingnya apa saja?", history=history)

    assert "amoxicillin" in result.sparql_query_used.lower()
    assert len(result.referenced_drugs) == 1
    assert result.referenced_drugs[0].id == "amoxicillin-500mg"
    assert MEDICAL_DISCLAIMER in result.answer


@pytest.mark.anyio
async def test_clinical_education_and_emergency_triage_work_without_kg_hit() -> None:
    mock_sparql = MagicMock()
    mock_sparql.select = AsyncMock(return_value=[])
    mock_create = AsyncMock(
        return_value=_make_completion(
            "Obat generik berlogo dan obat bermerek memiliki zat aktif serta standar mutu BPOM yang setara, berbeda terutama pada merek dagang dan harga."
        )
    )
    mock_llm = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=mock_create)))

    service = GraphRAGService(
        settings=Settings(_env_file=None, gemini_api_key="test-key"),
        client_sparql=mock_sparql,
    )
    with patch.object(service, "_create_llm_client", return_value=mock_llm):
        res_edu = await service.answer_question("Apa bedanya obat generik dan paten di Indonesia?")
    assert res_edu.intent_detected == "clinical_education"
    assert res_edu.retrieval_mode == "clinical_knowledge_rag"
    assert "generik" in res_edu.answer.lower()
    assert MEDICAL_DISCLAIMER in res_edu.answer

    res_er = await service.answer_question("Saya mengalami bengkak di bibir dan sesak napas setelah minum obat!")
    assert res_er.intent_detected == "emergency_triage"
    assert res_er.guard_status == "red_flag_detected"
    assert "igd" in res_er.answer.lower()
    assert MEDICAL_DISCLAIMER in res_er.answer
