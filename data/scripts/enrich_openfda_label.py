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

BASE_DIR = Path(__file__).resolve().parents[2]
CURATED_JSON = BASE_DIR / "data" / "processed" / "drugs.json"
OPENFDA_CATALOG_JSON = BASE_DIR / "data" / "processed" / "openfda_catalog.json"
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


def _truncate_clean(text: str, max_len: int = 550) -> str:
    cleaned = re.sub(r"\s+", " ", text.strip())
    if len(cleaned) <= max_len:
        return cleaned
    cut = cleaned[:max_len].rsplit(" ", 1)[0]
    return f"{cut}..."


def _first_text(label_doc: dict[str, Any], field: str, max_len: int = 550) -> str | None:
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


def extract_label_interactions(
    interaction_text: str,
    self_names: set[str],
    known_substances: dict[str, dict[str, str]],
) -> list[dict[str, str]]:
    """Mengekstrak pasangan relasi interaksi obat resmi dari bagian drug_interactions FDA SPL."""
    if not interaction_text:
        return []

    sentences = re.split(r"(?<=[.!?])\s+|\n+", interaction_text)
    found: dict[str, dict[str, str]] = {}

    # Cocokkan zat yang dikenal dalam kamus katalog menggunakan batas kata penuh (\b)
    for norm_name, meta in known_substances.items():
        if norm_name in self_names or len(norm_name) < 4:
            continue
        if norm_name not in interaction_text.lower():
            continue
        pat = re.compile(rf"\b{re.escape(norm_name)}\b", re.I)
        for sent in sentences:
            if pat.search(sent):
                clean_sent = _truncate_clean(sent, max_len=320)
                key = meta["unii"] or norm_name
                if key not in found:
                    found[key] = {
                        "interacting_substance": meta["display_name"],
                        "interacting_unii": meta["unii"],
                        "severity": _classify_severity(clean_sent),
                        "description": clean_sent,
                        "source": "OpenFDA Drug Label (SPL)",
                    }
                break
        if len(found) >= 12:
            break

    return list(found.values())


async def fetch_single_label(
    client: httpx.AsyncClient,
    unii: str,
    semaphore: asyncio.Semaphore,
) -> dict[str, Any] | None:
    """Mengambil monograf FDA Drug Label (SPL) terbaik untuk sebuah UNII (prioritas yang memiliki drug_interactions)."""
    async with semaphore:
        queries = [
            f'openfda.unii:"{unii}" AND _exists_:drug_interactions',
            f'openfda.unii:"{unii}"',
        ]
        for q in queries:
            try:
                resp = await client.get(
                    OPENFDA_LABEL_API,
                    params={"search": q, "limit": 1},
                )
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
    """Mengambil kode klasifikasi ATC (Level 4) dari NIH RxClass API berdasarkan RxCUI."""
    async with semaphore:
        try:
            resp = await client.get(
                RXCLASS_ATC_API,
                params={"rxcui": rxcui, "relaSource": "ATC"},
            )
            if resp.status_code != 200:
                return []
            infos = (
                resp.json()
                .get("rxclassDrugInfoList", {})
                .get("rxclassDrugInfo", [])
            )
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


