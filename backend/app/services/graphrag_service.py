from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

import httpx
from openai import (
    APIConnectionError,
    APIError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    RateLimitError,
)

from app.core.config import Settings, get_settings
from app.services.chatbot_prompts import (
    MEDICAL_DISCLAIMER,
    PLAIN_TEXT_STYLE_RULES,
    build_pharmacist_system_prompt,
)
from app.services.nl2sparql_guard import (
    build_nl2sparql_prompt,
    load_semantic_layer,
    resolve_project_file,
    strip_sparql_fences,
    validate_sparql_guard,
)
from app.services.sparql_client import FusekiError, SparqlClient, sparql_client

GOOGLE_AI_STUDIO_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
PRIMARY_MODEL = "gemini-2.5-flash"
FALLBACK_MODEL = "gemini-2.5-flash-lite"


@lru_cache(maxsize=1)
def load_clinical_knowledge() -> dict[str, Any]:
    """Memuat basis pengetahuan farmasi klinis (red-flags, topik edukasi, sinonim/typo awam)."""
    path = resolve_project_file("app/data/clinical_knowledge.json") or resolve_project_file(
        "backend/app/data/clinical_knowledge.json"
    )
    if path is None or not path.exists():
        return {"red_flags": [], "clinical_topics": [], "lay_synonyms_and_typos": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"red_flags": [], "clinical_topics": [], "lay_synonyms_and_typos": {}}
    except (OSError, json.JSONDecodeError):
        return {"red_flags": [], "clinical_topics": [], "lay_synonyms_and_typos": {}}

_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001F5FF"
    "\U0001F600-\U0001F64F"
    "\U0001F680-\U0001F6FF"
    "\U0001F700-\U0001F77F"
    "\U0001F780-\U0001F7FF"
    "\U0001F800-\U0001F8FF"
    "\U0001F900-\U0001F9FF"
    "\U0001FA00-\U0001FAFF"
    "\U00002600-\U000026FF"
    "\U00002700-\U000027BF"
    "\uFE0F"
    "]+",
    flags=re.UNICODE,
)

_TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$")
_HR_RE = re.compile(r"^\s*(?:[-*_]\s*){3,}$")


def _clean_inline_markdown(text: str) -> str:
    """Menghapus seluruh penanda Markdown inline menjadi teks biasa."""
    s = text
    # Gambar & tautan Markdown: ![alt](url) -> alt, [label](url) -> label
    s = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    # Inline code
    s = re.sub(r"`([^`]+)`", r"\1", s)
    s = s.replace("`", "")
    # Bold + italic, bold, strikethrough
    s = re.sub(r"\*\*\*([^\n*]+?)\*\*\*", r"\1", s)
    s = re.sub(r"___([^\n_]+?)___", r"\1", s)
    s = re.sub(r"\*\*([^\n*]+?)\*\*", r"\1", s)
    s = re.sub(r"__([^\n_]+?)__", r"\1", s)
    s = re.sub(r"~~([^\n~]+?)~~", r"\1", s)
    # Italic *text* dan _text_ (aman terhadap underscore dalam ID/kata seperti obat_schema)
    s = re.sub(r"(?<!\*)\*(?!\s)([^\n*]+?)(?<!\s)\*(?!\*)", r"\1", s)
    s = re.sub(r"(?<!\w)_(?!\s)([^\n_]+?)(?<!\s)_(?!\w)", r"\1", s)
    # Sisa penanda bold yang tidak berpasangan
    s = s.replace("**", "").replace("__", "")
    # Unescape karakter Markdown yang di-escape dengan backslash
    s = re.sub(r"\\([*_#`~\[\]|>])", r"\1", s)
    return s


def _split_markdown_table_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


def _convert_markdown_tables(lines: list[str]) -> list[str]:
    """Mengubah blok tabel Markdown menjadi baris daftar teks biasa yang rapi."""
    out: list[str] = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        if i + 1 < n and "|" in line and _TABLE_SEP_RE.match(lines[i + 1]):
            headers = [_clean_inline_markdown(h).strip() for h in _split_markdown_table_row(line)]
            i += 2
            while i < n and "|" in lines[i] and lines[i].strip():
                if _TABLE_SEP_RE.match(lines[i]):
                    i += 1
                    continue
                cells = [_clean_inline_markdown(c).strip() for c in _split_markdown_table_row(lines[i])]
                if not any(cells):
                    i += 1
                    continue
                row_headers = list(headers)
                row_cells = list(cells)
                prefix = "- "
                if (
                    len(row_cells) >= 2
                    and row_headers
                    and row_headers[0].lower() in ("no", "no.", "#", "nomor")
                    and row_cells[0].rstrip(".").isdigit()
                ):
                    prefix = f"{row_cells[0].rstrip('.')}. "
                    row_headers = row_headers[1:]
                    row_cells = row_cells[1:]

                primary = row_cells[0] if row_cells else ""
                details: list[str] = []
                for idx in range(1, len(row_cells)):
                    val = row_cells[idx]
                    if not val or val == "-":
                        continue
                    hdr = row_headers[idx] if idx < len(row_headers) else ""
                    if hdr:
                        details.append(f"{hdr}: {val}")
                    else:
                        details.append(val)

                if primary and details:
                    out.append(f"{prefix}{primary}: {'; '.join(details)}")
                elif primary:
                    out.append(f"{prefix}{primary}")
                elif details:
                    out.append(f"{prefix}{'; '.join(details)}")
                i += 1
            continue

        if _TABLE_SEP_RE.match(line):
            i += 1
            continue

        out.append(line)
        i += 1
    return out


