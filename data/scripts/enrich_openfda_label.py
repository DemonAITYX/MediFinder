from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

import httpx

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from atc_taxonomy import is_valid_atc_code
from extract_openfda_faers import (
    clean_pharm_class,
    clean_title,
    iter_openfda_results,
    slugify,
)

BASE_DIR = Path(__file__).resolve().parents[2]
CURATED_JSON = BASE_DIR / "data" / "processed" / "drugs.json"
OPENFDA_CATALOG_JSON = BASE_DIR / "data" / "processed" / "openfda_catalog.json"
DEFAULT_DATA_DIR = BASE_DIR.parent / "DATA"
CACHE_PATH = BASE_DIR / "data" / "staging" / "openfda_label_cache.json"

OPENFDA_LABEL_API = "https://api.fda.gov/drug/label.json"
RXCLASS_ATC_API = "https://rxnav.nlm.nih.gov/REST/rxclass/class/byRxcui.json"
RXCLASS_BY_NAME_API = "https://rxnav.nlm.nih.gov/REST/rxclass/class/byDrugName.json"
WIKIDATA_SPARQL_API = "https://query.wikidata.org/sparql"

HALF_LIFE_RE = re.compile(
    r"(?:half[- ]life|t\s*1/2|t½)",
    re.I,
)
TIME_UNIT_RE = re.compile(
    r"\b\d+(?:\.\d+)?(?:\s*(?:to|-|–|±)\s*\d+(?:\.\d+)?)?\s*(?:hours?|hrs?|h\b|days?|minutes?|mins?|weeks?)\b",
    re.I,
)
BIOAVAIL_RE = re.compile(r"\bbioavailabilit\w*\b", re.I)
BIOAVAIL_VAL_RE = re.compile(
    r"(?:\b\d+(?:\.\d+)?(?:\s*(?:to|-|–|±)\s*\d+(?:\.\d+)?)?\s*%|percent|complete|negligible|minimal|low|high)",
    re.I,
)
MAX_DOSE_RE = re.compile(
    r"(?:\bmaximum\b[^.]{0,60}\b(?:dose|daily|recommended)\b|\b(?:do not|not to|should not)\s+exceed\b)",
    re.I,
)
DOSE_UNIT_RE = re.compile(
    r"\b\d+(?:,\d+)?(?:\.\d+)?\s*(?:mg|mcg|µg|ug|g|gm|mL|L|IU|units?|tablets?|capsules?|mg/kg|mg/m\s*2)\b",
    re.I,
)


def _split_sentences(text: str) -> list[str]:
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return []
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", cleaned) if len(s.strip()) >= 12]


def extract_half_life(text: str | None) -> str | None:
    if not text:
        return None
    for sent in _split_sentences(text):
        if HALF_LIFE_RE.search(sent) and TIME_UNIT_RE.search(sent):
            return _truncate_clean(sent, max_len=200)
    return None


def extract_bioavailability(text: str | None) -> str | None:
    if not text:
        return None
    for sent in _split_sentences(text):
        if BIOAVAIL_RE.search(sent) and BIOAVAIL_VAL_RE.search(sent):
            return _truncate_clean(sent, max_len=200)
    return None


def extract_max_daily_dose(text: str | None) -> str | None:
    if not text:
        return None
    for sent in _split_sentences(text):
        if MAX_DOSE_RE.search(sent) and DOSE_UNIT_RE.search(sent):
            return _truncate_clean(sent, max_len=220)
    return None


def _strip_section_heading(text: str | None, pattern: str) -> str | None:
    if not text:
        return None
    cleaned = re.sub(pattern, "", text, count=1, flags=re.I).strip(" :.-•")
    return cleaned or text

SEVERITY_RULES: list[tuple[str, re.Pattern[str]]] = [
    (
        "Kontraindikasi",
        re.compile(r"\b(contraindicat\w*|must not be|do not coadminister|do not use concomitantly)\b", re.I),
    ),
    (
        "Berat",
        re.compile(r"\b(avoid concomitant|fatal|life-threatening|severe|serious|toxicity|bleeding|lactic acidosis|renal failure|hepatotoxic\w*)\b", re.I),
    ),
    (
        "Sedang",
        re.compile(r"\b(monitor|adjust\w* dose|caution|increase\w* plasma|decrease\w* efficacy|reduce\w* absorption|enhance\w* effect)\b", re.I),
    ),
]


def _truncate_clean(text: str, max_len: int = 480) -> str:
    cleaned = re.sub(r"\s+", " ", text.strip())
    if len(cleaned) <= max_len:
        return cleaned
    cut = cleaned[:max_len].rsplit(" ", 1)[0]
    return f"{cut}..."


def _first_text(label_doc: dict[str, Any], field: str, max_len: int = 480) -> str | None:
    vals = label_doc.get(field)
    if not vals:
        return None
    joined = " ".join(v for v in vals if isinstance(v, str)).strip()
    if not joined:
        return None
    return _truncate_clean(joined, max_len=max_len)


def _classify_severity(sentence: str) -> str:
    for severity, pattern in SEVERITY_RULES:
        if pattern.search(sentence):
            return severity
    return "Sedang"


def _label_richness_score(doc: dict[str, Any]) -> int:
    score = 0
    if doc.get("drug_interactions"):
        score += 12
    if doc.get("mechanism_of_action"):
        score += 6
    if doc.get("clinical_pharmacology"):
        score += 5
    if doc.get("contraindications"):
        score += 5
    if doc.get("indications_and_usage"):
        score += 4
    if doc.get("dosage_and_administration"):
        score += 3
    if doc.get("adverse_reactions"):
        score += 3
    if doc.get("boxed_warning") or doc.get("warnings_and_cautions") or doc.get("warnings"):
        score += 2
    openfda = doc.get("openfda") or {}
    if openfda.get("pharm_class_epc"):
        score += 3
    if openfda.get("pharm_class_moa"):
        score += 3
    if any("PRESCRIPTION" in pt.upper() for pt in (openfda.get("product_type") or [])):
        score += 2
    return score


