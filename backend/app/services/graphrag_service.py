from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    RateLimitError,
)

from app.core.config import Settings, get_settings
from app.services.nl2sparql_guard import (
    build_nl2sparql_prompt,
    load_semantic_layer,
    strip_sparql_fences,
    validate_sparql_guard,
)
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
    "aku", "kamu", "kami", "kalian", "mereka", "dia", "gue", "gua", "kena",
    "penyakit", "gejala", "dosis", "interaksi", "samping", "sama", "aman",
    "tolong", "jelaskan", "sebutkan", "cari", "tentang", "ini", "tersebut",
    "sarankan", "rekomendasi", "rekomendasikan", "cocok", "paling", "sering",
    "rutin", "sedang", "punya", "alami", "pasien", "orang", "atas", "tahun",
    "tapi", "tetapi", "namun", "karena", "sebab", "sambil", "serta", "juga",
    "kalau", "sudah", "belum", "masih", "lagi", "sangat", "terjadi", "dialami",
    "dikonsumsi", "konsumsi", "beli", "apotek", "dokter", "resep", "tanpa",
    "bebas", "harga", "murah", "mahal", "rupiah", "bawah", "lebih", "kurang",
    "terbaik", "bagus", "efektif", "ampuh", "cepat", "sembuh", "redakan",
    "meredakan", "mengatasi", "mengobati", "tercatat", "daftar", "semua",
    "menderita", "mengidap", "penderita", "keluhan",
    "lansia", "dewasa", "anak", "wanita", "perempuan", "pria", "laki-laki",
    "usia", "umur", "sekarang", "harian", "kombinasi",
}

MULTIWORD_PHRASES = [
    "sakit kepala",
    "darah tinggi",
    "tekanan darah tinggi",
    "asam lambung",
    "nyeri sendi",
    "nyeri haid",
    "sakit gigi",
    "sakit maag",
    "nyeri ulu hati",
    "kencing manis",
    "gula darah tinggi",
    "panas tinggi",
    "susah tidur",
    "sesak napas",
    "ruam kulit",
    "gagal ginjal",
    "kerusakan hati",
    "asam mefenamat",
    "natrium diklofenak",
    "rinitis alergi",
    "diabetes melitus",
]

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
    reason: str | None = None
    requires_prescription: bool | None = None
    safety_score: float | None = None


@dataclass
class GraphRAGResult:
    answer: str
    referenced_drugs: list[ReferencedDrug]
    sparql_query_used: str
    model_used: str
    intent_detected: str = "drug_info"
    recommended_drugs: list[ReferencedDrug] = field(default_factory=list)
    avoided_drugs: list[ReferencedDrug] = field(default_factory=list)
    source_iris: list[str] = field(default_factory=list)
    retrieval_mode: str = "hybrid_graphrag"
    guard_status: str = "deterministic_template"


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
    """Mengekstrak frasa klinis (termasuk skos:altLabel dari obat_schema.owl) dan entitas obat/penyakit/gejala."""
    low = question.lower()
    candidates: list[str] = []

    # Gabungkan frasa statis + seluruh sinonim penyakit dari Semantic Layer (obat_schema.owl)
    layer = load_semantic_layer()
    dynamic_phrases = [p for p in layer.disease_synonyms if " " in p]
    all_phrases = list(dict.fromkeys(MULTIWORD_PHRASES + dynamic_phrases))
    all_phrases.sort(key=len, reverse=True)

    consumed_phrases: list[str] = []
    for phrase in all_phrases:
        if phrase in low and phrase not in consumed_phrases:
            consumed_phrases.append(phrase)
            # Disambiguasi "darah tinggi" agar tidak ikut mencocokkan substring "gula darah tinggi" (diabetes)
            if phrase == "darah tinggi" and "gula" not in low:
                if "hipertensi" not in candidates:
                    candidates.append("hipertensi")
                continue
            if phrase not in candidates and not any(phrase in existing for existing in candidates):
                candidates.append(phrase)

    tokens = re.findall(r"[a-zA-Z0-9+-]+", low)
    for token in tokens:
        if len(token) >= 3 and token not in STOPWORDS_ID and token not in candidates:
            # Hindari duplikasi kata yang sudah tercakup frasa panjang (termasuk frasa terdisambiguasi seperti "darah tinggi")
            if not any(token in p for p in candidates) and not any(token in p for p in consumed_phrases):
                candidates.append(token)
    if not candidates and question.strip():
        candidates.append(question.strip()[:60])
    return candidates[:6]


def detect_query_signals(question: str) -> dict[str, Any]:
    """Deteksi intent (termasuk NL2SPARQL analitik), kelompok demografis, dan pola interaksi secara deterministik."""
    low = question.lower()
    age_group: str | None = None
    if re.search(r"\b(lansia|manula|tua)\b|di atas 60|>\s*60|>=\s*60|usia 60", low):
        age_group = "lansia"
    elif re.search(r"\b(anak|anak-anak|balita|pediatri)\b|di bawah 18", low):
        age_group = "anak"
    elif re.search(r"\bdewasa\b", low):
        age_group = "dewasa"

    sex: str | None = None
    if re.search(r"\b(perempuan|wanita|ibu)\b", low):
        sex = "perempuan"
    elif re.search(r"\b(laki-laki|pria|lelaki)\b", low):
        sex = "laki-laki"

    is_reaction_lookup = bool(
        re.search(r"(obat apa|obat mana|daftar obat).*(memicu|menyebabkan|bikin|efek samping)", low)
        or re.search(r"(efek samping|gejala).*(memicu|paling sering menyebabkan)", low)
    )
    is_demographic = bool((age_group or sex) and any(w in low for w in ("efek samping", "risiko", "reaksi", "keamanan")))
    is_analytical = bool(
        re.search(
            r"(harga|het|termurah|termahal|di bawah\s*rp|kurang dari\s*rp|<\s*rp|berapa jumlah|berapa banyak|daftar semua|ranking|peringkat|paling aman|teraman|terbanyak|grup terapi|kelas terapi|tanpa resep.*(di bawah|kurang|termurah))",
            low,
        )
    )
    is_interaction_q = bool(
        re.search(r"(bolehkah|aman.*(dengan|bersama|bareng)|interaksi|kombinasi|dicampur|bersamaan)", low)
    )
    is_recommendation = bool(
        re.search(r"(sarankan|rekomendasi|obat apa yang|obat untuk|cocok untuk|aman untuk|saya mengalami|saya sedang)", low)
    )

    if is_demographic:
        intent = "demographic_safety"
    elif is_reaction_lookup:
        intent = "reaction_lookup"
    elif is_analytical:
        intent = "analytical_nl2sparql"
    elif is_recommendation:
        intent = "recommend_drug"
    elif is_interaction_q:
        intent = "interaction_check"
    else:
        intent = "drug_info"

    return {
        "intent": intent,
        "age_group": age_group,
        "sex": sex,
        "entities": extract_candidate_entities(question),
    }