def format_plain_text(text: str) -> str:
    """Membersihkan reasoning tags, seluruh sintaks Markdown, dan emoji menjadi teks biasa."""
    if not text:
        return ""
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"<think>.*$", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not cleaned:
        return ""

    # Hapus prefiks nama bot yang kadang ditambahkan router/model
    cleaned = re.sub(
        r"^(?:MediFinder|Asisten(?:\s+Obat)?(?:\s+MediFinder)?)\s*:\s*",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )

    # Buka fenced code blocks (```lang ... ```) agar hanya isi teksnya yang tersisa
    raw_lines = [ln for ln in cleaned.split("\n") if not re.match(r"^\s*```", ln)]
    table_converted = _convert_markdown_tables(raw_lines)

    plain_lines: list[str] = []
    for line in table_converted:
        if _HR_RE.match(line):
            plain_lines.append("")
            continue
        # Hapus penanda blockquote (> )
        ln = re.sub(r"^\s*(?:>\s*)+", "", line)
        # Hapus penanda heading ATX (# .. ######)
        ln = re.sub(r"^\s{0,3}#{1,6}\s+", "", ln)
        ln = re.sub(r"\s+#+\s*$", "", ln)
        # Normalkan penanda daftar tak bernomor (*, +, •) menjadi tanda hubung sederhana (- )
        bullet_match = re.match(r"^(\s*)[*+•]\s+(.*)$", ln)
        if bullet_match:
            indent = "  " if len(bullet_match.group(1)) >= 2 else ""
            ln = f"{indent}- {bullet_match.group(2)}"
        else:
            dash_match = re.match(r"^(\s*)-\s+(.*)$", ln)
            if dash_match:
                indent = "  " if len(dash_match.group(1)) >= 2 else ""
                ln = f"{indent}- {dash_match.group(2)}"
        ln = _clean_inline_markdown(ln)
        ln = _EMOJI_RE.sub("", ln)
        # Bersihkan spasi berlebih di akhir baris
        ln = ln.rstrip()
        plain_lines.append(ln)

    result = "\n".join(plain_lines)
    # Rapikan baris kosong berlebihan
    result = re.sub(r"\n{3,}", "\n\n", result)
    return result.strip()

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
    "bolehkah", "bersamaan", "bareng", "dicampur", "digabung", "bedanya", "perbedaan",
    "bandingkan", "perbandingan", "manakah", "mengapa", "sebaiknya", "haruskah",
    "wajibkah", "minumnya", "efeknya", "dosisnya", "harganya", "interaksinya",
    "hanya", "saja", "aja", "dong", "nih", "sih", "kok", "yah", "ya", "apaan",
    "gimana", "gmn", "yg", "gak", "ga", "nggak", "ngga", "bgt", "banget",
    "tadi", "sebelumnya", "dibanding", "dibandingkan", "lebih", "hamil", "menyusui",
    "ibu", "kalau", "bila", "saat", "setelah", "sebelum", "lupa", "makan",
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


def _match_red_flags(question: str) -> list[dict[str, str]]:
    low = question.lower()
    knowledge = load_clinical_knowledge()
    hits: list[dict[str, str]] = []
    for rf in knowledge.get("red_flags") or []:
        for pat in rf.get("patterns") or []:
            try:
                if re.search(pat, low):
                    hits.append(rf)
                    break
            except re.error:
                continue
    return hits


def _match_clinical_topics(question: str) -> list[dict[str, Any]]:
    low = question.lower()
    knowledge = load_clinical_knowledge()
    scored: list[tuple[int, dict[str, Any]]] = []
    for topic in knowledge.get("clinical_topics") or []:
        kws = topic.get("keywords") or []
        hits = sum(1 for kw in kws if kw.lower() in low)
        if hits > 0:
            scored.append((hits, topic))
    scored.sort(key=lambda x: -x[0])
    return [t for _, t in scored[:3]]


def _normalize_lay_terms(text: str) -> str:
    low = text.lower()
    knowledge = load_clinical_knowledge()
    synonyms: dict[str, str] = knowledge.get("lay_synonyms_and_typos") or {}
    # Ganti multi-kata atau token typo awam menjadi istilah kanonis (tanpa merusak kata yang sudah benar)
    for raw_term in sorted(synonyms.keys(), key=len, reverse=True):
        canon = synonyms[raw_term]
        if raw_term == canon:
            continue
        pattern = rf"\b{re.escape(raw_term)}\b"
        if re.search(pattern, low):
            low = re.sub(pattern, canon, low)
    return low


def extract_candidate_entities(question: str) -> list[str]:
    """Mengekstrak frasa klinis (termasuk skos:altLabel dari obat_schema.owl & sinonim awam) dan entitas obat/penyakit/gejala."""
    low = _normalize_lay_terms(question)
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


def _resolve_entities_with_history(
    question: str,
    entities: list[str],
    history: list[dict[str, str]] | None,
) -> list[str]:
    """Menarik entitas obat dari giliran percakapan sebelumnya jika pertanyaan memakai rujukan ('obat itu', 'dosisnya', dll.)."""
    if not history:
        return entities
    low = question.lower()
    has_anaphora = bool(
        re.search(
            r"\b(obat\s+itu|obat\s+tersebut|yang\s+tadi|sebelumnya|sampingnya|dosisnya|interaksinya|harganya|minumnya|keduanya|masing-masing)\b",
            low,
        )
    )
    # Cek apakah pertanyaan sekarang sangat pendek / tidak menyebut nama obat yang eksplisit
    meaningful = [e for e in entities if e.lower() not in STOPWORDS_ID and len(e) >= 4 and " " not in e]
    if not has_anaphora and len(meaningful) >= 1:
        return entities

    inherited: list[str] = []
    for item in reversed(history[-4:]):
        content = str(item.get("content") or "").strip()
        if not content:
            continue
        hist_entities = extract_candidate_entities(content)
        for ent in hist_entities:
            ent_l = ent.lower()
            if ent_l not in STOPWORDS_ID and ent_l not in {e.lower() for e in entities} and ent_l not in inherited:
                if len(ent_l) >= 4:
                    inherited.append(ent)
        if len(inherited) >= 2:
            break

    if not inherited:
        return entities
    merged = list(dict.fromkeys(inherited[:2] + [e for e in entities if e.lower() not in STOPWORDS_ID]))
    return merged[:6] if merged else entities