def summarize_label_doc(label_doc: dict[str, Any]) -> dict[str, Any]:
    openfda = label_doc.get("openfda") or {}
    set_id = label_doc.get("set_id") or (openfda.get("spl_set_id") or [None])[0]
    dailymed_url = (
        f"https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid={set_id}"
        if set_id
        else None
    )
    raw_inter_full = " ".join(
        v for v in (label_doc.get("drug_interactions") or []) if isinstance(v, str)
    )
    raw_pk_full = " ".join(
        v
        for field in ("pharmacokinetics", "clinical_pharmacology")
        for v in (label_doc.get(field) or [])
        if isinstance(v, str)
    )
    raw_dosage_full = " ".join(
        v for v in (label_doc.get("dosage_and_administration") or []) if isinstance(v, str)
    )
    pediatric_raw = _first_text(label_doc, "pediatric_use", 320)
    pediatric_clean = _strip_section_heading(pediatric_raw, r"^(?:8\.4\s+)?pediatric\s+use\b")
    return {
        "spl_set_id": set_id,
        "fda_label_url": dailymed_url,
        "effective_time": label_doc.get("effective_time"),
        "indications_and_usage": _first_text(label_doc, "indications_and_usage", 450),
        "dosage_and_administration": _first_text(label_doc, "dosage_and_administration", 400),
        "pediatric_use": pediatric_clean,
        "max_daily_dose": extract_max_daily_dose(raw_dosage_full),
        "elimination_half_life": extract_half_life(raw_pk_full),
        "bioavailability": extract_bioavailability(raw_pk_full),
        "mechanism_of_action": _first_text(label_doc, "mechanism_of_action", 450),
        "clinical_pharmacology": _first_text(label_doc, "clinical_pharmacology", 450),
        "contraindications": _first_text(label_doc, "contraindications", 400),
        "warnings": _first_text(label_doc, "boxed_warning", 400)
        or _first_text(label_doc, "warnings_and_cautions", 400)
        or _first_text(label_doc, "warnings", 400),
        "drug_interactions_summary": _truncate_clean(raw_inter_full, 480) if raw_inter_full else None,
        "drug_interactions_raw": raw_inter_full[:6000],
        "adverse_reactions_label": _first_text(label_doc, "adverse_reactions", 400),
        "substance_name": (openfda.get("substance_name") or [None])[0],
        "generic_names": [clean_title(g) for g in (openfda.get("generic_name") or [])[:4]],
        "brand_names": [clean_title(b) for b in (openfda.get("brand_name") or [])[:6] if len(b) <= 60],
        "routes": [clean_title(r) for r in (openfda.get("route") or [])[:4]],
        "rxcui": [str(x).strip() for x in (openfda.get("rxcui") or [])[:6]],
        "product_type": [str(x).upper() for x in (openfda.get("product_type") or [])[:2]],
        "pharm_class_epc": sorted({clean_pharm_class(x) for x in (openfda.get("pharm_class_epc") or [])}),
        "pharm_class_moa": sorted({clean_pharm_class(x) for x in (openfda.get("pharm_class_moa") or [])}),
        "pharm_class_pe": sorted({clean_pharm_class(x) for x in (openfda.get("pharm_class_pe") or [])}),
        "pharm_class_cs": sorted({clean_pharm_class(x) for x in (openfda.get("pharm_class_cs") or [])}),
    }


def scan_local_drug_labels(label_source: Path) -> tuple[dict[str, dict[str, Any]], int]:
    """Streaming-scan file lokal OpenFDA drug-label-*.json dan pilih monograf SPL terlengkap per UNII."""
    if not label_source.exists():
        return {}, 0
    files = (
        sorted(label_source.glob("drug-label-*.json"))
        if label_source.is_dir()
        else [label_source]
    )
    if not files:
        return {}, 0

    best_by_unii: dict[str, tuple[int, dict[str, Any]]] = {}
    scanned = 0
    for fpath in files:
        for doc in iter_openfda_results(fpath):
            scanned += 1
            openfda = doc.get("openfda") or {}
            uniis = openfda.get("unii") or []
            subs = openfda.get("substance_name") or []
            # Pilih produk single-ingredient dengan UNII tunggal yang jelas
            if len(uniis) != 1:
                continue
            unii = str(uniis[0]).strip().upper()
            if not unii or (len(subs) > 1):
                continue
            score = _label_richness_score(doc)
            prev = best_by_unii.get(unii)
            if prev is None or score > prev[0]:
                best_by_unii[unii] = (score, summarize_label_doc(doc))

    return {u: rec for u, (_, rec) in best_by_unii.items()}, scanned


def build_interaction_regex(known_substances: dict[str, dict[str, str]]) -> re.Pattern[str] | None:
    # Pilih nama substansi cukup panjang (>= 5 huruf) agar bebas false positive kata umum
    terms = sorted(
        (k for k in known_substances.keys() if len(k) >= 5 and re.fullmatch(r"[a-z][a-z0-9 -]+", k)),
        key=len,
        reverse=True,
    )
    if not terms:
        return None
    # Batasi 400 zat terpopuler agar regex tetap kilat
    pattern_str = r"\b(" + "|".join(re.escape(t) for t in terms[:400]) + r")\b"
    return re.compile(pattern_str, re.I)


def extract_label_interactions_fast(
    interaction_text: str,
    self_names: set[str],
    self_unii: str,
    known_substances: dict[str, dict[str, str]],
    mega_regex: re.Pattern[str] | None,
) -> list[dict[str, str]]:
    if not interaction_text or mega_regex is None:
        return []

    found: dict[str, dict[str, str]] = {}
    sentences = re.split(r"(?<=[.!?])\s+|\n+", interaction_text)
    for sent in sentences:
        if len(sent) < 20:
            continue
        matches = mega_regex.findall(sent)
        if not matches:
            continue
        clean_sent = _truncate_clean(sent, max_len=280)
        sev = _classify_severity(clean_sent)
        for m in matches:
            norm = m.lower()
            if norm in self_names:
                continue
            meta = known_substances.get(norm)
            if not meta:
                continue
            if self_unii and meta["unii"] == self_unii:
                continue
            key = meta["unii"] or norm
            if key not in found:
                found[key] = {
                    "interacting_substance": meta["display_name"],
                    "interacting_unii": meta["unii"],
                    "severity": sev,
                    "description": clean_sent,
                    "source": "OpenFDA Drug Label (SPL)",
                }
            if len(found) >= 10:
                return list(found.values())
    return list(found.values())


