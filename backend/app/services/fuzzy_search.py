from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from difflib import SequenceMatcher
import re
import time
from typing import Any

from app.services.sparql_client import FusekiError, SparqlClient, sparql_client

SPARQL_PREFIXES = """PREFIX rdf:    <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs:   <http://www.w3.org/2000/01/rdf-schema#>
PREFIX skos:   <http://www.w3.org/2004/02/skos/core#>
PREFIX schema: <https://schema.org/>
PREFIX obat:   <http://medifinder.org/ontology/obat#>
"""

_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_CACHE_TTL_SECONDS = 600.0


def normalize_text(text: str) -> str:
    """Normalisasi dasar huruf kecil + spasi tunggal untuk pencocokan teks."""
    return _NON_ALNUM_RE.sub(" ", text.lower()).strip()


def phonetic_normalize(text: str) -> str:
    """Normalisasi ejaan medis Indonesia <-> Inggris & huruf ganda (mis. parasetamol <-> paracetamol, amoksisilin <-> amoxicillin)."""
    s = normalize_text(text)
    if not s:
        return ""
    # Urutan penting agar pola dua huruf ditangani sebelum satu huruf
    s = s.replace("ph", "f")
    s = s.replace("th", "t")
    s = s.replace("ch", "k")
    s = s.replace("ae", "e")
    s = s.replace("oe", "e")
    s = s.replace("x", "ks")
    s = re.sub(r"c(?=[eiy])", "s", s)
    s = s.replace("c", "k")
    s = s.replace("y", "i")
    # Gabungkan huruf konsonan/vokal berulang (mis. amoxillin -> amoksilin)
    s = re.sub(r"([a-z0-9])\1+", r"\1", s)
    return s


def damerau_levenshtein(a: str, b: str, max_dist: int = 4) -> int:
    """Menghitung jarak edit Damerau-Levenshtein (mendukung substitusi, sisipan, hapus, dan tukar huruf bersebelahan)."""
    if a == b:
        return 0
    la, lb = len(a), len(b)
    if abs(la - lb) > max_dist:
        return max_dist + 1
    if la == 0:
        return lb
    if lb == 0:
        return la

    prev2: list[int] = list(range(lb + 1))
    prev1: list[int] = [0] * (lb + 1)
    curr: list[int] = [0] * (lb + 1)

    for i in range(1, la + 1):
        curr[0] = i
        row_min = i
        ai = a[i - 1]
        for j in range(1, lb + 1):
            cost = 0 if ai == b[j - 1] else 1
            val = min(
                prev1[j] + 1 if i > 1 else prev2[j] + 1,  # deletion
                curr[j - 1] + 1,                           # insertion
                (prev1[j - 1] if i > 1 else prev2[j - 1]) + cost,  # substitution
            )
            if i > 1 and j > 1 and ai == b[j - 2] and a[i - 2] == b[j - 1]:
                val = min(val, prev2[j - 2] + 1)  # transposition
            curr[j] = val
            if val < row_min:
                row_min = val
        if row_min > max_dist:
            return max_dist + 1
        if i == 1:
            prev1 = curr[:]
        else:
            prev2 = prev1
            prev1 = curr[:]
    return prev1[lb]