def detect_query_signals(question: str) -> dict[str, Any]:
    """Deteksi intent klinis (emergency, interaksi, perbandingan, populasi khusus, edukasi, NL2SPARQL), demografi, & entitas."""
    low = question.lower()
    red_flag_hits = _match_red_flags(question)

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
    is_demographic = bool(
        (
            age_group in ("lansia", "anak")
            or sex is not None
            or re.search(r"\b(pada|kelompok|pasien)\s+dewasa\b", low)
        )
        and any(w in low for w in ("efek samping", "risiko", "reaksi", "keamanan"))
    )
    is_analytical = bool(
        re.search(
            r"(harga|het|termurah|termahal|di bawah\s*rp|kurang dari\s*rp|<\s*rp|berapa jumlah|berapa banyak|daftar semua|ranking|peringkat|paling aman|teraman|terbanyak|grup terapi|kelas terapi|tanpa resep.*(di bawah|kurang|termurah))",
            low,
        )
    )
    is_recommendation = bool(
        re.search(r"(sarankan|rekomendasi|obat apa yang|obat untuk|cocok untuk|aman untuk|saya mengalami|saya sedang)", low)
    )
    is_interaction_check = bool(
        not is_recommendation
        and re.search(
            r"\b(interaksi|dicampur|bersamaan|bareng|digabung|kombinasi|bolehkah.*minum.*dengan|aman.*minum.*(dengan|bersama|bareng))\b",
            low,
        )
    )
    is_compare = bool(
        not is_analytical
        and re.search(r"\b(bedanya|perbedaan|bandingkan|perbandingan|lebih baik|lebih aman|mana yang lebih|vs\.?)\b", low)
    )
    is_special_pop = bool(
        re.search(
            r"\b(hamil|ibu hamil|kehamilan|menyusui|ibu menyusui|asi|gagal ginjal|gangguan ginjal|gangguan hati|fungsi hati|sirosis)\b",
            low,
        )
    )
    clinical_topics = _match_clinical_topics(question)
    is_clinical_edu = bool(
        clinical_topics
        and re.search(
            r"\b(kenapa|mengapa|arti logo|lingkaran|generik.*paten|bedanya.*generik|sebelum atau sesudah makan|lupa minum|cara simpan|apa itu faers|habiskan antibiotik|dihabiskan)\b",
            low,
        )
    )

    if red_flag_hits:
        intent = "emergency_triage"
    elif is_demographic:
        intent = "demographic_safety"
    elif is_reaction_lookup:
        intent = "reaction_lookup"
    elif is_analytical:
        intent = "analytical_nl2sparql"
    elif is_interaction_check:
        intent = "interaction_check"
    elif is_compare:
        intent = "compare_drugs"
    elif is_special_pop:
        intent = "special_population"
    elif is_recommendation:
        intent = "recommend_drug"
    elif is_clinical_edu:
        intent = "clinical_education"
    else:
        intent = "drug_info"

    return {
        "intent": intent,
        "age_group": age_group,
        "sex": sex,
        "entities": extract_candidate_entities(question),
        "red_flags": red_flag_hits,
        "clinical_topics": clinical_topics,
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
  ?adultDose ?childDose ?maxDailyDose ?route ?dosageForm ?halfLife ?bioavail
  ?safetyScore ?faersReports ?faersFatal
  (GROUP_CONCAT(DISTINCT STR(?brandName); SEPARATOR="||") AS ?brandNames)
  (GROUP_CONCAT(DISTINCT STR(?ingredientLabel); SEPARATOR="||") AS ?ingredients)
  (GROUP_CONCAT(DISTINCT STR(?indicationLabel); SEPARATOR="||") AS ?indications)
  (GROUP_CONCAT(DISTINCT STR(?sideEffect); SEPARATOR="||") AS ?sideEffects)
  (GROUP_CONCAT(DISTINCT STR(?secondarySideEffect); SEPARATOR="||") AS ?secondarySideEffects)
  (GROUP_CONCAT(DISTINCT STR(?interactionNote); SEPARATOR="||") AS ?interactionNotes)
  (GROUP_CONCAT(DISTINCT STR(?similarDrugLabel); SEPARATOR="||") AS ?similarDrugs)
  (GROUP_CONCAT(DISTINCT STR(?foodInter); SEPARATOR="||") AS ?foodInteractions)
  (GROUP_CONCAT(DISTINCT STR(?moaLabel); SEPARATOR="||") AS ?moaLabels)
  (GROUP_CONCAT(DISTINCT STR(?therapeuticClassLabel); SEPARATOR="||") AS ?therapeuticClasses)
  (GROUP_CONCAT(DISTINCT STR(?atcCode); SEPARATOR="||") AS ?atcCodes)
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
    ORDER BY IF(STR(?catalogSource) = "IONI-ID", 0, IF(STR(?catalogSource) = "FDA-SPL-ID", 1, 2)) DESC(COALESCE(?safetyScore, 0)) ?label
    LIMIT 12
  }}
  OPTIONAL {{ ?obat obat:namaDagang ?brandName . }}
  OPTIONAL {{ ?obat schema:description ?description . }}
  OPTIONAL {{ ?obat obat:mekanismeKerjaID ?moaId . }}
  OPTIONAL {{ ?obat obat:golonganObat ?drugCategory . }}
  OPTIONAL {{ ?obat obat:wajibResep ?requiresPrescription . }}
  OPTIONAL {{ ?obat obat:hargaHET ?hetPrice . }}
  OPTIONAL {{ ?obat obat:bentukSediaan ?dosageForm . }}
  OPTIONAL {{ ?obat obat:waktuParuhEliminasi ?halfLife . }}
  OPTIONAL {{ ?obat obat:bioavailabilitas ?bioavail . }}
  OPTIONAL {{ ?obat obat:kodeATC ?atcCode . }}
  OPTIONAL {{
    ?obat obat:termasukKelasTerapi ?kelasNode .
    OPTIONAL {{ ?kelasNode rdfs:label ?therapeuticClassLabel . }}
  }}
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
  ?adultDose ?childDose ?maxDailyDose ?route ?dosageForm ?halfLife ?bioavail
  ?safetyScore ?faersReports ?faersFatal