async def fetch_single_label(
    client: httpx.AsyncClient,
    unii: str,
    semaphore: asyncio.Semaphore,
    generic_name: str | None = None,
) -> dict[str, Any] | None:
    """Mengambil monograf SPL terkaya dari OpenFDA drug/label API (memprioritaskan Rx + drug_interactions)."""
    async with semaphore:
        queries = [
            f'openfda.unii:"{unii}" AND openfda.product_type:"HUMAN PRESCRIPTION DRUG" AND _exists_:drug_interactions',
            f'openfda.unii:"{unii}" AND _exists_:drug_interactions',
            f'openfda.unii:"{unii}"',
        ]
        if generic_name:
            g_upper = generic_name.strip().upper().replace('"', "")
            queries.extend(
                [
                    f'openfda.generic_name:"{g_upper}" AND openfda.product_type:"HUMAN PRESCRIPTION DRUG" AND _exists_:drug_interactions',
                    f'openfda.substance_name:"{g_upper}" AND _exists_:drug_interactions',
                ]
            )

        best_doc: dict[str, Any] | None = None
        best_score = -1
        merged_pc: dict[str, set[str]] = {
            "pharm_class_epc": set(),
            "pharm_class_moa": set(),
            "pharm_class_pe": set(),
            "pharm_class_cs": set(),
        }

        for idx, q in enumerate(queries):
            try:
                resp = await client.get(OPENFDA_LABEL_API, params={"search": q, "limit": 5})
                if resp.status_code == 200:
                    results = resp.json().get("results") or []
                    for cand in results:
                        ofda = cand.get("openfda") or {}
                        # Hindari mengambil label kombinasi untuk obat tunggal jika hanya mencari via nama generik
                        if idx >= 3 and len(ofda.get("substance_name") or []) > 1:
                            continue
                        for pk in merged_pc:
                            for val in ofda.get(pk) or []:
                                merged_pc[pk].add(val)
                        sc = _label_richness_score(cand)
                        if sc > best_score:
                            best_score = sc
                            best_doc = cand
                    # Cukup berhenti jika sudah dapat label Rx kaya lengkap dengan kelas farmakologi
                    if best_score >= 22 and any(merged_pc.values()):
                        break
                elif resp.status_code == 429:
                    await asyncio.sleep(1.5)
            except httpx.HTTPError:
                continue

        if best_doc is not None:
            ofda = dict(best_doc.get("openfda") or {})
            for pk, vals in merged_pc.items():
                if vals and not ofda.get(pk):
                    ofda[pk] = sorted(vals)
            best_doc = {**best_doc, "openfda": ofda}
        return best_doc


async def fetch_atc_from_rxclass(
    client: httpx.AsyncClient,
    rxcui: str,
    semaphore: asyncio.Semaphore,
) -> list[dict[str, str]]:
    async with semaphore:
        try:
            resp = await client.get(RXCLASS_ATC_API, params={"rxcui": rxcui, "relaSource": "ATC"})
            if resp.status_code != 200:
                return []
            infos = resp.json().get("rxclassDrugInfoList", {}).get("rxclassDrugInfo", [])
            seen: set[str] = set()
            out: list[dict[str, str]] = []
            for info in infos:
                concept = info.get("rxclassMinConceptItem") or {}
                cid = str(concept.get("classId", "")).strip().upper()
                cname = str(concept.get("className", "")).strip()
                if cid and cid not in seen:
                    seen.add(cid)
                    out.append({"code": cid, "label": cname})
            return out[:4]
        except httpx.HTTPError:
            return []


async def fetch_pharm_classes_from_rxclass(
    client: httpx.AsyncClient,
    drug_name: str,
    semaphore: asyncio.Semaphore,
) -> dict[str, list[str]]:
    """Mengambil kelas farmakologi resmi FDA (EPC, MoA, PE, CS) dari NIH RxClass untuk zat aktif tunggal."""
    type_map = {"EPC": "epc", "MOA": "moa", "PE": "pe", "CHEM": "cs"}
    async with semaphore:
        for rela_source in ("FDASPL", "MEDRT"):
            try:
                resp = await client.get(
                    RXCLASS_BY_NAME_API,
                    params={"drugName": drug_name, "relaSource": rela_source},
                )
                if resp.status_code != 200:
                    continue
                infos = resp.json().get("rxclassDrugInfoList", {}).get("rxclassDrugInfo", [])
                found: dict[str, set[str]] = {"epc": set(), "moa": set(), "pe": set(), "cs": set()}
                for info in infos:
                    concept = info.get("rxclassMinConceptItem") or {}
                    ctype = str(concept.get("classType", "")).strip().upper()
                    cname = str(concept.get("className", "")).strip()
                    dest = type_map.get(ctype)
                    if dest and cname:
                        found[dest].add(cname)
                if any(found.values()):
                    return {k: sorted(v) for k, v in found.items()}
            except httpx.HTTPError:
                continue
    return {"epc": [], "moa": [], "pe": [], "cs": []}