def summarize_label_doc(label_doc: dict[str, Any]) -> dict[str, Any]:
    """Menyaring bagian terpenting dari dokumen OpenFDA drug/label SPL agar ringkas dan siap KG."""
    openfda = label_doc.get("openfda") or {}
    set_id = label_doc.get("set_id") or (openfda.get("spl_set_id") or [None])[0]
    dailymed_url = (
        f"https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid={set_id}"
        if set_id
        else None
    )
    raw_inter_full = " ".join(label_doc.get("drug_interactions") or [])
    return {
        "spl_set_id": set_id,
        "fda_label_url": dailymed_url,
        "effective_time": label_doc.get("effective_time"),
        "indications_and_usage": _first_text(label_doc, "indications_and_usage", 500),
        "dosage_and_administration": _first_text(label_doc, "dosage_and_administration", 450),
        "mechanism_of_action": _first_text(label_doc, "mechanism_of_action", 500),
        "clinical_pharmacology": _first_text(label_doc, "clinical_pharmacology", 500),
        "contraindications": _first_text(label_doc, "contraindications", 450),
        "warnings": _first_text(label_doc, "boxed_warning", 450)
        or _first_text(label_doc, "warnings_and_cautions", 450)
        or _first_text(label_doc, "warnings", 450),
        "drug_interactions_summary": _truncate_clean(raw_inter_full, 550) if raw_inter_full else None,
        "drug_interactions_raw": raw_inter_full[:8000],
        "adverse_reactions_label": _first_text(label_doc, "adverse_reactions", 450),
        "pharm_class_epc": [
            re.sub(r"\s*\[EPC\]$", "", x).strip()
            for x in (openfda.get("pharm_class_epc") or [])
        ],
        "pharm_class_moa": [
            re.sub(r"\s*\[MoA\]$", "", x).strip()
            for x in (openfda.get("pharm_class_moa") or [])
        ],
        "pharm_class_pe": [
            re.sub(r"\s*\[PE\]$", "", x).strip()
            for x in (openfda.get("pharm_class_pe") or [])
        ],
        "pharm_class_cs": [
            re.sub(r"\s*\[CS\]$", "", x).strip()
            for x in (openfda.get("pharm_class_cs") or [])
        ],
    }