ORDER BY IF(STR(?catalogSource) = "IONI-ID", 0, 1) DESC(COALESCE(?safetyScore, 0)) ?label
"""


def build_reaction_lookup_query(entities: list[str]) -> str:
    """Query terbalik FAERS + MedDRA untuk menemukan obat pemicu suatu efek samping."""
    if not entities:
        filters = "false"
    else:
        filters = " || ".join(
            f'(CONTAINS(LCASE(STR(?effLabel)), LCASE("{_escape_sparql_literal(t)}")) || '
            f'(BOUND(?effAltLabel) && CONTAINS(LCASE(STR(?effAltLabel)), LCASE("{_escape_sparql_literal(t)}"))))'
            for t in entities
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
    if not entities:
        drug_filter = "false"
    else:
        drug_filter = " || ".join(
            f'CONTAINS(LCASE(STR(?label)), LCASE("{_escape_sparql_literal(t)}"))'
            for t in entities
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
    """Mengecek apakah obat kandidat berinteraksi (IONI/FDA Label atau Polifarmasi FAERS) dengan obat yang sedang diminum."""
    cand_values = " ".join(f"<{u}>" for u in candidate_uris[:15])
    med_filter = " || ".join(
        f'CONTAINS(LCASE(STR(?curZatLabel)), LCASE("{_escape_sparql_literal(m)}"))'
        for m in current_med_terms[:5]
    )
    return f"""{SPARQL_PREFIXES}