async def fetch_wikidata_metadata_batch(
    client: httpx.AsyncClient,
    uniis: list[str],
    chunk_size: int = 100,
) -> dict[str, dict[str, Any]]:
    """Mengambil CAS, DrugBank ID, WHO ATC, dan DBpedia URI dari Wikidata SPARQL berdasarkan FDA UNII."""
    merged: dict[str, dict[str, Any]] = {}
    for start in range(0, len(uniis), chunk_size):
        chunk = [u for u in uniis[start : start + chunk_size] if re.fullmatch(r"[A-Z0-9]{10}", u)]
        if not chunk:
            continue
        values_str = " ".join(f'"{u}"' for u in chunk)
        query = f"""
SELECT ?unii ?cas ?drugbank ?atc ?article WHERE {{
  VALUES ?unii {{ {values_str} }}
  ?item wdt:P652 ?unii .
  OPTIONAL {{ ?item wdt:P231 ?cas . }}
  OPTIONAL {{ ?item wdt:P715 ?drugbank . }}
  OPTIONAL {{ ?item wdt:P267 ?atc . }}
  OPTIONAL {{
    ?article schema:about ?item ;
             schema:isPartOf <https://en.wikipedia.org/> .
  }}
}}
"""
        for attempt in range(3):
            try:
                resp = await client.post(
                    WIKIDATA_SPARQL_API,
                    data={"query": query},
                    headers={
                        "Accept": "application/sparql-results+json",
                        "User-Agent": "MediFinder-Semantic-Catalog/2.1 (academic drug knowledge graph)",
                    },
                )
                if resp.status_code == 200:
                    bindings = resp.json().get("results", {}).get("bindings", [])
                    for row in bindings:
                        u = row.get("unii", {}).get("value", "").strip().upper()
                        if not u:
                            continue
                        rec = merged.setdefault(
                            u,
                            {
                                "cas_number": None,
                                "drugbank_id": None,
                                "drugbank_url": None,
                                "dbpedia_uri": None,
                                "atc_codes": [],
                            },
                        )
                        cas = row.get("cas", {}).get("value", "").strip()
                        if cas and not rec["cas_number"]:
                            rec["cas_number"] = cas
                        db_id = row.get("drugbank", {}).get("value", "").strip().upper()
                        if db_id and not rec["drugbank_id"]:
                            rec["drugbank_id"] = db_id
                            rec["drugbank_url"] = f"https://go.drugbank.com/drugs/{db_id}"
                        atc = row.get("atc", {}).get("value", "").strip().upper()
                        if atc and atc not in rec["atc_codes"]:
                            rec["atc_codes"].append(atc)
                        article = row.get("article", {}).get("value", "").strip()
                        if article and "/wiki/" in article and not rec["dbpedia_uri"]:
                            title = article.split("/wiki/", 1)[1]
                            rec["dbpedia_uri"] = f"http://dbpedia.org/resource/{title}"
                    break
                if resp.status_code in (429, 502, 503, 504):
                    await asyncio.sleep(2.0 * (attempt + 1))
                else:
                    break
            except httpx.HTTPError:
                await asyncio.sleep(1.5 * (attempt + 1))
        await asyncio.sleep(0.25)
    return merged


async def fetch_openfda_labels_batched(
    client: httpx.AsyncClient,
    uniis: list[str],
    concurrency: int = 3,
    batch_size: int = 10,
) -> dict[str, dict[str, Any]]:
    """Mengambil monograf SPL OpenFDA secara hemat kuota: batch OR dulu, fallback per-UNII hanya jika batch >100."""
    best_by_unii: dict[str, tuple[int, dict[str, Any]]] = {}
    need_single: list[str] = []
    sem = asyncio.Semaphore(concurrency)

    def _consider_doc(target_set: set[str], doc: dict[str, Any]) -> None:
        ofda = doc.get("openfda") or {}
        doc_uniis = [str(x).strip().upper() for x in (ofda.get("unii") or [])]
        doc_subs = ofda.get("substance_name") or []
        if len(doc_uniis) != 1 or len(doc_subs) > 1:
            return
        u = doc_uniis[0]
        if u not in target_set:
            return
        sc = _label_richness_score(doc)
        prev = best_by_unii.get(u)
        if prev is None or sc > prev[0]:
            best_by_unii[u] = (sc, summarize_label_doc(doc))

    async def _fetch_chunk(chunk: list[str]) -> list[str]:
        chunk_set = set(chunk)
        q = "openfda.unii:(" + " OR ".join(f'"{u}"' for u in chunk) + ")"
        async with sem:
            for attempt in range(3):
                try:
                    resp = await client.get(OPENFDA_LABEL_API, params={"search": q, "limit": 100})
                    if resp.status_code == 200:
                        payload = resp.json()
                        total = int(payload.get("meta", {}).get("results", {}).get("total", 0))
                        for doc in payload.get("results") or []:
                            _consider_doc(chunk_set, doc)
                        if total > 100:
                            return [u for u in chunk if u not in best_by_unii]
                        return []
                    if resp.status_code == 404:
                        return []
                    if resp.status_code == 429:
                        await asyncio.sleep(2.0 * (attempt + 1))
                        continue
                    return []
                except httpx.HTTPError:
                    await asyncio.sleep(1.0 * (attempt + 1))
            return []

    chunks = [uniis[i : i + batch_size] for i in range(0, len(uniis), batch_size)]
    overflow_lists = await asyncio.gather(*(_fetch_chunk(ch) for ch in chunks))
    for lst in overflow_lists:
        need_single.extend(lst)

    if need_single:
        print(f"  - Fallback single-UNII OpenFDA untuk {len(need_single)} zat (dari batch >100 hasil)...")

        async def _fetch_one(u: str) -> None:
            q_rx = f'openfda.unii:"{u}" AND openfda.product_type:"HUMAN PRESCRIPTION DRUG"'
            q_any = f'openfda.unii:"{u}"'
            async with sem:
                for q in (q_rx, q_any):
                    try:
                        resp = await client.get(OPENFDA_LABEL_API, params={"search": q, "limit": 5})
                        if resp.status_code == 200:
                            for doc in resp.json().get("results") or []:
                                _consider_doc({u}, doc)
                            if u in best_by_unii:
                                return
                        elif resp.status_code == 429:
                            await asyncio.sleep(2.0)
                    except httpx.HTTPError:
                        continue

        await asyncio.gather(*(_fetch_one(u) for u in need_single))

    return {u: rec for u, (_, rec) in best_by_unii.items()}


