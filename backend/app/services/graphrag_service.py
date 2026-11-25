from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    RateLimitError,
)

from app.core.config import Settings, get_settings
from app.services.sparql_client import FusekiError, SparqlClient, sparql_client

GOOGLE_AI_STUDIO_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
PRIMARY_MODEL = "gemini-2.5-flash"
FALLBACK_MODEL = "gemini-2.5-flash-lite"

MEDICAL_DISCLAIMER = (
    "Catatan: Informasi ini bersifat edukatif berdasarkan basis data semantik obat "
    "dan tidak menggantikan konsultasi langsung dengan dokter atau apoteker."
)

STOPWORDS_ID = {
    "apa", "apakah", "bagaimana", "berapa", "bisa", "boleh", "buat", "cara",
    "dan", "dari", "dengan", "di", "efek", "fungsi", "guna", "itu", "jika",
    "kapan", "ke", "kegunaan", "kenapa", "mana", "minum", "obat", "untuk",
    "yang", "saya", "anda", "kita", "atau", "pada", "dalam", "ada", "tidak",
    "sakit", "penyakit", "gejala", "dosis", "interaksi", "samping", "sama",
    "tolong", "jelaskan", "sebutkan", "cari", "tentang", "ini", "tersebut",
}

SPARQL_PREFIXES = """PREFIX rdf:    <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs:   <http://www.w3.org/2000/01/rdf-schema#>
PREFIX owl:    <http://www.w3.org/2002/07/owl#>
PREFIX skos:   <http://www.w3.org/2004/02/skos/core#>
PREFIX dc:     <http://purl.org/dc/elements/1.1/>
PREFIX schema: <https://schema.org/>
PREFIX obat:   <http://medifinder.org/ontology/obat#>
"""


@dataclass
class ReferencedDrug:
    id: str
    name: str


@dataclass
class GraphRAGResult:
    answer: str
    referenced_drugs: list[ReferencedDrug]
    sparql_query_used: str
    model_used: str


def _escape_sparql_literal(value: str) -> str:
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


def extract_candidate_entities(question: str) -> list[str]:
    """Mengekstrak kata kunci entitas obat atau penyakit dari pertanyaan pengguna."""
    tokens = re.findall(r"[a-zA-Z0-9+-]+", question.lower())
    candidates: list[str] = []
    for token in tokens:
        if len(token) >= 3 and token not in STOPWORDS_ID and token not in candidates:
            candidates.append(token)
    if not candidates and question.strip():
        candidates.append(question.strip()[:60])
    return candidates[:6]


def build_subgraph_sparql_query(entities: list[str]) -> str:
    """Menyusun query SPARQL 1.1 untuk mengambil subgraf fakta obat terkait."""
    entity_filters: list[str] = []
    for term in entities:
        safe = _escape_sparql_literal(term)
        entity_filters.append(
            "("
            f'CONTAINS(LCASE(STR(?label)), LCASE("{safe}")) || '
            f'(BOUND(?brandName) && CONTAINS(LCASE(STR(?brandName)), LCASE("{safe}"))) || '
            f'(BOUND(?ingredientLabel) && CONTAINS(LCASE(STR(?ingredientLabel)), LCASE("{safe}"))) || '
            f'(BOUND(?indicationLabel) && CONTAINS(LCASE(STR(?indicationLabel)), LCASE("{safe}"))) || '
            f'(BOUND(?indicationAltLabel) && CONTAINS(LCASE(STR(?indicationAltLabel)), LCASE("{safe}")))'
            ")"
        )

    filter_clause = f"FILTER({' || '.join(entity_filters)})" if entity_filters else ""

    return f"""{SPARQL_PREFIXES}
SELECT DISTINCT
  ?obat ?label ?brandName ?description
  ?ingredientLabel ?adultDose ?childDose ?maxDailyDose ?route
  ?indicationLabel ?indicationAltLabel
  ?sideEffect ?secondarySideEffect ?interactionNote
  ?similarDrugLabel
WHERE {{
  ?obat a schema:Drug ;
        rdfs:label ?label .

  OPTIONAL {{ ?obat obat:namaDagang ?brandName . }}
  OPTIONAL {{ ?obat schema:description ?description . }}
  OPTIONAL {{
    ?obat obat:mengandungZatAktif ?ing .
    OPTIONAL {{ ?ing rdfs:label ?ingredientLabel . }}
  }}
  OPTIONAL {{ ?obat obat:dosisDewasa ?adultDose . }}
  OPTIONAL {{ ?obat obat:dosisAnak ?childDose . }}
  OPTIONAL {{ ?obat obat:dosisMaksimalHarian ?maxDailyDose . }}
  OPTIONAL {{ ?obat obat:rutePemberian ?route . }}
  OPTIONAL {{
    ?obat (obat:mengobatiPenyakit|obat:memilikiIndikasi) ?indNode .
    OPTIONAL {{ ?indNode rdfs:label ?indicationLabel . }}
    OPTIONAL {{ ?indNode skos:altLabel ?indicationAltLabel . }}
  }}
  OPTIONAL {{ ?obat obat:efekSamping ?sideEffect . }}
  OPTIONAL {{ ?obat obat:efekSampingSekunder ?secondarySideEffect . }}
  OPTIONAL {{ ?obat obat:catatanInteraksi ?interactionNote . }}
  OPTIONAL {{
    ?obat obat:memilikiEfekSamaDengan ?similarDrug .
    OPTIONAL {{ ?similarDrug rdfs:label ?similarDrugLabel . }}
  }}
  {filter_clause}
}}
LIMIT 60
"""