async def run_enrichment(
    curated_path: Path,
    openfda_path: Path,
    cache_path: Path,
    max_openfda_enrich: int,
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

    # Muat cache lokal agar re-run instan dan hemat kuota API
    cache: dict[str, Any] = {}
    if cache_path.exists():
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            cache = {}

    # Bangun kamus substansi global untuk ekstraksi relasi antar-obat dari teks drug_interactions SPL
    known_substances: dict[str, dict[str, str]] = {}
    for d in curated:
        ext = d.get("external_links") or {}
        unii = str(ext.get("unii", ""))
        gname = d["generic_name"]
        known_substances[gname.lower()] = {"display_name": gname, "unii": unii}
        for ing in d.get("active_ingredients", []):
            known_substances[ing["name"].lower()] = {"display_name": ing["name"], "unii": unii}
    # Alias populer yang sering muncul pada teks interaksi FDA
    for alias, disp, unii in [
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
        known_substances.setdefault(alias, {"display_name": disp, "unii": unii})
    for sub in openfda_subs:
        sname = sub["substance_name"]
        unii = sub.get("unii") or ""
        known_substances.setdefault(sname.lower(), {"display_name": sname, "unii": unii})

    # Kumpulkan target UNII yang akan diperkaya (seluruh 25 obat Indonesia + top N obat OpenFDA)
    target_uniis: list[tuple[str, str | None]] = []
    seen_u: set[str] = set()
    for d in curated:
        ext = d.get("external_links") or {}
        u = ext.get("unii")
        rxc = ext.get("rxcui")
        if u and u not in seen_u:
            seen_u.add(u)
            target_uniis.append((u, str(rxc) if rxc else None))
    for sub in openfda_subs[:max_openfda_enrich]:
        u = sub.get("unii")
        rxc_list = sub.get("rxcui") or []
        if u and u not in seen_u:
            seen_u.add(u)
            target_uniis.append((u, str(rxc_list[0]) if rxc_list else None))

    to_fetch = [(u, rxc) for u, rxc in target_uniis if u not in cache]
    print(f"Mengambil OpenFDA drug/label & RxClass untuk {len(to_fetch)} UNII baru (cache: {len(target_uniis) - len(to_fetch)})...")

    if to_fetch:
        sem = asyncio.Semaphore(concurrency)
        async with httpx.AsyncClient(
            timeout=20.0,
            headers={"User-Agent": "MediFinder-Semantic-Catalog/2.0"},
        ) as client:
            async def _fetch_pair(u: str, rxc: str | None) -> tuple[str, dict[str, Any]]:
                label_doc = await fetch_single_label(client, u, sem)
                atc_classes = await fetch_atc_from_rxclass(client, rxc, sem) if rxc else []
                record: dict[str, Any] = {
                    "label": summarize_label_doc(label_doc) if label_doc else None,
                    "rxclass_atc": atc_classes,
                }
                return u, record

            results = await asyncio.gather(*(_fetch_pair(u, rxc) for u, rxc in to_fetch))
            for u, rec in results:
                cache[u] = rec

        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Terapkan hasil drug/label pada obat terkurasi Indonesia
    curated_enriched = 0
    total_label_interactions = 0

    for d in curated:
        ext = d.get("external_links") or {}
        u = ext.get("unii")
        if not u or u not in cache:
            continue
        rec = cache[u]
        lbl = rec.get("label")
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

        lbl_inters = extract_label_interactions(
            lbl.get("drug_interactions_raw", ""),
            self_names=self_names,
            known_substances=known_substances,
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
        # Lengkapi pharmacologic_classes dari drug/label bila FAERS tidak memilikinya
        pc = d.setdefault("pharmacologic_classes", {"epc": [], "moa": [], "pe": [], "cs": []})
        for key_short, key_lbl in [
            ("epc", "pharm_class_epc"),
            ("moa", "pharm_class_moa"),
            ("pe", "pharm_class_pe"),
            ("cs", "pharm_class_cs"),
        ]:
            if not pc.get(key_short) and lbl.get(key_lbl):
                pc[key_short] = sorted(set(lbl[key_lbl]))

    curated_path.write_text(json.dumps(curated, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Terapkan hasil drug/label & RxClass ATC pada openfda_catalog.json
    openfda_enriched = 0
    for sub in openfda_subs:
        u = sub.get("unii")
        if not u or u not in cache:
            continue
        rec = cache[u]
        lbl = rec.get("label")
        rx_atc = rec.get("rxclass_atc") or []
        if rx_atc:
            sub["atc_classes"] = rx_atc
            # Jika ada kode 7-karakter valid simpan juga di atc_code
            for ac in rx_atc:
                if is_valid_atc_code(ac.get("code")):
                    sub["atc_code"] = ac["code"]
                    break
        if not lbl:
            continue
        openfda_enriched += 1
        self_names = {sub["substance_name"].lower()} | {g.lower() for g in sub.get("generic_names", [])}
        lbl_inters = extract_label_interactions(
            lbl.get("drug_interactions_raw", ""),
            self_names=self_names,
            known_substances=known_substances,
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
        for key_short, key_lbl in [
            ("epc", "pharm_class_epc"),
            ("moa", "pharm_class_moa"),
            ("pe", "pharm_class_pe"),
            ("cs", "pharm_class_cs"),
        ]:
            if not pc.get(key_short) and lbl.get(key_lbl):
                pc[key_short] = sorted(set(lbl[key_lbl]))

    if openfda_path.exists():
        openfda_doc["meta"]["drug_label_enriched"] = openfda_enriched
        openfda_path.write_text(json.dumps(openfda_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"OPENFDA DRUG/LABEL & RXCLASS ENRICHMENT SUKSES ({time.time() - t0:.2f}s):")
    print(f"  - Obat Indonesia diperkaya SPL : {curated_enriched}/{len(curated)}")
    print(f"  - Obat OpenFDA diperkaya SPL   : {openfda_enriched}/{len(openfda_subs)}")
    print(f"  - Relasi interaksi dari SPL    : {total_label_interactions}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Memperkaya katalog obat MediFinder dengan monograf & relasi interaksi dari OpenFDA drug/label (SPL) + NIH RxClass ATC"
    )
    parser.add_argument("--curated", type=Path, default=CURATED_JSON)
    parser.add_argument("--openfda", type=Path, default=OPENFDA_CATALOG_JSON)
    parser.add_argument("--cache", type=Path, default=CACHE_PATH)
    parser.add_argument("--max-openfda", type=int, default=80, help="Jumlah top zat OpenFDA yang diperkaya via API")
    parser.add_argument("--concurrency", type=int, default=5)
    args = parser.parse_args()

    return asyncio.run(
        run_enrichment(
            curated_path=args.curated,
            openfda_path=args.openfda,
            cache_path=args.cache,
            max_openfda_enrich=args.max_openfda,
            concurrency=args.concurrency,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