async def run_enrichment(
    curated_path: Path,
    openfda_path: Path,
    local_labels_path: Path | None,
    cache_path: Path,
    max_api_enrich: int,
    max_atc_enrich: int,
    refresh_curated: bool,
    enrich_wikidata: bool,
    concurrency: int,
) -> int:
    t0 = time.time()
    curated: list[dict[str, Any]] = json.loads(curated_path.read_text(encoding="utf-8"))
    openfda_doc: dict[str, Any] = (
        json.loads(openfda_path.read_text(encoding="utf-8"))
        if openfda_path.exists()
        else {"meta": {}, "substances": []}
    )
    openfda_subs: list[dict[str, Any]] = openfda_doc.get("substances", [])

    # 1. Scan file lokal OpenFDA drug-label-*.json (instan, ribuan SPL offline!)
    local_labels: dict[str, dict[str, Any]] = {}
    scanned_local = 0
    if local_labels_path and local_labels_path.exists():
        local_labels, scanned_local = scan_local_drug_labels(local_labels_path)
        print(f"Scan lokal drug-label selesai: {scanned_local} SPL dipindai -> {len(local_labels)} UNII unik.")

    # 2. Gabungkan zat baru dari drug-label lokal yang belum ada di openfda_catalog.json
    existing_uniis = {
        (s.get("unii") or "").strip().upper() for s in openfda_subs if s.get("unii")
    }
    curated_uniis = {
        ((d.get("external_links") or {}).get("unii") or "").strip().upper() for d in curated
    }
    added_from_label = 0
    for unii, lbl in local_labels.items():
        if unii in existing_uniis or unii in curated_uniis:
            continue
        raw_name = lbl.get("substance_name") or (lbl.get("generic_names") or [None])[0]
        if not raw_name:
            continue
        disp = clean_title(str(raw_name))
        is_otc_only = bool(lbl.get("product_type")) and all("OTC" in pt for pt in lbl["product_type"])
        openfda_subs.append(
            {
                "drug_id": f"fda-{slugify(disp)}",
                "unii": unii,
                "rxcui": lbl.get("rxcui") or [],
                "nui": [],
                "substance_name": disp,
                "generic_names": lbl.get("generic_names") or [disp],
                "brand_names": lbl.get("brand_names") or [],
                "routes": lbl.get("routes") or [],
                "requires_prescription": not is_otc_only,
                "indications": [],
                "pharmacologic_classes": {
                    "epc": lbl.get("pharm_class_epc") or [],
                    "moa": lbl.get("pharm_class_moa") or [],
                    "pe": lbl.get("pharm_class_pe") or [],
                    "cs": lbl.get("pharm_class_cs") or [],
                },
                "faers_safety_profile": None,
            }
        )
        existing_uniis.add(unii)
        added_from_label += 1

    # Deduplikasi drug_id jika ada bentrok slug
    seen_ids: set[str] = set()
    for s in openfda_subs:
        did = s["drug_id"]
        if did in seen_ids:
            s["drug_id"] = f"{did}-{s['unii'].lower()[:4]}"
        seen_ids.add(s["drug_id"])

    # 3. Muat cache API sebelumnya + lengkapi via API hanya jika masih diperlukan
    cache: dict[str, Any] = {}
    if cache_path.exists():
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            cache = {}

    # Isi cache dari local_labels (prioritas bila local_labels lebih kaya atau membawa field PK/pediatric baru)
    for u, lbl in local_labels.items():
        prev = cache.get(u) or {}
        prev_lbl = prev.get("label")
        has_new_meta = any(
            lbl.get(k) and not (prev_lbl or {}).get(k)
            for k in ("pediatric_use", "max_daily_dose", "elimination_half_life", "bioavailability")
        )
        if (
            not prev_lbl
            or (lbl.get("drug_interactions_raw") and not prev_lbl.get("drug_interactions_raw"))
            or has_new_meta
        ):
            if prev_lbl:
                merged_lbl = {**prev_lbl, **{k: v for k, v in lbl.items() if v is not None}}
            else:
                merged_lbl = lbl
            prev["label"] = merged_lbl
            cache[u] = prev

    # Pemetaan alias generik Indonesia -> nama standar FDA untuk fallback query OpenFDA drug/label
    curated_fda_name_map = {
        "paracetamol": "ACETAMINOPHEN",
        "paracetamol + kafein": "ACETAMINOPHEN",
        "asam mefenamat": "MEFENAMIC ACID",
        "natrium diklofenak": "DICLOFENAC SODIUM",
        "amoxicillin + asam klavulanat": "AMOXICILLIN",
        "glibenclamide": "GLYBURIDE",
        "salbutamol": "ALBUTEROL",
        "antasida doen (aluminium hidroksida + magnesium hidroksida)": "ALUMINUM HYDROXIDE",
    }

    # 3a-0. Perkaya CAS, DrugBank ID, WHO ATC, dan DBpedia URI dari Wikidata SPARQL secara batch
    if enrich_wikidata:
        wd_targets = sorted(
            {
                str(sub.get("unii") or "").strip().upper()
                for sub in openfda_subs
                if sub.get("unii") and not (cache.get(str(sub.get("unii")).strip().upper()) or {}).get("wikidata_checked")
            }
        )
        if wd_targets:
            print(f"Mengambil CAS / DrugBank / ATC / DBpedia dari Wikidata SPARQL untuk {len(wd_targets)} UNII...")
            async with httpx.AsyncClient(timeout=35.0) as client:
                wd_map = await fetch_wikidata_metadata_batch(client, wd_targets, chunk_size=100)
            wd_hits = 0
            for u in wd_targets:
                prev = cache.get(u) or {}
                prev["wikidata_checked"] = True
                if u in wd_map:
                    prev["wikidata"] = wd_map[u]
                    wd_hits += 1
                cache[u] = prev
            print(f"  - Wikidata cocok: {wd_hits}/{len(wd_targets)} UNII")

    if max_api_enrich > 0 or refresh_curated:
        curated_to_fetch: list[tuple[str, str | None, str | None]] = []
        seen_u: set[str] = set()
        for d in curated:
            ext = d.get("external_links") or {}
            u = str(ext.get("unii") or "").strip().upper()
            if u and u not in seen_u:
                seen_u.add(u)
                gname = curated_fda_name_map.get(d["generic_name"].lower(), d["generic_name"])
                need_refresh = refresh_curated or not d.get("fda_label") or not any(
                    (d.get("pharmacologic_classes") or {}).get(k) for k in ("epc", "moa", "pe", "cs")
                )
                if need_refresh:
                    curated_to_fetch.append((u, str(ext.get("rxcui")) if ext.get("rxcui") else None, gname))

        openfda_missing_uniis: list[str] = []
        for sub in openfda_subs:
            u = str(sub.get("unii") or "").strip().upper()
            if not u or u in seen_u:
                continue
            seen_u.add(u)
            rec = cache.get(u) or {}
            has_lbl = bool(sub.get("fda_label") or rec.get("label"))
            if not has_lbl and not rec.get("openfda_api_checked"):
                openfda_missing_uniis.append(u)
                if len(openfda_missing_uniis) >= max_api_enrich:
                    break

        if curated_to_fetch:
            print(f"Mengambil API OpenFDA drug/label & RxClass untuk {len(curated_to_fetch)} obat terkurasi...")
            sem = asyncio.Semaphore(concurrency)
            async with httpx.AsyncClient(
                timeout=25.0,
                headers={"User-Agent": "MediFinder-Semantic-Catalog/2.1"},
            ) as client:
                async def _fetch_pair(u: str, rxc: str | None, gname: str | None) -> tuple[str, dict[str, Any]]:
                    label_doc = await fetch_single_label(client, u, sem, generic_name=gname)
                    atc_classes = await fetch_atc_from_rxclass(client, rxc, sem) if rxc else []
                    return u, {
                        "label": summarize_label_doc(label_doc) if label_doc else None,
                        "rxclass_atc": atc_classes,
                    }

                results = await asyncio.gather(*(_fetch_pair(u, rxc, gname) for u, rxc, gname in curated_to_fetch))
                for u, rec in results:
                    prev = cache.get(u) or {}
                    if rec.get("label"):
                        prev["label"] = rec["label"]
                    if rec.get("rxclass_atc"):
                        prev["rxclass_atc"] = rec["rxclass_atc"]
                    cache[u] = prev

        if openfda_missing_uniis:
            print(f"Mengambil monograf OpenFDA drug/label (batch hemat kuota) untuk {len(openfda_missing_uniis)} zat OpenFDA...")
            async with httpx.AsyncClient(
                timeout=30.0,
                headers={"User-Agent": "MediFinder-Semantic-Catalog/2.1"},
            ) as client:
                batch_labels = await fetch_openfda_labels_batched(
                    client,
                    openfda_missing_uniis,
                    concurrency=min(max(concurrency, 2), 4),
                    batch_size=10,
                )
            for u in openfda_missing_uniis:
                prev = cache.get(u) or {}
                prev["openfda_api_checked"] = True
                if u in batch_labels:
                    prev["label"] = batch_labels[u]
                cache[u] = prev
            print(f"  - Monograf SPL baru ditemukan via API: {len(batch_labels)}/{len(openfda_missing_uniis)} zat")

    # 3b. Perkaya WHO ATC dari NIH RxClass untuk entri openfda_catalog.json yang belum punya atc_classes
    if max_atc_enrich > 0:
        atc_targets: list[tuple[str, str]] = []
        seen_atc_u: set[str] = set()
        for sub in openfda_subs:
            if len(atc_targets) >= max_atc_enrich:
                break
            u = str(sub.get("unii") or "").strip().upper()
            rxc_list = sub.get("rxcui") or []
            if not u or not rxc_list or u in seen_atc_u:
                continue
            rec_u = cache.get(u) or {}
            if (
                sub.get("atc_classes")
                or rec_u.get("rxclass_atc")
                or (rec_u.get("wikidata") or {}).get("atc_codes")
            ):
                continue
            seen_atc_u.add(u)
            atc_targets.append((u, str(rxc_list[0])))

        if atc_targets:
            print(f"Mengambil klasifikasi WHO ATC (NIH RxClass) untuk {len(atc_targets)} zat OpenFDA...")
            sem_atc = asyncio.Semaphore(min(max(concurrency, 6), 10))
            async with httpx.AsyncClient(
                timeout=20.0,
                headers={"User-Agent": "MediFinder-Semantic-Catalog/2.0"},
            ) as client:
                async def _fetch_atc(u: str, rxc: str) -> tuple[str, list[dict[str, str]]]:
                    return u, await fetch_atc_from_rxclass(client, rxc, sem_atc)

                atc_results = await asyncio.gather(*(_fetch_atc(u, rxc) for u, rxc in atc_targets))
                fetched_atc = 0
                for u, atc_list in atc_results:
                    prev = cache.get(u) or {}
                    prev["rxclass_atc"] = atc_list
                    cache[u] = prev
                    if atc_list:
                        fetched_atc += 1
                print(f"  - Berhasil memetakan WHO ATC baru: {fetched_atc}/{len(atc_targets)} zat")

    # 3c. Lengkapi kelas farmakologi resmi FDA (FDASPL/MEDRT) dari NIH RxClass untuk obat terkurasi yang masih kosong
    curated_missing_pc = [
        d for d in curated
        if not any((d.get("pharmacologic_classes") or {}).get(k) for k in ("epc", "moa", "pe", "cs"))
    ]
    if curated_missing_pc:
        sem_pc = asyncio.Semaphore(min(max(concurrency, 5), 8))
        async with httpx.AsyncClient(
            timeout=20.0,
            headers={"User-Agent": "MediFinder-Semantic-Catalog/2.0"},
        ) as client:
            async def _fetch_pc(item: dict[str, Any]) -> tuple[str, dict[str, list[str]]]:
                base_name = curated_fda_name_map.get(item["generic_name"].lower(), item["generic_name"])
                # Gunakan nama zat dasar (hapus garam seperti Sodium/Calcium) agar tepat sasaran di RxClass
                query_name = base_name.replace(" SODIUM", "").replace(" CALCIUM", "").strip()
                return item["drug_id"], await fetch_pharm_classes_from_rxclass(client, query_name, sem_pc)

            pc_results = await asyncio.gather(*(_fetch_pc(d) for d in curated_missing_pc))
            pc_by_id = dict(pc_results)
            for d in curated:
                fetched = pc_by_id.get(d["drug_id"])
                if fetched and any(fetched.values()):
                    pc = d.setdefault("pharmacologic_classes", {"epc": [], "moa": [], "pe": [], "cs": []})
                    for k in ("epc", "moa", "pe", "cs"):
                        pc[k] = sorted(set((pc.get(k) or []) + fetched.get(k, [])))

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")

    # 4. Bangun kamus substansi + mega-regex untuk ekstraksi interaksi resmi dari SPL
    known_substances: dict[str, dict[str, str]] = {}
    for d in curated:
        ext = d.get("external_links") or {}
        u = str(ext.get("unii", ""))
        known_substances[d["generic_name"].lower()] = {"display_name": d["generic_name"], "unii": u}
        for ing in d.get("active_ingredients", []):
            known_substances[ing["name"].lower()] = {"display_name": ing["name"], "unii": u}
    for alias, disp, u in [
        ("acetaminophen", "Paracetamol (Acetaminophen)", "362O9ITL9D"),
        ("warfarin", "Warfarin", "6153CWM0CL"),
        ("aspirin", "Aspirin", "R16CO5Y76E"),
        ("clopidogrel", "Clopidogrel", "08I79HTP27"),
        ("digoxin", "Digoxin", "73K4184T59"),
        ("lithium", "Lithium", "9FN79X2M3F"),
        ("methotrexate", "Methotrexate", "YL5FZ2Y5U1"),
        ("cyclosporine", "Cyclosporine", "83HN0GTJ6D"),
        ("tacrolimus", "Tacrolimus", "WM0HAQ4WNM"),
        ("simvastatin", "Simvastatin", "AGG2FN16EV"),
        ("atorvastatin", "Atorvastatin", "48A5M73Z4Q"),
        ("rifampin", "Rifampin", "VJT6J7R4TR"),
        ("ketoconazole", "Ketoconazole", "R9400W927I"),
        ("fluconazole", "Fluconazole", "8VZV102JFY"),
        ("phenytoin", "Phenytoin", "6158TKW0C5"),
        ("carbamazepine", "Carbamazepine", "33CM23913M"),
        ("theophylline", "Theophylline", "0I55128JYK"),
        ("caffeine", "Kafein (Caffeine)", "3G6A5W338E"),
        ("alcohol", "Etanol (Alkohol)", "3K9958V90M"),
        ("glyburide", "Glibenclamide (Glyburide)", "SX6K58TVWC"),
        ("diclofenac", "Natrium Diklofenak", "QTG126297Q"),
        ("albuterol", "Salbutamol (Albuterol)", "021SEF3731"),
    ]:
        known_substances.setdefault(alias, {"display_name": disp, "unii": u})
    for sub in openfda_subs[:400]:
        known_substances.setdefault(
            sub["substance_name"].lower(),
            {"display_name": sub["substance_name"], "unii": sub.get("unii") or ""},
        )
    mega_regex = build_interaction_regex(known_substances)

    # 5. Terapkan pada obat Indonesia & seluruh openfda_catalog.json
    total_label_interactions = 0

    for d in curated:
        ext = d.get("external_links") or {}
        u = str(ext.get("unii") or "").strip().upper()
        lbl = (cache.get(u) or {}).get("label")
        if not lbl:
            total_label_interactions += len((d.get("fda_label") or {}).get("label_interactions") or [])
            continue
        self_names = {d["generic_name"].lower()} | {
            ing["name"].lower() for ing in d.get("active_ingredients", [])
        }
        g_low = d["generic_name"].lower()
        if "paracetamol" in g_low:
            self_names.add("acetaminophen")
        if "glibenclamide" in g_low:
            self_names.add("glyburide")
        if "diklofenak" in g_low:
            self_names.add("diclofenac")
        if "salbutamol" in g_low:
            self_names.add("albuterol")

        lbl_inters = extract_label_interactions_fast(
            lbl.get("drug_interactions_raw", ""),
            self_names=self_names,
            self_unii=u,
            known_substances=known_substances,
            mega_regex=mega_regex,
        )
        prev_lbl = d.get("fda_label") or {}
        if not lbl_inters and prev_lbl.get("label_interactions"):
            lbl_inters = prev_lbl["label_interactions"]
        total_label_interactions += len(lbl_inters)
        d["fda_label"] = {
            "spl_set_id": lbl.get("spl_set_id") or prev_lbl.get("spl_set_id"),
            "fda_label_url": lbl.get("fda_label_url") or prev_lbl.get("fda_label_url"),
            "mechanism_of_action": lbl.get("mechanism_of_action") or prev_lbl.get("mechanism_of_action"),
            "clinical_pharmacology": lbl.get("clinical_pharmacology") or prev_lbl.get("clinical_pharmacology"),
            "contraindications": lbl.get("contraindications") or prev_lbl.get("contraindications"),
            "warnings": lbl.get("warnings") or prev_lbl.get("warnings"),
            "drug_interactions_summary": lbl.get("drug_interactions_summary") or prev_lbl.get("drug_interactions_summary"),
            "label_interactions": lbl_inters,
        }
        pc = d.setdefault("pharmacologic_classes", {"epc": [], "moa": [], "pe": [], "cs": []})
        for ks, kl in [("epc", "pharm_class_epc"), ("moa", "pharm_class_moa"), ("pe", "pharm_class_pe"), ("cs", "pharm_class_cs")]:
            merged_vals = sorted(set((pc.get(ks) or []) + (lbl.get(kl) or [])))
            pc[ks] = merged_vals

    curated_path.write_text(json.dumps(curated, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    for sub in openfda_subs:
        u = str(sub.get("unii") or "").strip().upper()
        rec = cache.get(u) or {}
        wd = rec.get("wikidata") or {}
        if wd.get("cas_number") and not sub.get("cas_number"):
            sub["cas_number"] = wd["cas_number"]
        if wd.get("drugbank_id") and not sub.get("drugbank_id"):
            sub["drugbank_id"] = wd["drugbank_id"]
            sub["drugbank_url"] = wd.get("drugbank_url") or f"https://go.drugbank.com/drugs/{wd['drugbank_id']}"
        if wd.get("dbpedia_uri") and not sub.get("dbpedia_uri"):
            sub["dbpedia_uri"] = wd["dbpedia_uri"]

        rx_atc = rec.get("rxclass_atc") or []
        wd_atc_codes = wd.get("atc_codes") or []
        if rx_atc:
            sub["atc_classes"] = rx_atc
            for ac in rx_atc:
                if is_valid_atc_code(ac.get("code")):
                    sub["atc_code"] = ac["code"]
                    break
        elif wd_atc_codes and not sub.get("atc_classes"):
            sub["atc_classes"] = [{"code": c, "label": c} for c in wd_atc_codes[:4]]
            for c in wd_atc_codes:
                if is_valid_atc_code(c):
                    sub["atc_code"] = c
                    break
        elif wd_atc_codes and not sub.get("atc_code"):
            for c in wd_atc_codes:
                if is_valid_atc_code(c):
                    sub["atc_code"] = c
                    break

        lbl = rec.get("label")
        if not lbl:
            # Ekstrak fallback max_daily_dose / PK dari fda_label yang sudah ada di katalog bila ada
            existing_lbl = sub.get("fda_label") or {}
            if existing_lbl:
                if not existing_lbl.get("max_daily_dose"):
                    existing_lbl["max_daily_dose"] = extract_max_daily_dose(
                        existing_lbl.get("dosage_and_administration")
                    )
                if not existing_lbl.get("elimination_half_life"):
                    existing_lbl["elimination_half_life"] = extract_half_life(
                        existing_lbl.get("clinical_pharmacology")
                    )
                if not existing_lbl.get("bioavailability"):
                    existing_lbl["bioavailability"] = extract_bioavailability(
                        existing_lbl.get("clinical_pharmacology")
                    )
            total_label_interactions += len(existing_lbl.get("label_interactions") or [])
            continue
        self_names = {sub["substance_name"].lower()} | {g.lower() for g in sub.get("generic_names", [])}
        lbl_inters = extract_label_interactions_fast(
            lbl.get("drug_interactions_raw", ""),
            self_names=self_names,
            self_unii=u,
            known_substances=known_substances,
            mega_regex=mega_regex,
        )
        total_label_interactions += len(lbl_inters)
        dosage_text = lbl.get("dosage_and_administration")
        clin_pharm_text = lbl.get("clinical_pharmacology")
        max_daily = lbl.get("max_daily_dose") or extract_max_daily_dose(dosage_text)
        half_life = lbl.get("elimination_half_life") or extract_half_life(clin_pharm_text)
        bioavail = lbl.get("bioavailability") or extract_bioavailability(clin_pharm_text)
        sub["fda_label"] = {
            "spl_set_id": lbl.get("spl_set_id"),
            "fda_label_url": lbl.get("fda_label_url"),
            "indications_and_usage": lbl.get("indications_and_usage"),
            "dosage_and_administration": dosage_text,
            "pediatric_use": lbl.get("pediatric_use"),
            "max_daily_dose": max_daily,
            "elimination_half_life": half_life,
            "bioavailability": bioavail,
            "mechanism_of_action": lbl.get("mechanism_of_action"),
            "clinical_pharmacology": clin_pharm_text,
            "contraindications": lbl.get("contraindications"),
            "warnings": lbl.get("warnings"),
            "drug_interactions_summary": lbl.get("drug_interactions_summary"),
            "label_interactions": lbl_inters,
        }
        if half_life:
            sub["elimination_half_life"] = half_life
        if bioavail:
            sub["bioavailability"] = bioavail
        pc = sub.setdefault("pharmacologic_classes", {"epc": [], "moa": [], "pe": [], "cs": []})
        for ks, kl in [("epc", "pharm_class_epc"), ("moa", "pharm_class_moa"), ("pe", "pharm_class_pe"), ("cs", "pharm_class_cs")]:
            merged_vals = sorted(set((pc.get(ks) or []) + (lbl.get(kl) or [])))
            pc[ks] = merged_vals

    curated_enriched = sum(1 for d in curated if d.get("fda_label"))
    openfda_enriched = sum(1 for s in openfda_subs if s.get("fda_label"))
    atc_enriched = sum(1 for s in openfda_subs if s.get("atc_classes") or s.get("atc_code"))
    cas_enriched = sum(1 for s in openfda_subs if s.get("cas_number"))
    drugbank_enriched = sum(1 for s in openfda_subs if s.get("drugbank_id"))
    pk_enriched = sum(1 for s in openfda_subs if s.get("elimination_half_life") or s.get("bioavailability"))

    openfda_doc["meta"]["exported_substances"] = len(openfda_subs)
    if scanned_local > 0:
        openfda_doc["meta"]["added_from_local_drug_label"] = added_from_label
        openfda_doc["meta"]["local_spl_scanned"] = scanned_local
    openfda_doc["meta"]["drug_label_enriched"] = openfda_enriched
    openfda_doc["meta"]["atc_enriched"] = atc_enriched
    openfda_doc["meta"]["cas_enriched"] = cas_enriched
    openfda_doc["meta"]["drugbank_enriched"] = drugbank_enriched
    openfda_doc["meta"]["pk_enriched"] = pk_enriched
    openfda_doc["substances"] = openfda_subs
    openfda_path.write_text(json.dumps(openfda_doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    print(f"OPENFDA DRUG/LABEL + WIKIDATA + RXCLASS SUKSES ({time.time() - t0:.2f}s):")
    print(f"  - Total zat di openfda_catalog : {len(openfda_subs)} (+{added_from_label} baru dari drug-label lokal)")
    print(f"  - Obat Indonesia diperkaya SPL : {curated_enriched}/{len(curated)}")
    print(f"  - Obat OpenFDA diperkaya SPL   : {openfda_enriched}/{len(openfda_subs)}")
    print(f"  - Obat OpenFDA dengan WHO ATC  : {atc_enriched}/{len(openfda_subs)}")
    print(f"  - Obat OpenFDA dengan CAS      : {cas_enriched}/{len(openfda_subs)}")
    print(f"  - Obat OpenFDA dengan DrugBank : {drugbank_enriched}/{len(openfda_subs)}")
    print(f"  - Obat OpenFDA dengan PK/t1/2  : {pk_enriched}/{len(openfda_subs)}")
    print(f"  - Relasi interaksi dari SPL    : {total_label_interactions}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Memperkaya katalog MediFinder dengan monograf & interaksi dari OpenFDA drug/label lokal & API, Wikidata SPARQL, dan NIH RxClass"
    )
    parser.add_argument("--curated", type=Path, default=CURATED_JSON)
    parser.add_argument("--openfda", type=Path, default=OPENFDA_CATALOG_JSON)
    parser.add_argument("--local-labels", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--cache", type=Path, default=CACHE_PATH)
    parser.add_argument("--max-api", type=int, default=800)
    parser.add_argument("--max-atc", type=int, default=900)
    parser.add_argument("--refresh-curated", action="store_true")
    parser.add_argument("--skip-wikidata", action="store_true")
    parser.add_argument("--concurrency", type=int, default=4)
    args = parser.parse_args()

    return asyncio.run(
        run_enrichment(
            curated_path=args.curated,
            openfda_path=args.openfda,
            local_labels_path=args.local_labels,
            cache_path=args.cache,
            max_api_enrich=args.max_api,
            max_atc_enrich=args.max_atc,
            refresh_curated=args.refresh_curated,
            enrich_wikidata=not args.skip_wikidata,
            concurrency=args.concurrency,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