def build_subgraph_sparql_query(entities: list[str]) -> str:
    """Menyusun query SPARQL 1.1 anti-Cartesian-truncation dengan GROUP_CONCAT per obat."""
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
SELECT
  ?obat ?label ?catalogSource ?description ?moaId ?drugCategory ?requiresPrescription ?hetPrice
  ?adultDose ?childDose ?maxDailyDose ?route ?safetyScore ?faersReports ?faersFatal
  (GROUP_CONCAT(DISTINCT STR(?brandName); SEPARATOR="||") AS ?brandNames)
  (GROUP_CONCAT(DISTINCT STR(?ingredientLabel); SEPARATOR="||") AS ?ingredients)
  (GROUP_CONCAT(DISTINCT STR(?indicationLabel); SEPARATOR="||") AS ?indications)
  (GROUP_CONCAT(DISTINCT STR(?sideEffect); SEPARATOR="||") AS ?sideEffects)
  (GROUP_CONCAT(DISTINCT STR(?secondarySideEffect); SEPARATOR="||") AS ?secondarySideEffects)
  (GROUP_CONCAT(DISTINCT STR(?interactionNote); SEPARATOR="||") AS ?interactionNotes)
  (GROUP_CONCAT(DISTINCT STR(?similarDrugLabel); SEPARATOR="||") AS ?similarDrugs)
  (GROUP_CONCAT(DISTINCT STR(?foodInter); SEPARATOR="||") AS ?foodInteractions)
  (GROUP_CONCAT(DISTINCT STR(?moaLabel); SEPARATOR="||") AS ?moaLabels)
WHERE {{
  {{
    SELECT DISTINCT ?obat ?label ?catalogSource ?safetyScore
    WHERE {{
      ?obat a schema:Drug ;
            rdfs:label ?label .
      OPTIONAL {{ ?obat obat:sumberKatalog ?catalogSource . }}
      OPTIONAL {{ ?obat obat:namaDagang ?brandName . }}
      OPTIONAL {{
        ?obat obat:mengandungZatAktif ?ing .
        OPTIONAL {{ ?ing rdfs:label ?ingredientLabel . }}
      }}
      OPTIONAL {{
        ?obat (obat:mengobatiPenyakit|obat:memilikiIndikasi) ?indNode .
        OPTIONAL {{ ?indNode rdfs:label ?indicationLabel . }}
        OPTIONAL {{ ?indNode skos:altLabel ?indicationAltLabel . }}
      }}
      OPTIONAL {{ ?obat obat:skorKeamananEmpiris ?safetyScore . }}
      {filter_clause}
    }}
    ORDER BY IF(COALESCE(STR(?catalogSource), "") = "IONI-ID", 0, IF(COALESCE(STR(?catalogSource), "") = "FDA-SPL-ID", 1, 2)) DESC(COALESCE(?safetyScore, 0)) ?label
    LIMIT 12
  }}
  OPTIONAL {{ ?obat obat:namaDagang ?brandName . }}
  OPTIONAL {{ ?obat schema:description ?description . }}
  OPTIONAL {{ ?obat obat:mekanismeKerjaID ?moaId . }}
  OPTIONAL {{ ?obat obat:golonganObat ?drugCategory . }}
  OPTIONAL {{ ?obat obat:wajibResep ?requiresPrescription . }}
  OPTIONAL {{ ?obat obat:hargaHET ?hetPrice . }}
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
  }}
  OPTIONAL {{ ?obat obat:efekSamping ?sideEffect . }}
  OPTIONAL {{ ?obat obat:efekSampingSekunder ?secondarySideEffect . }}
  OPTIONAL {{ ?obat obat:catatanInteraksi ?interactionNote . }}
  OPTIONAL {{
    ?obat obat:memilikiEfekSamaDengan ?similarDrug .
    FILTER(?similarDrug != ?obat)
    OPTIONAL {{ ?similarDrug rdfs:label ?similarDrugLabel . }}
  }}
  OPTIONAL {{
    ?obat obat:memilikiInteraksiMakanan ?fiNode .
    ?fiNode rdfs:label ?foodInter .
  }}
  OPTIONAL {{
    ?obat obat:tergolongFarmakologi ?moaNode .
    ?moaNode a obat:MekanismeKerja ; rdfs:label ?moaLabel .
  }}
  OPTIONAL {{ ?obat obat:jumlahLaporanFAERS ?faersReports . }}
  OPTIONAL {{ ?obat obat:jumlahKasusFatal ?faersFatal . }}
}}
GROUP BY
  ?obat ?label ?catalogSource ?description ?moaId ?drugCategory ?requiresPrescription ?hetPrice
  ?adultDose ?childDose ?maxDailyDose ?route ?safetyScore ?faersReports ?faersFatal