def score_term_similarity(query: str, candidate: str) -> tuple[float, str]:
    """Menghitung skor kemiripan (0.0 - 1.0) antara query dan kandidat nama/merek/zat aktif.

    Mengembalikan tuple (score, match_type):
      - "exact"     : cocok persis
      - "prefix"    : diawali query (mis. "para" -> "Paracetamol")
      - "contains"  : mengandung query
      - "token"     : semua kata query cocok
      - "fuzzy"     : mirip meski ada typo (mis. "practamol" / "parstamol" -> "Paracetamol")
      - "none"      : tidak cukup mirip
    """
    q_norm = normalize_text(query)
    c_norm = normalize_text(candidate)
    if not q_norm or not c_norm:
        return 0.0, "none"

    if q_norm == c_norm:
        return 1.0, "exact"

    q_phon = phonetic_normalize(q_norm)
    c_phon = phonetic_normalize(c_norm)
    if q_phon and q_phon == c_phon:
        return 0.99, "exact"

    # Prefix pada string penuh atau pada kata individual
    if c_norm.startswith(q_norm):
        return 0.96, "prefix"
    if q_phon and c_phon.startswith(q_phon):
        return 0.94, "prefix"

    c_words = c_norm.split()
    c_phon_words = c_phon.split()
    if any(w.startswith(q_norm) for w in c_words):
        return 0.92, "prefix"
    if q_phon and any(w.startswith(q_phon) for w in c_phon_words):
        return 0.90, "prefix"

    # Substring langsung
    if q_norm in c_norm:
        return 0.87, "contains"
    if q_phon and len(q_phon) >= 3 and q_phon in c_phon:
        return 0.85, "contains"

    # Multi-word token match (mis. "paracetamol kafein" -> "Paracetamol + Kafein")
    q_tokens = q_norm.split()
    if len(q_tokens) >= 2:
        matched_tokens = 0
        for qt in q_tokens:
            qt_p = phonetic_normalize(qt)
            if any(qt in w or (qt_p and qt_p in pw) for w, pw in zip(c_words, c_phon_words)):
                matched_tokens += 1
        if matched_tokens == len(q_tokens):
            return 0.86, "token"

    # Fuzzy / typo matching hanya untuk query >= 3 karakter agar tidak terlalu berisik
    if len(q_norm) < 3:
        return 0.0, "none"

    max_dist = 1 if len(q_norm) <= 4 else (2 if len(q_norm) <= 7 else 3)
    best_fuzzy = 0.0

    # Bandingkan terhadap string penuh dan tiap kata pada kandidat
    targets: list[tuple[str, str]] = [(c_norm, c_phon)]
    if len(c_words) > 1:
        for w, pw in zip(c_words, c_phon_words):
            if len(w) >= 3:
                targets.append((w, pw))

    for t_raw, t_phon in targets:
        # 1. Cek kemiripan pada ejaan asli
        d_raw = damerau_levenshtein(q_norm, t_raw, max_dist=max_dist)
        seq_raw = SequenceMatcher(None, q_norm, t_raw).ratio()
        if d_raw <= max_dist:
            ed_score = 1.0 - (d_raw / max(len(q_norm), len(t_raw), 1))
            sc = 0.55 * ed_score + 0.45 * seq_raw
            if q_norm[0] == t_raw[0]:
                sc += 0.05
            if sc > best_fuzzy:
                best_fuzzy = sc

        # 2. Cek kemiripan pada ejaan fonetik (ID <-> EN)
        if q_phon and t_phon:
            d_ph = damerau_levenshtein(q_phon, t_phon, max_dist=max_dist)
            seq_ph = SequenceMatcher(None, q_phon, t_phon).ratio()
            if d_ph <= max_dist:
                ed_score = 1.0 - (d_ph / max(len(q_phon), len(t_phon), 1))
                sc = 0.55 * ed_score + 0.45 * seq_ph
                if q_phon[0] == t_phon[0]:
                    sc += 0.05
                if sc > best_fuzzy:
                    best_fuzzy = sc

        # 3. Cek typo pada prefix (mis. "practam" terhadap "paracetamol"[:7])
        if len(q_norm) >= 5 and len(t_raw) > len(q_norm):
            pref = t_raw[: len(q_norm) + 1]
            d_pref = damerau_levenshtein(q_norm, pref, max_dist=2)
            if d_pref <= 2:
                seq_p = SequenceMatcher(None, q_norm, pref).ratio()
                sc = 0.85 * seq_p
                if q_norm[0] == pref[0]:
                    sc += 0.04
                if sc > best_fuzzy:
                    best_fuzzy = sc

    # Ambang batas aman agar hasil typo selalu relevan dan tidak asal cocok
    min_threshold = 0.64 if len(q_norm) <= 5 else 0.58
    if best_fuzzy >= min_threshold:
        return min(round(best_fuzzy, 4), 0.83), "fuzzy"

    return 0.0, "none"


@dataclass
class DrugLexiconEntry:
    uri: str
    id: str
    name: str
    catalog_source: str = ""
    drug_category: str | None = None
    het_price_idr: int | None = None
    atc_code: str | None = None
    brands: list[str] = field(default_factory=list)
    ingredients: list[str] = field(default_factory=list)
    indications: list[str] = field(default_factory=list)


