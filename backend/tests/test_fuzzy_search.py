import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.main import app
from app.services.fuzzy_search import (
    DrugLexiconEntry,
    FuzzySearchIndex,
    damerau_levenshtein,
    fuzzy_search_index,
    phonetic_normalize,
    rank_search_items_by_query,
    score_term_similarity,
)

client = TestClient(app)


def _sample_entries() -> list[DrugLexiconEntry]:
    return [
        DrugLexiconEntry(
            id="paracetamol-500mg",
            uri="http://medifinder.id/ontology/obat#paracetamol-500mg",
            name="Paracetamol 500 mg",
            catalog_source="IONI-ID",
            drug_category="Obat Bebas",
            het_price_idr=3500,
            atc_code="N02BE01",
            brands=["Sanmol", "Panadol", "Biogesic"],
            ingredients=["Paracetamol"],
        ),
        DrugLexiconEntry(
            id="ibuprofen-400mg",
            uri="http://medifinder.id/ontology/obat#ibuprofen-400mg",
            name="Ibuprofen 400 mg",
            catalog_source="IONI-ID",
            drug_category="Obat Bebas Terbatas",
            het_price_idr=5000,
            atc_code="M01AE01",
            brands=["Proris", "Bufect", "Brufen"],
            ingredients=["Ibuprofen"],
        ),
        DrugLexiconEntry(
            id="amoxicillin-500mg",
            uri="http://medifinder.id/ontology/obat#amoxicillin-500mg",
            name="Amoxicillin 500 mg",
            catalog_source="IONI-ID",
            drug_category="Obat Keras",
            het_price_idr=8000,
            atc_code="J01CA04",
            brands=["Amoxsan", "Kalmoxillin"],
            ingredients=["Amoxicillin"],
        ),
        DrugLexiconEntry(
            id="captopril-25mg",
            uri="http://medifinder.id/ontology/obat#captopril-25mg",
            name="Captopril 25 mg",
            catalog_source="IONI-ID",
            drug_category="Obat Keras",
            het_price_idr=4000,
            atc_code="C09AA01",
            brands=["Tensicap"],
            ingredients=["Captopril"],
        ),
        DrugLexiconEntry(
            id="omeprazole-20mg",
            uri="http://medifinder.id/ontology/obat#omeprazole-20mg",
            name="Omeprazole 20 mg",
            catalog_source="IONI-ID",
            drug_category="Obat Keras",
            het_price_idr=9000,
            atc_code="A02BC01",
            brands=["OMZ", "Pumpitor"],
            ingredients=["Omeprazole"],
        ),
    ]


def test_phonetic_and_damerau_levenshtein() -> None:
    assert phonetic_normalize("parasetamol") == phonetic_normalize("paracetamol")
    assert phonetic_normalize("amoksisilin") == phonetic_normalize("amoxicillin")
    assert damerau_levenshtein("omperazole", "omeprazole") == 1
    assert damerau_levenshtein("parstamol", "parasetamol") == 2


def test_score_term_similarity_prefix_and_typos() -> None:
    # Prefix langsung ("para" -> "Paracetamol 500 mg")
    score_prefix, mtype_prefix = score_term_similarity("para", "Paracetamol 500 mg")
    assert score_prefix >= 0.90
    assert mtype_prefix == "prefix"

    # Typo umum ("practamol", "parstamol", "parasetamol", "ibuprofn", "sanml", "prors")
    for typo, target in [
        ("practamol", "Paracetamol 500 mg"),
        ("parstamol", "Paracetamol 500 mg"),
        ("parasetamol", "Paracetamol 500 mg"),
        ("ibuprofn", "Ibuprofen 400 mg"),
        ("amoxilin", "Amoxicillin 500 mg"),
        ("captopil", "Captopril 25 mg"),
        ("omperazole", "Omeprazole 20 mg"),
        ("sanml", "Sanmol"),
        ("prors", "Proris"),
    ]:
        score, mtype = score_term_similarity(typo, target)
        assert score >= 0.72, f"Skor terlalu rendah untuk {typo} -> {target}: {score} ({mtype})"


def test_fuzzy_index_ranking_prefix_and_typo() -> None:
    idx = FuzzySearchIndex()
    idx._drugs = _sample_entries()
    idx._indications = [
        ("Demam", []),
        ("Hipertensi", ["Darah Tinggi"]),
        ("Nyeri Sendi", []),
    ]
    idx._reactions = [
        ("Nausea", ["Mual"]),
        ("Headache", ["Sakit Kepala"]),
        ("Dizziness", ["Pusing"]),
        ("Insomnia", ["Susah Tidur"]),
    ]
    idx._loaded_at = time.monotonic()

    # Prefix "para" -> Paracetamol urutan pertama, bukan fuzzy
    hits_prefix = idx.search_drugs_ranked("para", limit=5)
    assert hits_prefix
    assert hits_prefix[0].entry.id == "paracetamol-500mg"
    assert hits_prefix[0].match_type == "prefix"

    # Typo "practamol" -> Paracetamol dengan match_type == "fuzzy"
    hits_typo = idx.search_drugs_ranked("practamol", limit=5)
    assert hits_typo
    assert hits_typo[0].entry.id == "paracetamol-500mg"
    assert hits_typo[0].match_type == "fuzzy"

    # Typo merek "sanml" -> Paracetamol (Sanmol)
    hits_brand = idx.search_drugs_ranked("sanml", limit=5)
    assert hits_brand
    assert hits_brand[0].entry.id == "paracetamol-500mg"
    assert hits_brand[0].matched_text == "Sanmol"
    assert hits_brand[0].match_type == "fuzzy"

    # Typo indikasi & reaksi
    assert "Hipertensi" in idx.resolve_fuzzy_indication("darh tinggi")
    assert "Nausea" in idx.resolve_fuzzy_reaction("nausa")