ORDER BY IF(COALESCE(STR(?catalogSource), "") = "IONI-ID", 0, IF(COALESCE(STR(?catalogSource), "") = "FDA-SPL-ID", 1, 2)) DESC(COALESCE(?safetyScore, 0)) ?label
"""


def build_reaction_lookup_query(entities: list[str]) -> str:
    """Query terbalik FAERS + MedDRA untuk menemukan obat pemicu suatu efek samping."""
    safe_entities = [_escape_sparql_literal(t) for t in entities if t.strip()]
    if not safe_entities:
        return ""
    filters = " || ".join(
        f'(CONTAINS(LCASE(STR(?effLabel)), LCASE("{t}")) || '
        f'(BOUND(?effAltLabel) && CONTAINS(LCASE(STR(?effAltLabel)), LCASE("{t}"))))'
        for t in safe_entities
    )
    return f"""{SPARQL_PREFIXES}
SELECT DISTINCT ?obat ?label ?effLabel ?effAltLabel ?reportCount ?seriousCount ?deathCount ?safetyScore
WHERE {{
  ?obat a schema:Drug ;
        rdfs:label ?label ;
        obat:memilikiProfilEfekSamping ?prof .
  ?prof obat:merujukEfekSamping ?eff ;
        obat:jumlahLaporanFAERS ?reportCount .
  FILTER NOT EXISTS {{ ?prof a obat:ProfilEfekSampingDemografis . }}
  ?eff rdfs:label ?effLabel .
  OPTIONAL {{ ?eff skos:altLabel ?effAltLabel . }}
  OPTIONAL {{ ?prof obat:jumlahKasusSerius ?seriousCount . }}
  OPTIONAL {{ ?prof obat:jumlahKasusFatal ?deathCount . }}
  OPTIONAL {{ ?obat obat:skorKeamananEmpiris ?safetyScore . }}
  FILTER({filters})
}}
ORDER BY DESC(?reportCount)
LIMIT 15
"""


def build_demographic_query(entities: list[str], age_group: str | None, sex: str | None) -> str:
    """Query profil efek samping FAERS MedDRA berdasarkan kelompok usia / jenis kelamin."""
    safe_entities = [_escape_sparql_literal(t) for t in entities if t.strip()]
    if not safe_entities:
        return ""
    drug_filter = " || ".join(
        f'CONTAINS(LCASE(STR(?label)), LCASE("{t}"))'
        for t in safe_entities
    )
    demo_conds: list[str] = []
    if age_group:
        demo_conds.append(f'(BOUND(?ageGroup) && LCASE(STR(?ageGroup)) = "{_escape_sparql_literal(age_group)}")')
    if sex:
        demo_conds.append(f'(BOUND(?sexVal) && LCASE(STR(?sexVal)) = "{_escape_sparql_literal(sex)}")')
    demo_clause = f"FILTER({' || '.join(demo_conds)})" if demo_conds else ""

    return f"""{SPARQL_PREFIXES}
SELECT DISTINCT ?obat ?label ?ageGroup ?sexVal ?strataTotal ?effLabel ?effAltLabel ?reportCount ?seriousCount
WHERE {{
  ?obat a schema:Drug ;
        rdfs:label ?label ;
        obat:memilikiProfilEfekSamping ?prof .
  ?prof a obat:ProfilEfekSampingDemografis ;
        obat:merujukEfekSamping ?eff ;
        obat:jumlahLaporanFAERS ?reportCount .
  ?eff rdfs:label ?effLabel .
  OPTIONAL {{ ?eff skos:altLabel ?effAltLabel . }}
  OPTIONAL {{ ?prof obat:kelompokUsia ?ageGroup . }}
  OPTIONAL {{ ?prof obat:jenisKelamin ?sexVal . }}
  OPTIONAL {{ ?prof obat:totalLaporanStrata ?strataTotal . }}
  OPTIONAL {{ ?prof obat:jumlahKasusSerius ?seriousCount . }}
  FILTER({drug_filter})
  {demo_clause}
}}
ORDER BY DESC(?reportCount)
LIMIT 25
"""


def build_interaction_safety_query(candidate_uris: list[str], current_med_terms: list[str]) -> str:
    """Mengecek apakah obat kandidat berinteraksi (IONI/FDA Label atau Polifarmasi FAERS) dengan obat yang sedang diminum (nama generik, zat aktif, atau merek dagang)."""
    safe_terms = [_escape_sparql_literal(m) for m in current_med_terms[:6] if m.strip()]
    if not candidate_uris or not safe_terms:
        return ""
    cand_values = " ".join(f"<{u}>" for u in candidate_uris[:15])
    med_filter = " || ".join(
        f'(CONTAINS(LCASE(STR(?curZatLabel)), LCASE("{t}")) '
        f'|| (BOUND(?curBrand) && CONTAINS(LCASE(STR(?curBrand)), LCASE("{t}"))) '
        f'|| (BOUND(?curDrugLabel) && CONTAINS(LCASE(STR(?curDrugLabel)), LCASE("{t}"))))'
        for t in safe_terms
    )
    return f"""{SPARQL_PREFIXES}