@dataclass
class FuzzyDrugHit:
    entry: DrugLexiconEntry
    score: float
    match_type: str
    matched_text: str


def _extract_id(uri: str) -> str:
    if not uri:
        return ""
    if "#" in uri:
        return uri.rsplit("#", 1)[-1]
    return uri.rstrip("/").rsplit("/", 1)[-1]


def _source_rank(catalog_source: str) -> int:
    s = catalog_source.strip().upper()
    if s == "IONI-ID":
        return 0
    if s == "FDA-SPL-ID":
        return 1
    return 2


def _matches_source_filter(catalog_source: str, source_filter: str | None) -> bool:
    if not source_filter or source_filter.strip().upper() == "ALL":
        return True
    sf = source_filter.strip().upper()
    cs = catalog_source.strip().upper()
    if sf == "ID":
        return cs in ("IONI-ID", "FDA-SPL-ID")
    return cs == sf


class FuzzySearchIndex:
    """Indeks pencarian cepat di memori yang diambil langsung dari Apache Jena Fuseki untuk prefix & typo matching."""

    def __init__(self, client: SparqlClient | None = None) -> None:
        self._client = client or sparql_client
        self._lock = asyncio.Lock()
        self._loaded_at: float = 0.0
        self._drugs: list[DrugLexiconEntry] = []
        self._indications: list[tuple[str, list[str]]] = []  # (canonical_label, [alt_labels])
        self._reactions: list[tuple[str, list[str]]] = []    # (meddra_label, [alt_labels])

    def clear_cache(self) -> None:
        self._loaded_at = 0.0
        self._drugs = []
        self._indications = []
        self._reactions = []

    async def ensure_loaded(self) -> bool:
        now = time.monotonic()
        if self._drugs and (now - self._loaded_at) < _CACHE_TTL_SECONDS:
            return True

        async with self._lock:
            now = time.monotonic()
            if self._drugs and (now - self._loaded_at) < _CACHE_TTL_SECONDS:
                return True

            # 5 query datar terpisah (tanpa Cartesian product / GROUP_CONCAT berat) -> selesai dalam <0.5 detik!
            core_q = f"""{SPARQL_PREFIXES}
SELECT ?obat ?label ?catalogSource ?drugCategory ?hetPrice ?atcCode
WHERE {{
  ?obat a schema:Drug ;
        rdfs:label ?label .
  OPTIONAL {{ ?obat obat:sumberKatalog ?catalogSource . }}
  OPTIONAL {{ ?obat obat:golonganObat ?drugCategory . }}
  OPTIONAL {{ ?obat obat:hargaHET ?hetPrice . }}
  OPTIONAL {{ ?obat obat:kodeATC ?atcCode . }}
}}
"""
            brands_q = f"""{SPARQL_PREFIXES}
SELECT ?obat ?brandName
WHERE {{
  ?obat a schema:Drug ;
        obat:namaDagang ?brandName .
}}
"""
            ings_q = f"""{SPARQL_PREFIXES}
SELECT ?obat ?ingLabel
WHERE {{
  ?obat a schema:Drug ;
        obat:mengandungZatAktif ?ing .
  ?ing rdfs:label ?ingLabel .
}}
"""
            ind_q = f"""{SPARQL_PREFIXES}
SELECT ?lbl ?alt
WHERE {{
  ?p a obat:Penyakit ;
     rdfs:label ?lbl .
  OPTIONAL {{ ?p skos:altLabel ?alt . }}
}}
"""
            rxn_q = f"""{SPARQL_PREFIXES}
SELECT ?lbl ?alt
WHERE {{
  ?e a obat:EfekSamping ;
     rdfs:label ?lbl .
  OPTIONAL {{ ?e skos:altLabel ?alt . }}
}}
"""

            try:
                core_rows, brand_rows, ing_rows, ind_rows, rxn_rows = await asyncio.gather(
                    self._client.select(core_q),
                    self._client.select(brands_q),
                    self._client.select(ings_q),
                    self._client.select(ind_q),
                    self._client.select(rxn_q),
                )
            except (FusekiError, Exception):
                return False

            entries_by_uri: dict[str, DrugLexiconEntry] = {}
            for r in core_rows:
                uri = r.get("obat", "")
                name = (r.get("label") or "").strip()
                if not uri or not name or uri in entries_by_uri:
                    continue
                het_val: int | None = None
                if r.get("hetPrice"):
                    try:
                        het_val = int(float(r["hetPrice"]))
                    except ValueError:
                        het_val = None
                entries_by_uri[uri] = DrugLexiconEntry(
                    uri=uri,
                    id=_extract_id(uri),
                    name=name,
                    catalog_source=(r.get("catalogSource") or "").strip(),
                    drug_category=(r.get("drugCategory") or "").strip() or None,
                    het_price_idr=het_val,
                    atc_code=(r.get("atcCode") or "").strip() or None,
                )

            if not entries_by_uri:
                return False

            for r in brand_rows:
                entry = entries_by_uri.get(r.get("obat", ""))
                b = (r.get("brandName") or "").strip()
                if entry and b and b not in entry.brands:
                    entry.brands.append(b)

            for r in ing_rows:
                entry = entries_by_uri.get(r.get("obat", ""))
                ing = (r.get("ingLabel") or "").strip()
                if entry and ing and ing not in entry.ingredients:
                    entry.ingredients.append(ing)

            ind_map: dict[str, list[str]] = {}
            for r in ind_rows:
                lbl = (r.get("lbl") or "").strip()
                if not lbl:
                    continue
                alts = ind_map.setdefault(lbl, [])
                alt = (r.get("alt") or "").strip()
                if alt and alt not in alts:
                    alts.append(alt)

            rxn_map: dict[str, list[str]] = {}
            for r in rxn_rows:
                lbl = (r.get("lbl") or "").strip()
                if not lbl:
                    continue
                alts = rxn_map.setdefault(lbl, [])
                alt = (r.get("alt") or "").strip()
                if alt and alt not in alts:
                    alts.append(alt)

            self._drugs = list(entries_by_uri.values())
            self._indications = list(ind_map.items())
            self._reactions = list(rxn_map.items())
            self._loaded_at = time.monotonic()
            return True

    def search_drugs_ranked(
        self,
        query: str,
        source: str | None = None,
        category: str | None = None,
        atc_prefix: str | None = None,
        limit: int = 20,
        allow_fuzzy: bool = True,
    ) -> list[FuzzyDrugHit]:
        """Mencari obat dengan peringkat relevansi: exact -> prefix -> contains -> fuzzy/typo."""
        q_clean = query.strip()
        if not q_clean:
            return []

        cat_low = category.strip().lower() if category and category.strip() else None
        atc_up = atc_prefix.strip().upper() if atc_prefix and atc_prefix.strip() else None

        hits: list[FuzzyDrugHit] = []
        for entry in self._drugs:
            if not _matches_source_filter(entry.catalog_source, source):
                continue
            if cat_low and (entry.drug_category or "").lower() != cat_low:
                continue
            if atc_up and not (entry.atc_code or "").upper().startswith(atc_up):
                continue

            best_score = 0.0
            best_type = "none"
            best_text = entry.name

            # 1. Nama generik (bobot tertinggi)
            sc, mt = score_term_similarity(q_clean, entry.name)
            if sc > best_score and (allow_fuzzy or mt != "fuzzy"):
                best_score, best_type, best_text = sc, mt, entry.name

            # 2. Merek dagang (sedikit di bawah nama generik jika skor sama)
            for b in entry.brands:
                sc_b, mt_b = score_term_similarity(q_clean, b)
                if mt_b != "none" and (allow_fuzzy or mt_b != "fuzzy"):
                    adj = sc_b - 0.01
                    if adj > best_score:
                        best_score, best_type, best_text = adj, mt_b, b

            # 3. Zat aktif
            for ing in entry.ingredients:
                sc_i, mt_i = score_term_similarity(q_clean, ing)
                if mt_i != "none" and (allow_fuzzy or mt_i != "fuzzy"):
                    adj = sc_i - 0.02
                    if adj > best_score:
                        best_score, best_type, best_text = adj, mt_i, ing

            # 4. Indikasi (hanya non-fuzzy atau skor fuzzy tinggi agar tidak terlalu melebar)
            for ind in entry.indications:
                sc_d, mt_d = score_term_similarity(q_clean, ind)
                if mt_d in ("exact", "prefix", "contains", "token"):
                    adj = sc_d - 0.06
                    if adj > best_score:
                        best_score, best_type, best_text = adj, mt_d, ind

            if best_score > 0.0:
                hits.append(
                    FuzzyDrugHit(
                        entry=entry,
                        score=round(best_score, 4),
                        match_type=best_type,
                        matched_text=best_text,
                    )
                )

        # Prioritaskan: skor relevansi tinggi -> sumber katalog (IONI-ID > FDA-SPL-ID > OpenFDA) -> alfabetis
        hits.sort(
            key=lambda h: (
                -round(h.score, 2),
                _source_rank(h.entry.catalog_source),
                -h.score,
                h.entry.name.lower(),
            )
        )
        return hits[:limit]

    def resolve_fuzzy_indication(self, query: str, limit: int = 3) -> list[str]:
        """Mencari nama penyakit/indikasi yang paling mirip jika input indikasi mengandung typo."""
        q_clean = query.strip()
        if len(q_clean) < 3:
            return []
        scored: list[tuple[float, str]] = []
        seen: set[str] = set()
        for lbl, alts in self._indications:
            best = 0.0
            for cand in [lbl, *alts]:
                sc, mt = score_term_similarity(q_clean, cand)
                if mt != "none" and sc > best:
                    best = sc
            if best >= 0.62 and lbl.lower() not in seen:
                seen.add(lbl.lower())
                scored.append((best, lbl))
        scored.sort(key=lambda x: (-x[0], x[1].lower()))
        return [lbl for _, lbl in scored[:limit]]

    def resolve_fuzzy_reaction(self, query: str, limit: int = 3) -> list[str]:
        """Mencari istilah efek samping MedDRA / sinonim ID yang paling mirip saat terjadi typo."""
        q_clean = query.strip()
        if len(q_clean) < 3:
            return []
        scored: list[tuple[float, str]] = []
        seen: set[str] = set()
        for lbl, alts in self._reactions:
            best = 0.0
            for cand in [lbl, *alts]:
                sc, mt = score_term_similarity(q_clean, cand)
                if mt != "none" and sc > best:
                    best = sc
            if best >= 0.62 and lbl.lower() not in seen:
                seen.add(lbl.lower())
                scored.append((best, lbl))
        scored.sort(key=lambda x: (-x[0], x[1].lower()))
        return [lbl for _, lbl in scored[:limit]]