class GraphRAGService:
    """Layanan Chatbot GraphRAG Obat menggunakan AsyncOpenAI ke Google AI Studio."""

    def __init__(
        self,
        settings: Settings | None = None,
        client_sparql: SparqlClient | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.sparql = client_sparql or sparql_client

    def _create_llm_client(self) -> AsyncOpenAI:
        return AsyncOpenAI(
            api_key=self.settings.gemini_api_key or "missing-api-key",
            base_url=GOOGLE_AI_STUDIO_BASE_URL,
            timeout=25.0,
        )

    def _format_subgraph_context(
        self, rows: list[dict[str, str]]
    ) -> tuple[str, list[ReferencedDrug]]:
        grouped: dict[str, dict[str, Any]] = {}
        for row in rows:
            uri = row.get("obat", "")
            if not uri:
                continue
            drug_id = _extract_id(uri)
            if uri not in grouped:
                grouped[uri] = {
                    "id": drug_id,
                    "name": row.get("label", drug_id),
                    "brands": set(),
                    "description": row.get("description", ""),
                    "ingredients": set(),
                    "adult_dose": row.get("adultDose", ""),
                    "child_dose": row.get("childDose", ""),
                    "max_daily": row.get("maxDailyDose", ""),
                    "route": row.get("route", ""),
                    "indications": set(),
                    "side_effects": set(),
                    "interactions": set(),
                    "similar_drugs": set(),
                }
            entry = grouped[uri]
            for field, key in [
                ("brands", "brandName"),
                ("ingredients", "ingredientLabel"),
                ("indications", "indicationLabel"),
                ("side_effects", "sideEffect"),
                ("side_effects", "secondarySideEffect"),
                ("interactions", "interactionNote"),
                ("similar_drugs", "similarDrugLabel"),
            ]:
                val = row.get(key, "").strip()
                if val:
                    entry[field].add(val)

        referenced = [
            ReferencedDrug(id=item["id"], name=item["name"])
            for item in grouped.values()
        ]

        blocks: list[str] = []
        for item in grouped.values():
            block = [
                f"Obat: {item['name']} (ID: {item['id']})",
                f"Merek Dagang: {', '.join(sorted(item['brands'])) or '-'}",
                f"Deskripsi: {item['description'] or '-'}",
                f"Zat Aktif: {', '.join(sorted(item['ingredients'])) or '-'}",
                f"Dosis Dewasa: {item['adult_dose'] or '-'}",
                f"Dosis Anak: {item['child_dose'] or '-'}",
                f"Dosis Maksimal Harian: {item['max_daily'] or '-'}",
                f"Rute Pemberian: {item['route'] or '-'}",
                f"Indikasi: {', '.join(sorted(item['indications'])) or '-'}",
                f"Efek Samping: {', '.join(sorted(item['side_effects'])) or '-'}",
                f"Interaksi Obat: {' | '.join(sorted(item['interactions'])) or '-'}",
                f"Obat dengan Efek Sama: {', '.join(sorted(item['similar_drugs'])) or '-'}",
            ]
            blocks.append("\n".join(block))

        return "\n\n---\n\n".join(blocks), referenced

    async def _call_gemini_with_fallback(
        self,
        system_prompt: str,
        user_prompt: str,
    ) -> tuple[str, str]:
        llm = self._create_llm_client()
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        for model_name in (PRIMARY_MODEL, FALLBACK_MODEL):
            try:
                completion = await llm.chat.completions.create(
                    model=model_name,
                    messages=messages,  # type: ignore[arg-type]
                    temperature=0.2,
                )
                content = completion.choices[0].message.content or ""
                return content.strip(), model_name
            except (
                RateLimitError,
                APITimeoutError,
                APIConnectionError,
                APIStatusError,
            ) as exc:
                if model_name == FALLBACK_MODEL:
                    raise RuntimeError(
                        f"Model utama dan fallback gagal merespons: {exc}"
                    ) from exc

        raise RuntimeError("Gagal memanggil layanan LLM.")

    async def answer_question(self, question: str) -> GraphRAGResult:
        """Menjalankan pipeline GraphRAG lengkap dari ekstraksi entitas hingga jawaban terikat fakta."""
        entities = extract_candidate_entities(question)
        sparql_query = build_subgraph_sparql_query(entities)

        try:
            rows = await self.sparql.select(sparql_query)
        except FusekiError:
            rows = []

        context_text, referenced_drugs = self._format_subgraph_context(rows)

        if not context_text:
            return GraphRAGResult(
                answer=(
                    "Maaf, informasi mengenai obat atau kondisi yang Anda tanyakan "
                    "belum tersedia dalam basis data semantik MediFinder saat ini.\n\n"
                    f"{MEDICAL_DISCLAIMER}"
                ),
                referenced_drugs=[],
                sparql_query_used=sparql_query,
                model_used="none",
            )

        if not self.settings.gemini_api_key:
            drug_names = ", ".join(d.name for d in referenced_drugs)
            return GraphRAGResult(
                answer=(
                    f"Ditemukan data relevan pada graf pengetahuan untuk: {drug_names}. "
                    "Namun GEMINI_API_KEY belum dikonfigurasi pada server untuk menyusun ringkasan naratif.\n\n"
                    f"{MEDICAL_DISCLAIMER}"
                ),
                referenced_drugs=referenced_drugs,
                sparql_query_used=sparql_query,
                model_used="none",
            )

        system_prompt = (
            "Anda adalah asisten informasi klinis MediFinder. "
            "Jawab pertanyaan pengguna HANYA berdasarkan fakta subgraf RDF di bawah ini. "
            "DILARANG mengarang fakta di luar subgraf. Jika informasi spesifik tidak tercantum "
            "pada subgraf, nyatakan secara jujur bahwa data tersebut belum tersedia. "
            "DILARANG menggunakan emoji. Gunakan bahasa Indonesia yang ringkas, jelas, dan objektif. "
            f"Selalu akhiri jawaban dengan kalimat disclaimer berikut persis: '{MEDICAL_DISCLAIMER}'"
        )
        user_prompt = (
            f"Fakta Subgraf RDF:\n{context_text}\n\n"
            f"Pertanyaan Pengguna: {question}"
        )

        raw_answer, model_used = await self._call_gemini_with_fallback(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
        )

        if MEDICAL_DISCLAIMER not in raw_answer:
            raw_answer = f"{raw_answer}\n\n{MEDICAL_DISCLAIMER}"

        return GraphRAGResult(
            answer=raw_answer,
            referenced_drugs=referenced_drugs,
            sparql_query_used=sparql_query,
            model_used=model_used,
        )


graphrag_service = GraphRAGService()