SELECT DISTINCT ?candObat ?candLabel ?curZatLabel ?kind ?severity ?desc ?source
WHERE {{
  VALUES ?candObat {{ {cand_values} }}
  ?candObat rdfs:label ?candLabel ;
            obat:mengandungZatAktif ?candZat .
  ?curZat a obat:ZatAktif ;
          rdfs:label ?curZatLabel .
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


def build_pairwise_interaction_query(candidate_uris: list[str]) -> str:
    """Mengecek interaksi langsung antar-kandidat obat (saat user bertanya kombinasi atau perbandingan obat)."""
    cand_values = " ".join(f"<{u}>" for u in candidate_uris[:10])
    return f"""{SPARQL_PREFIXES}
SELECT DISTINCT ?candObat ?candLabel ?curZatLabel ?kind ?severity ?desc ?source
WHERE {{
  VALUES ?candObat {{ {cand_values} }}
  VALUES ?otherObat {{ {cand_values} }}
  FILTER(?candObat != ?otherObat)
  ?candObat rdfs:label ?candLabel ;
            obat:mengandungZatAktif ?candZat .
  ?otherObat rdfs:label ?curZatLabel ;
             obat:mengandungZatAktif ?curZat .
  FILTER(?candZat != ?curZat)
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
                timeout=45.0,
                max_retries=0,
            )
        if self.settings.gemini_api_key:
            return AsyncOpenAI(
                api_key=self.settings.gemini_api_key,
                base_url=GOOGLE_AI_STUDIO_BASE_URL,
                timeout=25.0,
                max_retries=0,
            )
        if self.settings.ollama_base_url:
            return AsyncOpenAI(
                api_key="ollama",
                base_url=self.settings.ollama_base_url,
                timeout=50.0,
                max_retries=0,
            )
        return AsyncOpenAI(
            api_key="missing-api-key",
            base_url=GOOGLE_AI_STUDIO_BASE_URL,
            timeout=25.0,
            max_retries=0,
        )

    @staticmethod
    def _clean_llm_output(text: str) -> str:
        """Membersihkan blok <think>...</think> dari model reasoning seperti DeepSeek-R1."""
        cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE)
        cleaned = re.sub(r"<think>.*$", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
        return cleaned.strip()

    @staticmethod
    def _format_plain_text(text: str) -> str:
        """Memastikan output jawaban akhir berupa teks biasa bebas Markdown dan emoji."""
        return format_plain_text(text)

    @staticmethod
    def _is_quota_or_rate_limit_error(exc: Exception) -> bool:
        if isinstance(exc, RateLimitError):
            return True
        if isinstance(exc, APIStatusError) and getattr(exc, "status_code", None) == 429:
            return True
        msg = str(exc).lower()
        return any(k in msg for k in ("kuota", "saldo", "429", "rate limit", "insufficient"))

    @staticmethod
    def _looks_truncated(text: str, finish_reason: str | None) -> bool:
        if finish_reason in ("length", "error"):
            return True
        if finish_reason is None and text:
            tail = text.rstrip()
            if tail and tail[-1] not in ".!?)}\"'" and len(tail) > 40:
                return True
        return False

    @staticmethod
    def _build_nl2sparql_fallback_answer(
        rows: list[dict[str, str]],
        is_quota: bool = False,
    ) -> str:
        """Menyusun jawaban teks biasa langsung dari baris hasil SPARQL saat LLM sintesis gagal."""
        key_labels = {
            "label": "Obat",
            "name": "Obat",
            "het": "Estimasi HET",
            "hetprice": "Estimasi HET",
            "hargahEt": "Estimasi HET",
            "harga": "Estimasi HET",
            "safetyscore": "Skor Keamanan FAERS",
            "skorkeamanan": "Skor Keamanan FAERS",
            "requiresprescription": "Wajib Resep",
            "wajibResep": "Wajib Resep",
            "drugcategory": "Golongan",
            "golongan": "Golongan",
            "brandnames": "Merek Dagang",
            "brandname": "Merek Dagang",
            "indications": "Indikasi",
            "indicationlabel": "Indikasi",
            "adultdose": "Dosis Dewasa",
            "jumlah": "Jumlah",
            "count": "Jumlah",
            "total": "Total",
        }
        lines: list[str] = ["Berikut hasil data dari basis data semantik MediFinder:"]
        for idx, row in enumerate(rows[:15], start=1):
            primary = row.get("label") or row.get("name") or ""
            details: list[str] = []
            for k, raw_val in row.items():
                val = (raw_val or "").strip()
                if not val or val.startswith("http://") or val.startswith("https://"):
                    continue
                if k in ("label", "name") and primary:
                    continue
                kl = k.lower()
                lbl = key_labels.get(k) or key_labels.get(kl) or k
                if any(tok in kl for tok in ("het", "harga")) and val.replace(".", "", 1).isdigit():
                    try:
                        val = f"Rp {int(float(val)):,}".replace(",", ".")
                    except ValueError:
                        pass
                elif kl in ("requiresprescription", "wajib_resep", "wajibresep"):
                    val = "Ya (Obat Keras)" if val.lower() in ("true", "1") else "Tidak (Tanpa Resep)"
                details.append(f"{lbl}: {val}")
            if primary and details:
                lines.append(f"{idx}. {primary} - {'; '.join(details)}")
            elif primary:
                lines.append(f"{idx}. {primary}")
            elif details:
                lines.append(f"{idx}. {'; '.join(details)}")

        note = (
            "Ringkasan naratif otomatis sementara tidak tersedia karena batas kuota layanan AI; "
            "data di atas ditampilkan langsung dari hasil query Knowledge Graph."
            if is_quota
            else "Ringkasan naratif otomatis sementara terkendala; "
            "data di atas ditampilkan langsung dari hasil query Knowledge Graph."
        )
        lines.append("")
        lines.append(note)
        lines.append("")
        lines.append(MEDICAL_DISCLAIMER)
        return format_plain_text("\n".join(lines))

    @staticmethod
    def _build_deterministic_fallback_answer(
        referenced_drugs: list[ReferencedDrug],
        recommended_drugs: list[ReferencedDrug],
        avoided_drugs: list[ReferencedDrug],
        context_text: str,
        intent: str,
        reason_note: str,
    ) -> str:
        """Menyusun jawaban teks biasa terstruktur langsung dari subgraf RDF saat LLM tidak tersedia."""
        parts: list[str] = []

        if intent in ("reaction_lookup", "demographic_safety") and context_text:
            ctx_lines = [ln.strip() for ln in context_text.splitlines() if ln.strip()]
            header = ctx_lines[0] if ctx_lines else "Data keamanan obat dari Knowledge Graph MediFinder:"
            items = ctx_lines[1:11]
            parts.append(header)
            if items:
                parts.append("\n".join(items))
        else:
            drug_names = ", ".join(d.name for d in referenced_drugs[:8])
            if drug_names:
                parts.append(
                    f"Ditemukan data relevan pada graf pengetahuan MediFinder untuk: {drug_names}."
                )

            if recommended_drugs:
                rec_lines = ["Opsi obat yang tercatat pada basis data:"]
                for d in recommended_drugs[:5]:
                    status = (
                        "Wajib Resep Dokter"
                        if d.requires_prescription is True
                        else (
                            "Tanpa Resep / Obat Bebas"
                            if d.requires_prescription is False
                            else "Status resep tidak tercatat"
                        )
                    )
                    score_txt = (
                        f", skor keamanan FAERS {d.safety_score}/100"
                        if d.safety_score is not None
                        else ""
                    )
                    rec_lines.append(f"- {d.name} ({status}{score_txt})")
                parts.append("\n".join(rec_lines))

            if avoided_drugs:
                avoid_lines = ["Peringatan interaksi (hindari kombinasi):"]
                for d in avoided_drugs[:5]:
                    detail = f": {d.reason}" if d.reason else ""
                    avoid_lines.append(f"- {d.name}{detail}")
                parts.append("\n".join(avoid_lines))

            # Ambil ringkasan klinis singkat (indikasi, dosis dewasa, HET, efek samping) untuk hingga 3 obat pertama
            if context_text:
                blocks = [b.strip() for b in context_text.split("\n\n---\n\n") if b.strip()]
                detail_lines: list[str] = []
                wanted_prefixes = (
                    "Obat:",
                    "Status Resep & Golongan:",
                    "Indikasi:",
                    "Dosis Dewasa:",
                    "Dosis Maksimal Harian:",
                    "Estimasi HET (IDR):",
                    "Efek Samping:",
                )
                for block in blocks[:3]:
                    picked = [
                        ln.strip()
                        for ln in block.splitlines()
                        if ln.strip().startswith(wanted_prefixes) and not ln.strip().endswith(": -")
                    ]
                    if picked:
                        detail_lines.append("\n".join(picked))
                if detail_lines:
                    parts.append("Ringkasan fakta obat:\n" + "\n\n".join(detail_lines))

        if reason_note:
            parts.append(reason_note)
        parts.append(MEDICAL_DISCLAIMER)
        return format_plain_text("\n\n".join(p for p in parts if p))

    def _format_subgraph_context(
        self,
        rows: list[dict[str, str]],
        safety_warnings_by_uri: dict[str, list[dict[str, str]]] | None = None,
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
                    "dosage_form": row.get("dosageForm", ""),
                    "half_life": row.get("halfLife", ""),
                    "bioavail": row.get("bioavail", ""),
                    "indications": set(),
                    "side_effects": set(),
                    "interactions": set(),
                    "similar_drugs": set(),
                    "food_interactions": set(),
                    "moa_labels": set(),
                    "therapeutic_classes": set(),
                    "atc_codes": set(),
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
                ("therapeutic_classes", "therapeuticClasses", "therapeuticClass"),
                ("atc_codes", "atcCodes", "atcCode"),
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
            else:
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
                f"Kelas Terapi & ATC: {', '.join(sorted(item['therapeutic_classes'])) or '-'} | ATC: {', '.join(sorted(item['atc_codes'])) or '-'}",
                f"Merek Dagang: {', '.join(sorted(item['brands'])) or '-'}",
                f"Deskripsi: {item['description'] or '-'}",
                f"Mekanisme Kerja (ID): {item['moa_id'] or '-'}",
                f"Zat Aktif: {', '.join(sorted(item['ingredients'])) or '-'}",
                f"Mekanisme Kerja (MoA FDA): {', '.join(sorted(item['moa_labels'])) or '-'}",
                f"Estimasi HET (IDR): {item['het_price'] or '-'}",
                f"Dosis Dewasa: {item['adult_dose'] or '-'}",
                f"Dosis Anak: {item['child_dose'] or '-'}",
                f"Dosis Maksimal Harian: {item['max_daily'] or '-'}",
                f"Rute & Bentuk Sediaan: {item['route'] or '-'} | {item['dosage_form'] or '-'}",
                f"Farmakokinetik (Bioavailabilitas / Waktu Paruh): {item['bioavail'] or '-'} | {item['half_life'] or '-'}",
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
        temperature: float | None = None,
    ) -> tuple[str, str]:
        llm = self._create_llm_client()
        messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
        if history:
            for h in history[-6:]:
                role = h.get("role")
                content = (h.get("content") or "").strip()
                if role in ("user", "assistant") and content:
                    messages.append({"role": role, "content": content[:1200]})
        messages.append({"role": "user", "content": user_prompt})

        models = self._get_model_sequence()
        last_model = models[-1]
        last_error: Exception | None = None
        chosen_temp = self.settings.llm_chat_temperature if temperature is None else float(temperature)

        for model_name in models:
            m_low = model_name.lower()
            is_combo_model = m_low.startswith("combo:") or "sol" in m_low
            # Untuk model combo/router, coba streaming lalu fallback 1x ke non-streaming jika terputus/kosong/terpotong
            stream_modes = (True, False) if is_combo_model else (False,)

            for mode_idx, use_stream in enumerate(stream_modes):
                try:
                    kwargs: dict[str, Any] = {
                        "model": model_name,
                        "messages": messages,
                        "temperature": chosen_temp,
                        "max_tokens": 8192 if is_combo_model else 1500,
                    }
                    if "deepseek" in m_low:
                        kwargs["extra_body"] = {"thinking": {"type": "disabled"}}
                    elif is_combo_model:
                        kwargs["extra_body"] = {"reasoning_effort": "low"}
                        if use_stream:
                            kwargs["stream"] = True

                    finish_reason: str | None = None
                    if use_stream:
                        stream = await llm.chat.completions.create(**kwargs)
                        parts: list[str] = []
                        async for chunk in stream:
                            choices = getattr(chunk, "choices", None)
                            if not choices:
                                continue
                            ch = choices[0]
                            fr = getattr(ch, "finish_reason", None)
                            if fr:
                                finish_reason = fr
                            delta = getattr(ch, "delta", None)
                            piece = getattr(delta, "content", None) if delta is not None else None
                            if piece:
                                parts.append(piece)
                        content = "".join(parts)
                    else:
                        completion = await llm.chat.completions.create(**kwargs)
                        choices = getattr(completion, "choices", None) or []
                        if not choices:
                            raise RuntimeError("Respons LLM tidak memiliki pilihan jawaban.")
                        finish_reason = getattr(choices[0], "finish_reason", None)
                        msg_obj = getattr(choices[0], "message", None)
                        content = (getattr(msg_obj, "content", None) or "") if msg_obj is not None else ""

                    cleaned = self._clean_llm_output(content)
                    if not cleaned:
                        raise RuntimeError("Respons LLM kosong setelah pembersihan reasoning.")

                    if (
                        use_stream
                        and mode_idx + 1 < len(stream_modes)
                        and self._looks_truncated(cleaned, finish_reason)
                    ):
                        raise RuntimeError(
                            f"Respons streaming terpotong (finish_reason={finish_reason})."
                        )

                    return cleaned, model_name
                except (
                    RateLimitError,
                    APITimeoutError,
                    APIConnectionError,
                    APIStatusError,
                    APIError,
                    httpx.HTTPError,
                    RuntimeError,
                    ValueError,
                    TypeError,
                    IndexError,
                ) as exc:
                    last_error = exc
                    # Jika error kuota/rate limit, langsung pindah ke model berikutnya tanpa mengulang model yang sama
                    if self._is_quota_or_rate_limit_error(exc):
                        break
                    # Jika masih ada mode cadangan (mis. non-streaming) pada model combo, lanjut coba mode berikutnya
                    if mode_idx + 1 < len(stream_modes):
                        continue

            if model_name == last_model and last_error is not None:
                raise RuntimeError(
                    f"Model utama dan fallback gagal merespons: {last_error}"
                ) from last_error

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
                temperature=0.1,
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
        synth_system = build_pharmacist_system_prompt("analytical_nl2sparql")
        synth_user = (
            f"Hasil Query SPARQL ({len(rows)} baris):\n{rows_json}\n\n"
            f"Pertanyaan Pengguna: {question}"
        )
        try:
            raw_answer, model_used = await self._call_gemini_with_fallback(
                system_prompt=synth_system,
                user_prompt=synth_user,
                history=history,
                temperature=self.settings.llm_chat_temperature,
            )
            answer = self._format_plain_text(raw_answer)
            if not answer:
                raise RuntimeError("Jawaban sintesis kosong setelah pembersihan format teks biasa.")
        except RuntimeError as exc:
            is_quota = self._is_quota_or_rate_limit_error(exc)
            fallback_answer = self._build_nl2sparql_fallback_answer(rows, is_quota=is_quota)
            return (
                GraphRAGResult(
                    answer=fallback_answer,
                    referenced_drugs=referenced_drugs,
                    sparql_query_used=cleaned_sparql,
                    model_used="none (quota_fallback)" if is_quota else "none (llm_fallback)",
                    intent_detected="analytical_nl2sparql",
                    source_iris=source_iris[:20],
                    retrieval_mode="nl2sparql_guarded_fallback",
                    guard_status="passed",
                ),
                "passed",
            )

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
        """Menjalankan Dual-Engine GraphRAG + NL2SPARQL Guarded + Clinical Knowledge (Pertemuan 13)."""
        signals = detect_query_signals(question)
        intent = signals["intent"]
        entities = _resolve_entities_with_history(question, signals["entities"], history)
        age_group = signals["age_group"]
        sex = signals["sex"]
        red_flags = signals.get("red_flags") or []
        clinical_topics = signals.get("clinical_topics") or []

        clinical_notes_parts: list[str] = []
        for rf in red_flags:
            clinical_notes_parts.append(f"[{rf.get('title', 'Peringatan Darurat')}]\n{rf.get('guidance_id', '')}")
        for topic in clinical_topics:
            clinical_notes_parts.append(f"[{topic.get('title', 'Pengetahuan Klinis')}]\n{topic.get('summary_id', '')}")
        clinical_notes = "\n\n".join(p for p in clinical_notes_parts if p)

        retrieval_mode = "hybrid_graphrag"
        guard_status = "deterministic_template"

        # Engine 1: NL2SPARQL dengan Guard (prepareQuery + KOSAKATA) untuk pertanyaan analitik
        if intent == "analytical_nl2sparql" and self._has_llm_configured():
            nl_result, status = await self._try_nl2sparql_pipeline(question, history=history)
            if nl_result is not None:
                return nl_result
            retrieval_mode = "hybrid_graphrag_fallback"
            guard_status = status

        # Engine 2: Hybrid GraphRAG deterministik (rekomendasi, cek interaksi, perbandingan, demografi, farmakovigilans)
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
            context_text = ""

        # Jika intent umum atau query demografis/reaksi tidak menemukan baris khusus, coba retrieval subgraf umum
        if not context_text and entities and intent != "clinical_education":
            fallback_subgraph_query = build_subgraph_sparql_query(entities)
            try:
                rows = await self.sparql.select(fallback_subgraph_query)
            except FusekiError:
                rows = []
            if rows or intent not in ("reaction_lookup", "demographic_safety"):
                sparql_query = fallback_subgraph_query
                # Safety Check Interaksi:
                # 1) saat recommend_drug dengan >= 2 entitas (keluhan + obat rutin)
                # 2) saat interaction_check atau compare_drugs dengan >= 2 kandidat obat (pairwise check!)
                safety_warnings: dict[str, list[dict[str, str]]] = {}
                candidate_uris = list(dict.fromkeys(r.get("obat", "") for r in rows if r.get("obat")))
                source_iris = list(candidate_uris)

                safety_q: str | None = None
                if intent == "recommend_drug" and len(candidate_uris) >= 1 and len(entities) >= 2:
                    safety_q = build_interaction_safety_query(candidate_uris, entities)
                elif intent in ("interaction_check", "compare_drugs"):
                    if len(candidate_uris) >= 2:
                        safety_q = build_pairwise_interaction_query(candidate_uris)
                    elif len(candidate_uris) == 1 and len(entities) >= 2:
                        safety_q = build_interaction_safety_query(candidate_uris, entities)

                if safety_q:
                    try:
                        warn_rows = await self.sparql.select(safety_q)
                    except FusekiError:
                        warn_rows = []
                    for wr in warn_rows:
                        c_uri = wr.get("candObat", "")
                        if c_uri and wr.get("desc"):
                            safety_warnings.setdefault(c_uri, []).append(
                                {
                                    "curZatLabel": wr.get("curZatLabel", ""),
                                    "severity": wr.get("severity", "Sedang"),
                                    "desc": wr.get("desc", ""),
                                    "source": wr.get("source", "MediFinder KG"),
                                }
                            )

                context_text, referenced_drugs, recommended_drugs, avoided_drugs = (
                    self._format_subgraph_context(rows, safety_warnings_by_uri=safety_warnings)
                )

        # Penanganan khusus Emergency Triage & Clinical Education apabila subgraf obat kosong
        if not context_text:
            if intent == "emergency_triage" and red_flags:
                triage_body = "\n\n".join(rf.get("guidance_id", "") for rf in red_flags if rf.get("guidance_id"))
                ans = format_plain_text(f"{triage_body}\n\n{MEDICAL_DISCLAIMER}")
                return GraphRAGResult(
                    answer=ans,
                    referenced_drugs=[],
                    sparql_query_used=sparql_query,
                    model_used="clinical_triage_guard",
                    intent_detected=intent,
                    source_iris=[],
                    retrieval_mode="clinical_triage",
                    guard_status="red_flag_detected",
                )

            if clinical_topics and (intent == "clinical_education" or len(clinical_topics) > 0 and self._has_llm_configured()):
                if self._has_llm_configured():
                    edu_sys = build_pharmacist_system_prompt("clinical_education", has_clinical_notes=True)
                    edu_user = (
                        f"Konteks Pengetahuan Klinis Terkurasi:\n{clinical_notes}\n\n"
                        f"Pertanyaan Pengguna: {question}"
                    )
                    try:
                        raw_edu, edu_model = await self._call_gemini_with_fallback(
                            system_prompt=edu_sys,
                            user_prompt=edu_user,
                            history=history,
                            temperature=self.settings.llm_chat_temperature,
                        )
                        ans = self._format_plain_text(raw_edu)
                        if ans:
                            if MEDICAL_DISCLAIMER not in ans:
                                ans = f"{ans}\n\n{MEDICAL_DISCLAIMER}"
                            return GraphRAGResult(
                                answer=ans,
                                referenced_drugs=[],
                                sparql_query_used=sparql_query,
                                model_used=edu_model,
                                intent_detected="clinical_education",
                                source_iris=[],
                                retrieval_mode="clinical_knowledge_rag",
                                guard_status="curated_clinical_knowledge",
                            )
                    except RuntimeError:
                        pass

                fallback_edu = "\n\n".join(
                    f"{t.get('title', '')}\n{t.get('summary_id', '')}".strip() for t in clinical_topics
                )
                return GraphRAGResult(
                    answer=format_plain_text(f"{fallback_edu}\n\n{MEDICAL_DISCLAIMER}"),
                    referenced_drugs=[],
                    sparql_query_used=sparql_query,
                    model_used="clinical_knowledge_deterministic",
                    intent_detected="clinical_education",
                    source_iris=[],
                    retrieval_mode="clinical_knowledge_rag",
                    guard_status="curated_clinical_knowledge",
                )

            # Pertemuan 13: jika subgraf kosong & bukan edukasi/darurat, JANGAN kirim ke LLM (anti halusinasi)
            return GraphRAGResult(
                answer=(
                    "Maaf, informasi mengenai obat, keluhan, atau profil keamanan yang Anda tanyakan "
                    "belum tersedia dalam basis data semantik MediFinder saat ini. "
                    "Pastikan ejaan nama generik atau bahan aktif sudah tepat, atau telusuri langsung melalui Katalog Obat.\n\n"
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
            fallback_ans = self._build_deterministic_fallback_answer(
                referenced_drugs=referenced_drugs,
                recommended_drugs=recommended_drugs,
                avoided_drugs=avoided_drugs,
                context_text=context_text,
                intent=intent,
                reason_note=(
                    "LLM belum dikonfigurasi (atur LLM_BASE_URL + LLM_MODEL untuk router lokal, "
                    "GEMINI_API_KEY, atau OLLAMA_BASE_URL pada file .env) untuk menyusun ringkasan naratif lengkap."
                ),
            )
            if red_flags:
                rf_head = "\n\n".join(rf.get("guidance_id", "") for rf in red_flags)
                fallback_ans = format_plain_text(f"{rf_head}\n\n{fallback_ans}")
            return GraphRAGResult(
                answer=fallback_ans,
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

        system_prompt = build_pharmacist_system_prompt(intent, has_clinical_notes=bool(clinical_notes))
        notes_section = (
            f"\n\nKonteks Pengetahuan Klinis Terkurasi:\n{clinical_notes}"
            if clinical_notes
            else ""
        )
        user_prompt = (
            f"Fakta Subgraf RDF (Intent: {intent}):\n{context_text}"
            f"{notes_section}\n\n"
            f"Pertanyaan Pengguna: {question}"
        )

        raw_answer: str
        model_used: str
        try:
            raw_answer, model_used = await self._call_gemini_with_fallback(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                history=history,
                temperature=self.settings.llm_chat_temperature,
            )
            raw_answer = self._format_plain_text(raw_answer)
            if not raw_answer:
                raise RuntimeError("Jawaban LLM kosong setelah pembersihan teks biasa.")
        except RuntimeError as exc:
            is_quota = self._is_quota_or_rate_limit_error(exc)
            reason_note = (
                "Ringkasan naratif LLM tidak dapat dibuat karena kuota API key router sedang habis; "
                "data klinis di atas diambil langsung secara deterministik dari Knowledge Graph."
                if is_quota
                else "Ringkasan naratif otomatis sementara terkendala; "
                "data klinis di atas diambil langsung secara deterministik dari Knowledge Graph MediFinder."
            )
            fallback_ans = self._build_deterministic_fallback_answer(
                referenced_drugs=referenced_drugs,
                recommended_drugs=recommended_drugs,
                avoided_drugs=avoided_drugs,
                context_text=context_text,
                intent=intent,
                reason_note=reason_note,
            )
            return GraphRAGResult(
                answer=fallback_ans,
                referenced_drugs=referenced_drugs,
                sparql_query_used=sparql_query,
                model_used="none (quota_fallback)" if is_quota else "none (llm_fallback)",
                intent_detected=intent,
                recommended_drugs=recommended_drugs,
                avoided_drugs=avoided_drugs,
                source_iris=source_iris,
                retrieval_mode=(
                    "hybrid_graphrag_quota_fallback"
                    if is_quota
                    else "hybrid_graphrag_llm_fallback"
                ),
                guard_status=guard_status,
            )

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