fuzzy_search_index = FuzzySearchIndex()


def rank_search_items_by_query(
    items: list[Any],
    query: str,
) -> list[Any]:
    """Mengurutkan hasil DrugSearchItem berdasarkan relevansi terhadap query (exact -> prefix -> contains -> lainnya)."""
    q_clean = query.strip()
    if not q_clean or not items:
        return items

    def _item_key(item: Any) -> tuple[int, float, int, str]:
        name = getattr(item, "name", "") or ""
        brands = getattr(item, "brand_names", []) or []
        ingredients = getattr(item, "active_ingredients", []) or []
        src = getattr(item, "catalog_source", "") or ""

        best_sc, best_mt = score_term_similarity(q_clean, name)
        for b in brands:
            sc_b, mt_b = score_term_similarity(q_clean, b)
            if sc_b - 0.01 > best_sc:
                best_sc, best_mt = sc_b - 0.01, mt_b
        for ing in ingredients:
            sc_i, mt_i = score_term_similarity(q_clean, ing)
            if sc_i - 0.02 > best_sc:
                best_sc, best_mt = sc_i - 0.02, mt_i

        # Bucket prioritas: 0=exact, 1=prefix, 2=contains/token, 3=fuzzy/other
        bucket_map = {"exact": 0, "prefix": 1, "contains": 2, "token": 2, "fuzzy": 3, "none": 4}
        bucket = bucket_map.get(best_mt, 4)
        return (bucket, -round(best_sc, 2), _source_rank(src), name.lower())

    return sorted(items, key=_item_key)
