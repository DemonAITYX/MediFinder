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
    return {
        "spl_set_id": set_id,
        "fda_label_url": dailymed_url,
        "effective_time": label_doc.get("effective_time"),
        "indications_and_usage": _first_text(label_doc, "indications_and_usage", 450),
        "dosage_and_administration": _first_text(label_doc, "dosage_and_administration", 400),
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
) -> dict[str, Any] | None:
    async with semaphore:
        queries = [
            f'openfda.unii:"{unii}" AND _exists_:drug_interactions',
            f'openfda.unii:"{unii}"',
        ]
        for q in queries:
            try:
                resp = await client.get(OPENFDA_LABEL_API, params={"search": q, "limit": 1})
                if resp.status_code == 200:
                    results = resp.json().get("results") or []
                    if results:
                        return results[0]
                elif resp.status_code == 429:
                    await asyncio.sleep(1.5)
            except httpx.HTTPError:
                continue
    return None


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


async def run_enrichment(
    curated_path: Path,
    openfda_path: Path,
    local_labels_path: Path | None,
    cache_path: Path,
    max_api_enrich: int,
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

    # Isi cache dari local_labels (prioritas bila local_labels lebih kaya)
    for u, lbl in local_labels.items():
        prev = cache.get(u) or {}
        if not prev.get("label") or (lbl.get("drug_interactions_raw") and not prev["label"].get("drug_interactions_raw")):
            prev["label"] = lbl
            cache[u] = prev

    if max_api_enrich > 0:
        targets: list[tuple[str, str | None]] = []
        seen_u: set[str] = set()
        for d in curated:
            ext = d.get("external_links") or {}
            u = ext.get("unii")
            if u and u not in seen_u:
                seen_u.add(u)
                targets.append((u, str(ext.get("rxcui")) if ext.get("rxcui") else None))
        for sub in openfda_subs[:max_api_enrich]:
            u = sub.get("unii")
            rxc_list = sub.get("rxcui") or []
            if u and u not in seen_u:
                seen_u.add(u)
                targets.append((u, str(rxc_list[0]) if rxc_list else None))

        to_fetch = [(u, rxc) for u, rxc in targets if u not in cache or not cache[u].get("label")]
        if to_fetch:
            print(f"Mengambil API OpenFDA drug/label & RxClass untuk {len(to_fetch)} UNII tambahan...")
            sem = asyncio.Semaphore(concurrency)
            async with httpx.AsyncClient(
                timeout=20.0,
                headers={"User-Agent": "MediFinder-Semantic-Catalog/2.0"},
            ) as client:
                async def _fetch_pair(u: str, rxc: str | None) -> tuple[str, dict[str, Any]]:
                    label_doc = await fetch_single_label(client, u, sem)
                    atc_classes = await fetch_atc_from_rxclass(client, rxc, sem) if rxc else []
                    return u, {
                        "label": summarize_label_doc(label_doc) if label_doc else None,
                        "rxclass_atc": atc_classes,
                    }

                results = await asyncio.gather(*(_fetch_pair(u, rxc) for u, rxc in to_fetch))
                for u, rec in results:
                    cache[u] = rec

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
        ("warfarin", "Warfarin", "5Q7ZVV76EI"),
        ("aspirin", "Aspirin", "R16CO5Y76E"),
        ("clopidogrel", "Clopidogrel", "A74586SNO7"),
        ("digoxin", "Digoxin", "73K4184T59"),
        ("lithium", "Lithium", "9FN79X2M3F"),
        ("methotrexate", "Methotrexate", "YL5FZ2Y5U1"),
        ("cyclosporine", "Cyclosporine", "83HN0GTJ6D"),
        ("tacrolimus", "Tacrolimus", "WM0HAQ4WNM"),
        ("simvastatin", "Simvastatin", "AGG2FN16EV"),
        ("atorvastatin", "Atorvastatin", "A0JWA85V8F"),
        ("rifampin", "Rifampin", "VJT6J7R4TR"),
        ("ketoconazole", "Ketoconazole", "R9400W927I"),
        ("fluconazole", "Fluconazole", "8VZV102JFY"),
        ("phenytoin", "Phenytoin", "6158TKW0C5"),
        ("carbamazepine", "Carbamazepine", "33CM23913M"),
        ("theophylline", "Theophylline", "0I55128JYK"),
        ("caffeine", "Kafein (Caffeine)", "3G6A5W338E"),
        ("alcohol", "Etanol (Alkohol)", "3K9958V90M"),
        ("glyburide", "Glibenclamide (Glyburide)", "SX6K58TVWC"),
        ("diclofenac", "Natrium Diklofenak", "144O8QL0L1"),
    ]:
        known_substances.setdefault(alias, {"display_name": disp, "unii": u})
    for sub in openfda_subs[:400]:
        known_substances.setdefault(
            sub["substance_name"].lower(),
            {"display_name": sub["substance_name"], "unii": sub.get("unii") or ""},
        )
    mega_regex = build_interaction_regex(known_substances)

    # 5. Terapkan pada obat Indonesia & seluruh openfda_catalog.json
    curated_enriched = 0
    openfda_enriched = 0
    total_label_interactions = 0

    for d in curated:
        ext = d.get("external_links") or {}
        u = str(ext.get("unii") or "")
        lbl = (cache.get(u) or {}).get("label")
        if not lbl:
            continue
        curated_enriched += 1
        self_names = {d["generic_name"].lower()} | {
            ing["name"].lower() for ing in d.get("active_ingredients", [])
        }
        if d["generic_name"].lower() == "paracetamol":
            self_names.add("acetaminophen")
        if d["generic_name"].lower() == "glibenclamide":
            self_names.add("glyburide")
        if "diklofenak" in d["generic_name"].lower():
            self_names.add("diclofenac")

        lbl_inters = extract_label_interactions_fast(
            lbl.get("drug_interactions_raw", ""),
            self_names=self_names,
            self_unii=u,
            known_substances=known_substances,
            mega_regex=mega_regex,
        )
        total_label_interactions += len(lbl_inters)
        d["fda_label"] = {
            "spl_set_id": lbl.get("spl_set_id"),
            "fda_label_url": lbl.get("fda_label_url"),
            "mechanism_of_action": lbl.get("mechanism_of_action"),
            "clinical_pharmacology": lbl.get("clinical_pharmacology"),
            "contraindications": lbl.get("contraindications"),
            "warnings": lbl.get("warnings"),
            "drug_interactions_summary": lbl.get("drug_interactions_summary"),
            "label_interactions": lbl_inters,
        }
        pc = d.setdefault("pharmacologic_classes", {"epc": [], "moa": [], "pe": [], "cs": []})
        for ks, kl in [("epc", "pharm_class_epc"), ("moa", "pharm_class_moa"), ("pe", "pharm_class_pe"), ("cs", "pharm_class_cs")]:
            if not pc.get(ks) and lbl.get(kl):
                pc[ks] = sorted(set(lbl[kl]))

    curated_path.write_text(json.dumps(curated, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    for sub in openfda_subs:
        u = str(sub.get("unii") or "")
        rec = cache.get(u) or {}
        rx_atc = rec.get("rxclass_atc") or []
        if rx_atc:
            sub["atc_classes"] = rx_atc
            for ac in rx_atc:
                if is_valid_atc_code(ac.get("code")):
                    sub["atc_code"] = ac["code"]
                    break
        lbl = rec.get("label")
        if not lbl:
            continue
        openfda_enriched += 1
        self_names = {sub["substance_name"].lower()} | {g.lower() for g in sub.get("generic_names", [])}
        lbl_inters = extract_label_interactions_fast(
            lbl.get("drug_interactions_raw", ""),
            self_names=self_names,
            self_unii=u,
            known_substances=known_substances,
            mega_regex=mega_regex,
        )
        total_label_interactions += len(lbl_inters)
        sub["fda_label"] = {
            "spl_set_id": lbl.get("spl_set_id"),
            "fda_label_url": lbl.get("fda_label_url"),
            "indications_and_usage": lbl.get("indications_and_usage"),
            "dosage_and_administration": lbl.get("dosage_and_administration"),
            "mechanism_of_action": lbl.get("mechanism_of_action"),
            "clinical_pharmacology": lbl.get("clinical_pharmacology"),
            "contraindications": lbl.get("contraindications"),
            "warnings": lbl.get("warnings"),
            "drug_interactions_summary": lbl.get("drug_interactions_summary"),
            "label_interactions": lbl_inters,
        }
        pc = sub.setdefault("pharmacologic_classes", {"epc": [], "moa": [], "pe": [], "cs": []})
        for ks, kl in [("epc", "pharm_class_epc"), ("moa", "pharm_class_moa"), ("pe", "pharm_class_pe"), ("cs", "pharm_class_cs")]:
            if not pc.get(ks) and lbl.get(kl):
                pc[ks] = sorted(set(lbl[kl]))

    openfda_doc["meta"]["exported_substances"] = len(openfda_subs)
    openfda_doc["meta"]["added_from_local_drug_label"] = added_from_label
    openfda_doc["meta"]["local_spl_scanned"] = scanned_local
    openfda_doc["meta"]["drug_label_enriched"] = openfda_enriched
    openfda_doc["substances"] = openfda_subs
    openfda_path.write_text(json.dumps(openfda_doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    print(f"OPENFDA DRUG/LABEL (LOCAL + API) SUKSES ({time.time() - t0:.2f}s):")
    print(f"  - Total zat di openfda_catalog : {len(openfda_subs)} (+{added_from_label} baru dari drug-label lokal)")
    print(f"  - Obat Indonesia diperkaya SPL : {curated_enriched}/{len(curated)}")
    print(f"  - Obat OpenFDA diperkaya SPL   : {openfda_enriched}/{len(openfda_subs)}")
    print(f"  - Relasi interaksi dari SPL    : {total_label_interactions}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Memperkaya katalog MediFinder dengan monograf & interaksi dari OpenFDA drug/label lokal & API"
    )
    parser.add_argument("--curated", type=Path, default=CURATED_JSON)
    parser.add_argument("--openfda", type=Path, default=OPENFDA_CATALOG_JSON)
    parser.add_argument("--local-labels", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--cache", type=Path, default=CACHE_PATH)
    parser.add_argument("--max-api", type=int, default=80)
    parser.add_argument("--concurrency", type=int, default=5)
    args = parser.parse_args()

    return asyncio.run(
        run_enrichment(
            curated_path=args.curated,
            openfda_path=args.openfda,
            local_labels_path=args.local_labels,
            cache_path=args.cache,
            max_api_enrich=args.max_api,
            concurrency=args.concurrency,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