def test_rank_search_items_by_query_puts_prefix_first() -> None:
    items = [
        SimpleNamespace(
            name="Aspirin + Paracetamol",
            brand_names=[],
            active_ingredients=["Paracetamol"],
            catalog_source="IONI-ID",
        ),
        SimpleNamespace(
            name="Paracetamol 500 mg",
            brand_names=["Sanmol"],
            active_ingredients=["Paracetamol"],
            catalog_source="IONI-ID",
        ),
    ]
    ranked = rank_search_items_by_query(items, "para")
    assert ranked[0].name == "Paracetamol 500 mg"


def test_suggest_endpoint_prefix_and_typo() -> None:
    orig_drugs = fuzzy_search_index._drugs
    orig_loaded_at = fuzzy_search_index._loaded_at
    try:
        fuzzy_search_index._drugs = _sample_entries()
        fuzzy_search_index._loaded_at = time.monotonic()

        with patch.object(fuzzy_search_index, "ensure_loaded", new=AsyncMock(return_value=True)):
            resp_prefix = client.get("/api/drugs/suggest?q=para&limit=5")
            assert resp_prefix.status_code == 200
            body_prefix = resp_prefix.json()
            assert body_prefix["fuzzy_matched"] is False
            assert body_prefix["data"][0]["id"] == "paracetamol-500mg"

            resp_typo = client.get("/api/drugs/suggest?q=practamol&limit=5")
            assert resp_typo.status_code == 200
            body_typo = resp_typo.json()
            assert body_typo["fuzzy_matched"] is True
            assert body_typo["data"][0]["id"] == "paracetamol-500mg"
            assert "Paracetamol 500 mg" in body_typo["corrected_terms"]
    finally:
        fuzzy_search_index._drugs = orig_drugs
        fuzzy_search_index._loaded_at = orig_loaded_at


def test_search_drugs_fuzzy_fallback_on_typo() -> None:
    orig_drugs = fuzzy_search_index._drugs
    orig_loaded_at = fuzzy_search_index._loaded_at
    try:
        fuzzy_search_index._drugs = _sample_entries()
        fuzzy_search_index._loaded_at = time.monotonic()

        empty_count = [{"total": "0"}]
        empty_rows: list[dict[str, str]] = []
        fuzzy_rows = [
            {
                "obat": "http://medifinder.id/ontology/obat#paracetamol-500mg",
                "label": "Paracetamol 500 mg",
                "catalogSource": "IONI-ID",
                "brands": "Sanmol|Panadol",
                "ingredients": "Paracetamol",
                "indications": "Demam|Nyeri",
            }
        ]

        with (
            patch.object(fuzzy_search_index, "ensure_loaded", new=AsyncMock(return_value=True)),
            patch(
                "app.routers.drugs.sparql_client.select",
                new=AsyncMock(side_effect=[empty_count, empty_rows, fuzzy_rows]),
            ),
        ):
            resp = client.get("/api/drugs/search?q=parstamol&source=ALL")
            assert resp.status_code == 200
            body = resp.json()
            assert body["fuzzy_matched"] is True
            assert body["data"][0]["id"] == "paracetamol-500mg"
            assert "Paracetamol 500 mg" in body["corrected_terms"]
    finally:
        fuzzy_search_index._drugs = orig_drugs
        fuzzy_search_index._loaded_at = orig_loaded_at


def test_reactions_search_fuzzy_fallback_on_typo() -> None:
    orig_rxns = fuzzy_search_index._reactions
    orig_loaded_at = fuzzy_search_index._loaded_at
    try:
        fuzzy_search_index._reactions = [
            ("Nausea", ["Mual"]),
            ("Headache", ["Sakit Kepala"]),
            ("Dizziness", ["Pusing"]),
        ]
        fuzzy_search_index._loaded_at = time.monotonic()

        empty_rows: list[dict[str, str]] = []
        nausea_rows = [
            {
                "obat": "http://medifinder.id/ontology/obat#metformin-500mg",
                "label": "Metformin 500 mg",
                "catalogSource": "IONI-ID",
                "effLabel": "Nausea",
                "effAltLabel": "Mual",
                "reportCount": "1200",
                "seriousCount": "100",
                "deathCount": "2",
                "hospCount": "15",
            }
        ]

        with (
            patch.object(fuzzy_search_index, "ensure_loaded", new=AsyncMock(return_value=True)),
            patch(
                "app.routers.drugs.sparql_client.select",
                new=AsyncMock(side_effect=[empty_rows, nausea_rows]),
            ),
        ):
            resp = client.get("/api/reactions/search?q=nausa")
            assert resp.status_code == 200
            body = resp.json()
            assert body["fuzzy_matched"] is True
            assert body["corrected_terms"] == ["Nausea"]
            assert body["data"][0]["effect"] == "Nausea"
    finally:
        fuzzy_search_index._reactions = orig_rxns
        fuzzy_search_index._loaded_at = orig_loaded_at