SELECT DISTINCT ?candObat ?candLabel ?curZatLabel ?kind ?severity ?desc ?source
WHERE {{
  VALUES ?candObat {{ {cand_values} }}
  ?candObat rdfs:label ?candLabel ;
            obat:mengandungZatAktif ?candZat .
  ?curZat a obat:ZatAktif ;
          rdfs:label ?curZatLabel .
  OPTIONAL {{
    ?curDrug a schema:Drug ;
             obat:mengandungZatAktif ?curZat ;
             rdfs:label ?curDrugLabel .
    OPTIONAL {{ ?curDrug obat:namaDagang ?curBrand . }}
  }}
  FILTER(?candZat != ?curZat)
  FILTER({med_filter})
  {{
    ?node a obat:InteraksiObat ;
          obat:melibatkanZat ?candZat ;
          obat:melibatkanZat ?curZat ;
          obat:tingkatKeparahan ?severity ;
          obat:deskripsiInteraksi ?desc .
    OPTIONAL {{ ?node dc:source ?source . }}
    BIND("clinical_interaction" AS ?kind)
  }}
  UNION
  {{
    ?node a obat:PolaPolifarmasi ;
          obat:melibatkanZat ?candZat ;
          obat:melibatkanZat ?curZat ;
          obat:polaPeranObat ?rolePattern ;
          obat:jumlahLaporanPolifarmasi ?coCount .
    OPTIONAL {{ ?node obat:jumlahKasusFatal ?deathCount . }}
    OPTIONAL {{ ?node dc:source ?source . }}
    BIND("faers_polypharmacy" AS ?kind)
    BIND(IF(COALESCE(?deathCount, 0) > 0, "Berat", "Sedang") AS ?severity)
    BIND(CONCAT("Sinyal polifarmasi FAERS (", STR(?rolePattern), ", ", STR(?coCount), " laporan serius)") AS ?desc)
  }}
}}
"""


class GraphRAGService:
    """Layanan Chatbot GraphRAG Rekomendasi & Farmakovigilans Obat berbasis Fuseki + Gemini."""

    def __init__(
        self,
        settings: Settings | None = None,
        client_sparql: SparqlClient | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.sparql = client_sparql or sparql_client

    def _has_llm_configured(self) -> bool:
        return bool(
            self.settings.llm_base_url
            or self.settings.gemini_api_key
            or self.settings.ollama_base_url
        )

    def _get_model_sequence(self) -> tuple[str, ...]:
        if self.settings.llm_base_url:
            return (self.settings.llm_model or "deepseek-chat",)
        if self.settings.gemini_api_key:
            return (PRIMARY_MODEL, FALLBACK_MODEL)
        if self.settings.ollama_base_url:
            return (self.settings.ollama_model or "llama3.1",)
        return (PRIMARY_MODEL, FALLBACK_MODEL)

    def _create_llm_client(self) -> AsyncOpenAI:
        if self.settings.llm_base_url:
            return AsyncOpenAI(
                api_key=self.settings.llm_api_key or "local-router",
                base_url=self.settings.llm_base_url,
                timeout=60.0,
            )
        if self.settings.gemini_api_key:
            return AsyncOpenAI(
                api_key=self.settings.gemini_api_key,
                base_url=GOOGLE_AI_STUDIO_BASE_URL,
                timeout=25.0,
            )
        if self.settings.ollama_base_url:
            return AsyncOpenAI(
                api_key="ollama",
                base_url=self.settings.ollama_base_url,
                timeout=60.0,
            )
        return AsyncOpenAI(
            api_key="missing-api-key",
            base_url=GOOGLE_AI_STUDIO_BASE_URL,
            timeout=25.0,
        )

    @staticmethod
    def _clean_llm_output(text: str) -> str:
        """Membersihkan blok <think>...</think> dari model reasoning seperti DeepSeek-R1."""
        cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE)
        cleaned = re.sub(r"<think>.*$", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
        return cleaned.strip()

    @staticmethod
    def _format_rx_label(requires_prescription: bool | None) -> str:
        if requires_prescription is True:
            return "Wajib Resep"
        if requires_prescription is False:
            return "Bebas/Bebas Terbatas"
        return "Status Resep Tidak Diketahui"

    def _format_subgraph_context(
        self,
        rows: list[dict[str, str]],
        safety_warnings_by_uri: dict[str, list[dict[str, str]]] | None = None,
        routine_med_labels: set[str] | None = None,
    ) -> tuple[str, list[ReferencedDrug], list[ReferencedDrug], list[ReferencedDrug]]:
        grouped: dict[str, dict[str, Any]] = {}
        for row in rows:
            uri = row.get("obat", "")
            if not uri:
                continue
            drug_id = _extract_id(uri)
            if uri not in grouped:
                req_rx_raw = (row.get("requiresPrescription") or "").strip().lower()
                req_rx = True if req_rx_raw in ("true", "1") else (False if req_rx_raw in ("false", "0") else None)
                score_val = None
                if row.get("safetyScore"):
                    try:
                        score_val = round(float(row["safetyScore"]), 1)
                    except ValueError:
                        score_val = None
                grouped[uri] = {
                    "uri": uri,
                    "id": drug_id,
                    "name": row.get("label", drug_id),
                    "drug_category": row.get("drugCategory", ""),
                    "requires_prescription": req_rx,
                    "het_price": row.get("hetPrice", ""),
                    "safety_score": score_val,
                    "faers_reports": row.get("faersReports", ""),
                    "faers_fatal": row.get("faersFatal", ""),
                    "brands": set(),
                    "description": row.get("description", ""),
                    "moa_id": row.get("moaId", ""),
                    "ingredients": set(),
                    "adult_dose": row.get("adultDose", ""),
                    "child_dose": row.get("childDose", ""),
                    "max_daily": row.get("maxDailyDose", ""),
                    "route": row.get("route", ""),
                    "indications": set(),
                    "side_effects": set(),
                    "interactions": set(),
                    "similar_drugs": set(),
                    "food_interactions": set(),
                    "moa_labels": set(),
                }
            entry = grouped[uri]

            # Dukung hasil GROUP_CONCAT (||) maupun single-row mock (unit test lama)
            for field_name, concat_key, single_key in [
                ("brands", "brandNames", "brandName"),
                ("ingredients", "ingredients", "ingredientLabel"),
                ("indications", "indications", "indicationLabel"),
                ("side_effects", "sideEffects", "sideEffect"),
                ("side_effects", "secondarySideEffects", "secondarySideEffect"),
                ("interactions", "interactionNotes", "interactionNote"),
                ("similar_drugs", "similarDrugs", "similarDrugLabel"),
                ("food_interactions", "foodInteractions", "foodInter"),
                ("moa_labels", "moaLabels", "moaLabel"),
            ]:
                for raw_val in (row.get(concat_key) or "").split("||"):
                    v = raw_val.strip()
                    if v:
                        entry[field_name].add(v)
                sv = (row.get(single_key) or "").strip()
                if sv:
                    entry[field_name].add(sv)

        referenced: list[ReferencedDrug] = []
        recommended: list[ReferencedDrug] = []
        avoided: list[ReferencedDrug] = []
        warnings_map = safety_warnings_by_uri or {}

        blocks: list[str] = []
        for uri, item in grouped.items():
            ref = ReferencedDrug(
                id=item["id"],
                name=item["name"],
                requires_prescription=item["requires_prescription"],
                safety_score=item["safety_score"],
            )
            referenced.append(ref)

            item_warnings = warnings_map.get(uri, [])
            is_routine_med = bool(
                routine_med_labels
                and (
                    item["name"].strip().lower() in routine_med_labels
                    or any(ing.strip().lower() in routine_med_labels for ing in item["ingredients"])
                )
            )
            if item_warnings:
                reasons = "; ".join(
                    f"[{w['severity']}] dengan {w['curZatLabel']} ({w['source']}): {w['desc']}"
                    for w in item_warnings
                )
                avoided.append(
                    ReferencedDrug(
                        id=item["id"],
                        name=item["name"],
                        reason=reasons,
                        requires_prescription=item["requires_prescription"],
                        safety_score=item["safety_score"],
                    )
                )
            elif not is_routine_med:
                recommended.append(ref)

            safety_line = (
                f"Skor Keamanan Empiris FAERS: {item['safety_score']}/100 "
                f"(Laporan: {item['faers_reports'] or '0'}, Fatal: {item['faers_fatal'] or '0'})"
                if item["safety_score"] is not None
                else "Skor Keamanan Empiris FAERS: -"
            )
            rx_status = (
                "Wajib Resep Dokter (Obat Keras)"
                if item["requires_prescription"] is True
                else ("Tanpa Resep (Obat Bebas / Bebas Terbatas)" if item["requires_prescription"] is False else "-")
            )

            block = [
                f"Obat: {item['name']} (ID: {item['id']})",
                f"Status Resep & Golongan: {rx_status} | {item['drug_category'] or '-'}",
                f"Merek Dagang: {', '.join(sorted(item['brands'])) or '-'}",
                f"Deskripsi: {item['description'] or '-'}",
                f"Mekanisme Kerja (ID): {item['moa_id'] or '-'}",
                f"Zat Aktif: {', '.join(sorted(item['ingredients'])) or '-'}",
                f"Mekanisme Kerja (MoA FDA): {', '.join(sorted(item['moa_labels'])) or '-'}",
                f"Estimasi HET (IDR): {item['het_price'] or '-'}",
                f"Dosis Dewasa: {item['adult_dose'] or '-'}",
                f"Dosis Anak: {item['child_dose'] or '-'}",
                f"Dosis Maksimal Harian: {item['max_daily'] or '-'}",
                f"Rute Pemberian: {item['route'] or '-'}",
                f"Indikasi: {', '.join(sorted(item['indications'])) or '-'}",
                f"Efek Samping: {', '.join(sorted(item['side_effects'])) or '-'}",
                f"Interaksi Obat: {' | '.join(sorted(item['interactions'])) or '-'}",
                f"Interaksi Makanan: {' | '.join(sorted(item['food_interactions'])) or '-'}",
                f"Obat dengan Efek Sama: {', '.join(sorted(item['similar_drugs'])) or '-'}",
                safety_line,
            ]
            if item_warnings:
                block.append(
                    "PERINGATAN KESELAMATAN (HINDARI KOMBINASI DENGAN OBAT RUTIN PENGGUNA): "
                    + " | ".join(f"[{w['severity']}] {w['curZatLabel']} - {w['desc']}" for w in item_warnings)
                )
            blocks.append("\n".join(block))

        # Urutkan rekomendasi: Obat Bebas (OTC) dulu, lalu skor keamanan empiris tertinggi
        recommended.sort(
            key=lambda d: (
                0 if d.requires_prescription is False else (1 if d.requires_prescription is True else 2),
                -(d.safety_score or 0.0),
                d.name,
            )
        )

        return "\n\n---\n\n".join(blocks), referenced, recommended, avoided

    async def _call_gemini_with_fallback(
        self,
        system_prompt: str,
        user_prompt: str,
        history: list[dict[str, str]] | None = None,
    ) -> tuple[str, str]:
        messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
        if history:
            for h in history[-4:]:
                role = h.get("role")
                content = (h.get("content") or "").strip()
                if role in ("user", "assistant") and content:
                    messages.append({"role": role, "content": content[:600]})
        messages.append({"role": "user", "content": user_prompt})

        models = self._get_model_sequence()
        last_model = models[-1]
        llm = self._create_llm_client()
        try:
            for model_name in models:
                try:
                    m_low = model_name.lower()
                    use_stream = m_low.startswith("combo:") or "sol" in m_low
                    kwargs: dict[str, Any] = {
                        "model": model_name,
                        "messages": messages,
                        "temperature": 0.2,
                        "max_tokens": 8192 if use_stream else 1500,
                    }
                    if "deepseek" in m_low:
                        kwargs["extra_body"] = {"thinking": {"type": "disabled"}}
                    elif use_stream:
                        kwargs["extra_body"] = {"reasoning_effort": "low"}
                        kwargs["stream"] = True
                    if use_stream:
                        stream = await llm.chat.completions.create(**kwargs)
                        parts: list[str] = []
                        async for chunk in stream:
                            if not getattr(chunk, "choices", None):
                                continue
                            piece = getattr(chunk.choices[0].delta, "content", None)
                            if piece:
                                parts.append(piece)
                        content = "".join(parts)
                    else:
                        completion = await llm.chat.completions.create(**kwargs)
                        choices = getattr(completion, "choices", None)
                        first_msg = getattr(choices[0], "message", None) if choices else None
                        content = getattr(first_msg, "content", None) or ""
                    cleaned = self._clean_llm_output(content)
                    if not cleaned:
                        if model_name == last_model:
                            raise RuntimeError("Respons LLM kosong setelah pembersihan reasoning.")
                        continue
                    return cleaned, model_name
                except (
                    RateLimitError,
                    APITimeoutError,
                    APIConnectionError,
                    APIStatusError,
                ) as exc:
                    if model_name == last_model:
                        raise RuntimeError(
                            f"Model utama dan fallback gagal merespons: {exc}"
                        ) from exc
        finally:
            close_fn = getattr(llm, "close", None)
            if callable(close_fn):
                res = close_fn()
                if hasattr(res, "__await__"):
                    await res

        raise RuntimeError("Gagal memanggil layanan LLM.")

    async def _try_nl2sparql_pipeline(
        self,
        question: str,
        history: list[dict[str, str]] | None = None,
    ) -> tuple[GraphRAGResult | None, str]:
        """Pipeline NL2SPARQL 4-langkah dengan Guard prepareQuery & sumber IRI oleh kode (Pertemuan 13)."""
        layer = load_semantic_layer()
        nl_prompt = build_nl2sparql_prompt(question, layer.summary_text)
        try:
            raw_sparql, _ = await self._call_gemini_with_fallback(
                system_prompt="Anda menghasilkan HANYA query SPARQL 1.1 SELECT yang valid dan aman.",
                user_prompt=nl_prompt,
                history=None,
            )
        except RuntimeError as exc:
            return None, f"llm_generation_error: {exc}"

        cleaned_sparql = strip_sparql_fences(raw_sparql)
        ok, reason = validate_sparql_guard(cleaned_sparql, kosakata=layer.kosakata, max_limit=50)
        if not ok:
            return None, f"rejected_fallback: {reason}"

        try:
            rows = await self.sparql.select(cleaned_sparql)
        except FusekiError as exc:
            return None, f"fuseki_error_fallback: {exc}"

        # Pertemuan 13 Slide 28: hasil graf kosong TIDAK boleh dikirim ke LLM (anti halusinasi)
        if not rows:
            return (
                GraphRAGResult(
                    answer=(
                        "Maaf, tidak ditemukan data obat yang memenuhi kriteria analitik Anda "
                        "dalam basis data semantik MediFinder saat ini.\n\n"
                        f"{MEDICAL_DISCLAIMER}"
                    ),
                    referenced_drugs=[],
                    sparql_query_used=cleaned_sparql,
                    model_used="none",
                    intent_detected="analytical_nl2sparql",
                    source_iris=[],
                    retrieval_mode="nl2sparql_guarded",
                    guard_status="passed_empty_result",
                ),
                "passed_empty_result",
            )

        # Sumber IRI ditempelkan langsung oleh KODE Python (bukan dikarang LLM, Pertemuan 13 Slide 34)
        source_iris: list[str] = []
        referenced_drugs: list[ReferencedDrug] = []
        seen_drug_ids: set[str] = set()
        for row in rows[:25]:
            for val in row.values():
                if val.startswith("http://") or val.startswith("https://"):
                    if val not in source_iris:
                        source_iris.append(val)
            drug_uri = row.get("obat") or row.get("drug") or ""
            if drug_uri.startswith("http://medifinder.org/resource/obat/"):
                did = _extract_id(drug_uri)
                if did and did not in seen_drug_ids and not did.startswith(("zat_", "kelas_", "penyakit_")):
                    seen_drug_ids.add(did)
                    referenced_drugs.append(
                        ReferencedDrug(
                            id=did,
                            name=row.get("label") or row.get("name") or did,
                        )
                    )

        rows_json = json.dumps(rows[:25], ensure_ascii=False, indent=2)
        synth_system = (
            "Anda adalah asisten analitik farmasi MediFinder. "
            "Susun jawaban ringkas dalam Bahasa Indonesia HANYA berdasarkan tabel hasil query SPARQL di bawah ini. "
            "DILARANG mengarang angka, harga, atau nama obat yang tidak tercantum pada hasil query. "
            "DILARANG menggunakan emoji. "
            f"Selalu akhiri jawaban dengan kalimat disclaimer berikut persis: '{MEDICAL_DISCLAIMER}'"
        )
        synth_user = (
            f"Hasil Query SPARQL ({len(rows)} baris):\n{rows_json}\n\n"
            f"Pertanyaan Pengguna: {question}"
        )
        try:
            answer, model_used = await self._call_gemini_with_fallback(
                system_prompt=synth_system,
                user_prompt=synth_user,
                history=history,
            )
        except RuntimeError:
            preview_lines = [
                "- " + ", ".join(f"{k}: {v}" for k, v in row.items() if v)
                for row in rows[:10]
            ]
            answer = (
                f"Ditemukan {len(rows)} baris hasil query SPARQL di Knowledge Graph MediFinder:\n"
                + "\n".join(preview_lines)
            )
            model_used = "none (synthesis_fallback)"
        if MEDICAL_DISCLAIMER not in answer:
            answer = f"{answer}\n\n{MEDICAL_DISCLAIMER}"

        return (
            GraphRAGResult(
                answer=answer,
                referenced_drugs=referenced_drugs,
                sparql_query_used=cleaned_sparql,
                model_used=model_used,
                intent_detected="analytical_nl2sparql",
                source_iris=source_iris[:20],
                retrieval_mode="nl2sparql_guarded",
                guard_status="passed",
            ),
            "passed",
        )

    async def answer_question(
        self,
        question: str,
        history: list[dict[str, str]] | None = None,
    ) -> GraphRAGResult:
        """Menjalankan Dual-Engine GraphRAG + NL2SPARQL Guarded (Pertemuan 13)."""
        signals = detect_query_signals(question)
        intent = signals["intent"]
        entities = signals["entities"]
        age_group = signals["age_group"]
        sex = signals["sex"]

        retrieval_mode = "hybrid_graphrag"
        guard_status = "deterministic_template"

        if not entities:
            return GraphRAGResult(
                answer=(
                    "Mohon masukkan nama obat, gejala, atau pertanyaan klinis yang lebih spesifik.\n\n"
                    f"{MEDICAL_DISCLAIMER}"
                ),
                referenced_drugs=[],
                sparql_query_used="",
                model_used="none",
                intent_detected=intent,
                source_iris=[],
                retrieval_mode=retrieval_mode,
                guard_status=f"{guard_status}:empty_input",
            )

        # Engine 1: NL2SPARQL dengan Guard (prepareQuery + KOSAKATA) untuk pertanyaan analitik
        if intent == "analytical_nl2sparql" and self._has_llm_configured():
            nl_result, status = await self._try_nl2sparql_pipeline(question, history=history)
            if nl_result is not None:
                return nl_result
            retrieval_mode = "hybrid_graphrag_fallback"
            guard_status = status

        # Engine 2: Hybrid GraphRAG deterministik (rekomendasi, cek interaksi, demografi, farmakovigilans)
        sparql_query = build_subgraph_sparql_query(entities)
        extra_context_blocks: list[str] = []
        referenced_drugs: list[ReferencedDrug] = []
        recommended_drugs: list[ReferencedDrug] = []
        avoided_drugs: list[ReferencedDrug] = []
        source_iris: list[str] = []

        if intent == "reaction_lookup":
            sparql_query = build_reaction_lookup_query(entities)
            try:
                rxn_rows = await self.sparql.select(sparql_query)
            except FusekiError:
                rxn_rows = []
            seen_u: set[str] = set()
            for r in rxn_rows:
                u = r.get("obat", "")
                if not u:
                    continue
                if u not in seen_u:
                    seen_u.add(u)
                    source_iris.append(u)
                    referenced_drugs.append(
                        ReferencedDrug(id=_extract_id(u), name=r.get("label", _extract_id(u)))
                    )
                extra_context_blocks.append(
                    f"- Obat: {r.get('label')} | Reaksi MedDRA: {r.get('effLabel')} "
                    f"({r.get('effAltLabel') or '-'}) | Laporan FAERS: {r.get('reportCount')} "
                    f"(Serius: {r.get('seriousCount') or '0'}, Fatal: {r.get('deathCount') or '0'})"
                )
            context_text = (
                "Daftar Obat Pemicu Efek Samping Berdasarkan OpenFDA FAERS (MedDRA):\n"
                + "\n".join(extra_context_blocks)
                if extra_context_blocks
                else ""
            )

        elif intent == "demographic_safety":
            sparql_query = build_demographic_query(entities, age_group=age_group, sex=sex)
            try:
                demo_rows = await self.sparql.select(sparql_query)
            except FusekiError:
                demo_rows = []
            seen_u = set()
            for r in demo_rows:
                u = r.get("obat", "")
                if not u:
                    continue
                if u not in seen_u:
                    seen_u.add(u)
                    source_iris.append(u)
                    referenced_drugs.append(
                        ReferencedDrug(id=_extract_id(u), name=r.get("label", _extract_id(u)))
                    )
                strata = r.get("ageGroup") or r.get("sexVal") or "-"
                extra_context_blocks.append(
                    f"- Obat: {r.get('label')} | Strata Pasien: {strata} (Total Strata: {r.get('strataTotal') or '-'}) "
                    f"| Reaksi MedDRA: {r.get('effLabel')} ({r.get('effAltLabel') or '-'}) "
                    f"| Jumlah Laporan: {r.get('reportCount')} (Serius: {r.get('seriousCount') or '0'})"
                )
            context_text = (
                "Profil Efek Samping Demografis Pasien (OpenFDA FAERS):\n"
                + "\n".join(extra_context_blocks)
                if extra_context_blocks
                else ""
            )

        else:
            try:
                rows = await self.sparql.select(sparql_query)
            except FusekiError:
                rows = []

            # Safety Check Interaksi: jalankan untuk rekomendasi dengan obat rutin maupun pertanyaan interaksi eksplisit
            safety_warnings: dict[str, list[dict[str, str]]] = {}
            routine_med_labels: set[str] = set()
            candidate_uris = list(dict.fromkeys(r.get("obat", "") for r in rows if r.get("obat")))
            source_iris = list(candidate_uris)
            should_check_safety = (
                intent in ("recommend_drug", "interaction_check")
                and len(candidate_uris) >= 1
                and len(entities) >= 2
            )
            if should_check_safety:
                safety_q = build_interaction_safety_query(candidate_uris, entities)
                try:
                    warn_rows = await self.sparql.select(safety_q) if safety_q else []
                except FusekiError:
                    warn_rows = []
                for wr in warn_rows:
                    c_uri = wr.get("candObat", "")
                    cur_zat = (wr.get("curZatLabel") or "").strip()
                    if cur_zat and intent == "recommend_drug":
                        routine_med_labels.add(cur_zat.lower())
                    if c_uri and wr.get("desc"):
                        safety_warnings.setdefault(c_uri, []).append(
                            {
                                "curZatLabel": cur_zat,
                                "severity": wr.get("severity", "Sedang"),
                                "desc": wr.get("desc", ""),
                                "source": wr.get("source", "MediFinder KG"),
                            }
                        )

            context_text, referenced_drugs, recommended_drugs, avoided_drugs = (
                self._format_subgraph_context(
                    rows,
                    safety_warnings_by_uri=safety_warnings,
                    routine_med_labels=routine_med_labels if intent == "recommend_drug" else None,
                )
            )

        # Pertemuan 13: jika subgraf kosong, JANGAN kirim ke LLM (anti halusinasi)
        if not context_text:
            return GraphRAGResult(
                answer=(
                    "Maaf, informasi mengenai obat, keluhan, atau profil keamanan yang Anda tanyakan "
                    "belum tersedia dalam basis data semantik MediFinder saat ini.\n\n"
                    f"{MEDICAL_DISCLAIMER}"
                ),
                referenced_drugs=[],
                sparql_query_used=sparql_query,
                model_used="none",
                intent_detected=intent,
                source_iris=[],
                retrieval_mode=retrieval_mode,
                guard_status=f"{guard_status}:empty_result",
            )

        if not self._has_llm_configured():
            drug_names = ", ".join(d.name for d in referenced_drugs[:8])
            summary_parts = [f"Ditemukan data relevan pada graf pengetahuan MediFinder untuk: {drug_names}."]
            if recommended_drugs:
                summary_parts.append(
                    "Opsi kandidat: "
                    + ", ".join(
                        f"{d.name} ({self._format_rx_label(d.requires_prescription)})"
                        for d in recommended_drugs[:4]
                    )
                    + "."
                )
            if avoided_drugs:
                summary_parts.append(
                    "Peringatan interaksi (hindari kombinasi): "
                    + "; ".join(f"{d.name} ({d.reason})" for d in avoided_drugs[:4])
                    + "."
                )
            summary_parts.append(
                "LLM belum dikonfigurasi (atur LLM_BASE_URL + LLM_MODEL untuk router lokal, GEMINI_API_KEY, atau OLLAMA_BASE_URL pada file .env) untuk menyusun ringkasan naratif lengkap."
            )
            return GraphRAGResult(
                answer="\n\n".join(summary_parts) + f"\n\n{MEDICAL_DISCLAIMER}",
                referenced_drugs=referenced_drugs,
                sparql_query_used=sparql_query,
                model_used="none",
                intent_detected=intent,
                recommended_drugs=recommended_drugs,
                avoided_drugs=avoided_drugs,
                source_iris=source_iris,
                retrieval_mode="hybrid_graphrag_no_llm",
                guard_status=guard_status,
            )

        system_prompt = (
            "Anda adalah asisten informasi klinis dan farmakovigilans MediFinder (DrugBank Indonesia). "
            "Jawab pertanyaan pengguna HANYA berdasarkan fakta subgraf RDF di bawah ini. "
            "DILARANG mengarang obat, dosis, harga, atau interaksi di luar subgraf. "
            "Saat menyarankan obat untuk suatu keluhan: "
            "1) Prioritaskan obat berstatus Tanpa Resep (Obat Bebas / Bebas Terbatas) dari katalog Indonesia untuk swamedikasi dan nyatakan tegas jika suatu opsi adalah Obat Keras (Wajib Resep Dokter). "
            "2) Jika ada bagian 'PERINGATAN KESELAMATAN (HINDARI KOMBINASI)', sebutkan secara eksplisit obat tersebut harus dihindari beserta tingkat keparahan dan alasan interaksinya. "
            "3) Sertakan dosis ringkas, estimasi HET, atau skor keamanan empiris FAERS jika relevan dan tersedia pada subgraf. "
            "DILARANG menggunakan emoji. Gunakan bahasa Indonesia yang ringkas, terstruktur, dan objektif. "
            f"Selalu akhiri jawaban dengan kalimat disclaimer berikut persis: '{MEDICAL_DISCLAIMER}'"
        )
        user_prompt = (
            f"Fakta Subgraf RDF (Intent: {intent}):\n{context_text}\n\n"
            f"Pertanyaan Pengguna: {question}"
        )

        raw_answer: str
        model_used: str
        try:
            raw_answer, model_used = await self._call_gemini_with_fallback(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                history=history,
            )
        except RuntimeError as exc:
            err_msg = str(exc)
            if any(k in err_msg.lower() for k in ("kuota", "saldo", "429", "rate limit", "insufficient")):
                drug_names = ", ".join(d.name for d in referenced_drugs[:8])
                fallback_parts = [
                    f"Ditemukan data relevan pada graf pengetahuan MediFinder untuk: {drug_names}."
                ]
                if recommended_drugs:
                    fallback_parts.append(
                        "Opsi kandidat: "
                        + ", ".join(
                            f"{d.name} ({self._format_rx_label(d.requires_prescription)})"
                            for d in recommended_drugs[:4]
                        )
                        + "."
                    )
                if avoided_drugs:
                    fallback_parts.append(
                        "Peringatan interaksi (hindari kombinasi): "
                        + "; ".join(f"{d.name} ({d.reason})" for d in avoided_drugs[:4])
                        + "."
                    )
                fallback_parts.append(
                    "Ringkasan naratif LLM tidak dapat dibuat karena kuota API key router sedang habis; data klinis & sumber IRI di atas diambil langsung secara deterministik dari Knowledge Graph."
                )
                return GraphRAGResult(
                    answer="\n\n".join(fallback_parts) + f"\n\n{MEDICAL_DISCLAIMER}",
                    referenced_drugs=referenced_drugs,
                    sparql_query_used=sparql_query,
                    model_used="none (quota_fallback)",
                    intent_detected=intent,
                    recommended_drugs=recommended_drugs,
                    avoided_drugs=avoided_drugs,
                    source_iris=source_iris,
                    retrieval_mode="hybrid_graphrag_quota_fallback",
                    guard_status=guard_status,
                )
            raise

        if MEDICAL_DISCLAIMER not in raw_answer:
            raw_answer = f"{raw_answer}\n\n{MEDICAL_DISCLAIMER}"

        return GraphRAGResult(
            answer=raw_answer,
            referenced_drugs=referenced_drugs,
            sparql_query_used=sparql_query,
            model_used=model_used,
            intent_detected=intent,
            recommended_drugs=recommended_drugs,
            avoided_drugs=avoided_drugs,
            source_iris=source_iris,
            retrieval_mode=retrieval_mode,
            guard_status=guard_status,
        )


graphrag_service = GraphRAGService()
