from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

from openai import AsyncOpenAI

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from enrich_openfda_label import (
    _label_richness_score,
    build_interaction_regex,
    extract_label_interactions_fast,
    summarize_label_doc,
)
from extract_openfda_faers import clean_title
from ingest_fda_partition import (
    UNII_RE,
    enrich_candidates,
    iter_openfda_label_file,
    load_existing_keys,
)
from localize_1000_drugs import (
    _get_best_atc,
    assemble_drug_record,
    load_env_file,
    localize_batch,
    slugify,
)
from merge_contributions import list_contribution_files, load_contribution_file

BASE_DIR = Path(__file__).resolve().parents[2]
ENV_PATH = BASE_DIR / ".env"
DRUGS_JSON = BASE_DIR / "data" / "processed" / "drugs.json"
OPENFDA_CATALOG_JSON = BASE_DIR / "data" / "processed" / "openfda_catalog.json"
CONTRIBUTIONS_DIR = BASE_DIR / "data" / "contributions"
DEFAULT_DATA_DIR = BASE_DIR.parent / "DATA"

# HANYA partisi non-Bayu (01-03), non-Albariqi (07-09), non-Nabil (12-13)
SAFE_LOCAL_PARTITIONS = [
    "drug-label-0010-of-0014.json.zip",
    "drug-label-0011-of-0014.json.zip",
    "drug-label-0004-of-0014.json.zip",
    "drug-label-0005-of-0014.json.zip",
    "drug-label-0006-of-0014.json.zip",
    "drug-label-0014-of-0014.json",
]


def load_existing_combo_signatures(
    drugs_json_path: Path,
    contributions_dir: Path,
) -> set[tuple[str, ...]]:
    """Mengumpulkan tanda tangan pasangan zat aktif agar obat kombinasi tidak terduplikasi."""
    sigs: set[tuple[str, ...]] = set()

    def add_doc(doc: dict[str, Any]) -> None:
        ings = doc.get("active_ingredients") or []
        if len(ings) > 1:
            names = tuple(sorted(str(i.get("name") or "").strip().lower() for i in ings if i.get("name")))
            if len(names) > 1:
                sigs.add(names)

    if drugs_json_path.exists():
        for d in json.loads(drugs_json_path.read_text(encoding="utf-8")):
            add_doc(d)
    for fp in list_contribution_files(contributions_dir):
        for ln in fp.read_text(encoding="utf-8").splitlines():
            ln = ln.strip()
            if not ln:
                continue
            try:
                add_doc(json.loads(ln))
            except json.JSONDecodeError:
                continue
    return sigs


def collect_faers_candidates(
    openfda_catalog_path: Path,
    existing_uniis: set[str],
    existing_names: set[str],
) -> list[dict[str, Any]]:
    """Mengambil zat aktif kaya laporan FAERS + SPL dari openfda_catalog.json yang belum masuk katalog/PR."""
    if not openfda_catalog_path.exists():
        return []
    cat = json.loads(openfda_catalog_path.read_text(encoding="utf-8"))
    out: list[dict[str, Any]] = []
    for s in cat.get("substances") or []:
        unii = str(s.get("unii") or "").strip().upper()
        name = str(s.get("substance_name") or "").strip()
        if not UNII_RE.match(unii) or unii in existing_uniis:
            continue
        if not name or len(name) < 3 or name.lower() in existing_names:
            continue
        lbl = s.get("fda_label") or {}
        if not lbl.get("indications_and_usage") or not lbl.get("dosage_and_administration"):
            continue
        entry = dict(s)
        entry["unii"] = unii
        entry["substance_name"] = name
        entry["_source_partition"] = "openfda_catalog_faers"
        out.append(entry)
    return out


def collect_combo_candidates(
    data_dir: Path,
    existing_names: set[str],
    existing_sigs: set[tuple[str, ...]],
    min_score: int = 14,
    include_otc: bool = False,
) -> tuple[list[dict[str, Any]], int]:
    """Memindai partisi non-teman untuk produk kombinasi penting (2-4 zat aktif) yang terlewat filter tunggal."""
    best_by_sig: dict[tuple[str, ...], tuple[int, dict[str, Any]]] = {}
    scanned = 0

    for fname in SAFE_LOCAL_PARTITIONS:
        fp = data_dir / fname
        if not fp.exists():
            continue
        print(f"  [SCAN COMBO] Memindai {fp.name} ...", flush=True)
        for doc in iter_openfda_label_file(fp):
            scanned += 1
            openfda = doc.get("openfda") or {}
            subs = [clean_title(str(x)) for x in (openfda.get("substance_name") or []) if str(x).strip()]
            uniis = [str(x).strip().upper() for x in (openfda.get("unii") or []) if UNII_RE.match(str(x).strip().upper())]
            max_subs = 4 if include_otc else 3
            if not (2 <= len(subs) <= max_subs):
                continue
            if any(len(s) < 3 for s in subs):
                continue
            pt_list = [str(pt).upper() for pt in (openfda.get("product_type") or [])]
            is_rx = any("PRESCRIPTION" in pt for pt in pt_list)
            if not include_otc and not is_rx:
                continue
            if not doc.get("indications_and_usage") or not doc.get("dosage_and_administration"):
                continue

            sig = tuple(sorted(s.lower() for s in subs))
            if len(sig) < 2 or sig in existing_sigs:
                continue
            combo_name = " + ".join(subs)
            if combo_name.lower() in existing_names:
                continue

            score = _label_richness_score(doc)
            if score < min_score:
                continue
            prev = best_by_sig.get(sig)
            if prev is None or score > prev[0]:
                lbl = summarize_label_doc(doc)
                if not lbl.get("indications_and_usage") or not lbl.get("dosage_and_administration"):
                    continue
                entry: dict[str, Any] = {
                    "drug_id": f"fda-combo-{slugify(combo_name)[:56]}",
                    "substance_name": combo_name,
                    "unii": uniis[0] if uniis else "",
                    "_ingredient_names": subs,
                    "_ingredient_uniis": uniis,
                    "rxcui": lbl.get("rxcui") or [],
                    "brand_names": lbl.get("brand_names") or [],
                    "generic_names": [combo_name] + (lbl.get("generic_names") or []),
                    "routes": lbl.get("routes") or ["Oral"],
                    "requires_prescription": is_rx,
                    "pharmacologic_classes": {
                        "epc": lbl.get("pharm_class_epc") or [],
                        "moa": lbl.get("pharm_class_moa") or [],
                        "pe": lbl.get("pharm_class_pe") or [],
                        "cs": lbl.get("pharm_class_cs") or [],
                    },
                    "fda_label": {
                        "spl_set_id": lbl.get("spl_set_id"),
                        "fda_label_url": lbl.get("fda_label_url"),
                        "indications_and_usage": lbl.get("indications_and_usage"),
                        "dosage_and_administration": lbl.get("dosage_and_administration"),
                        "pediatric_use": lbl.get("pediatric_use"),
                        "max_daily_dose": lbl.get("max_daily_dose"),
                        "elimination_half_life": lbl.get("elimination_half_life"),
                        "bioavailability": lbl.get("bioavailability"),
                        "mechanism_of_action": lbl.get("mechanism_of_action"),
                        "clinical_pharmacology": lbl.get("clinical_pharmacology"),
                        "contraindications": lbl.get("contraindications"),
                        "warnings": lbl.get("warnings"),
                        "drug_interactions_summary": lbl.get("drug_interactions_summary"),
                        "drug_interactions_raw": lbl.get("drug_interactions_raw") or "",
                        "label_interactions": [],
                    },
                    "elimination_half_life": lbl.get("elimination_half_life"),
                    "bioavailability": lbl.get("bioavailability"),
                    "_source_partition": f"{fp.name} (combo)",
                    "_richness_score": score,
                }
                best_by_sig[sig] = (score, entry)

    ranked = sorted(best_by_sig.values(), key=lambda x: (-x[0], x[1]["substance_name"]))
    return [item[1] for item in ranked], scanned


def assemble_combo_record(
    sub: dict[str, Any],
    wd: dict[str, str],
    loc: dict[str, Any],
    used_ids: set[str],
) -> dict[str, Any]:
    """Mengemas obat kombinasi multi-zat tanpa membenturkan UNII tunggal pada external_links."""
    temp_sub = dict(sub)
    temp_sub["unii"] = sub.get("unii") or "0000000000"
    rec = assemble_drug_record(temp_sub, wd, loc, used_ids)
    rec["active_ingredients"] = [
        {"name": n, "strength": "Sesuai kekuatan kombinasi pada label resmi"}
        for n in (sub.get("_ingredient_names") or [sub["substance_name"]])
    ]
    # Hapus UNII tunggal agar merge_contributions tidak menganggap kombinasi duplikat dengan monoterapi
    ext = rec.get("external_links") or {}
    ext.pop("unii", None)
    return rec


async def localize_list(
    candidates: list[dict[str, Any]],
    out_path: Path,
    contributor: str,
    known_substances: dict[str, dict[str, str]],
    existing_ids: set[str],
    is_combo: bool = False,
    batch_size: int = 2,
    concurrency: int = 2,
    delay: float = 0.3,
) -> int:
    if not candidates:
        print(f"Tidak ada kandidat baru untuk {out_path.name}.")
        return 0

    env_vals = load_env_file(ENV_PATH)
    base_url = os.environ.get("LLM_BASE_URL") or env_vals.get("LLM_BASE_URL") or ""
    api_key = os.environ.get("LLM_API_KEY") or env_vals.get("LLM_API_KEY") or "local-router"
    model_name = os.environ.get("LLM_MODEL") or env_vals.get("LLM_MODEL") or "combo:rollback"
    if "host.docker.internal" in base_url and not Path("/.dockerenv").exists():
        base_url = base_url.replace("host.docker.internal", "127.0.0.1")

    if is_combo:
        # Pastikan key temporary unik per kombinasi (prefix 4 karakter ikut unik untuk antisipasi slug panjang terpotong)
        for idx, c in enumerate(candidates, start=1):
            tag = hashlib.sha1(c["substance_name"].encode("utf-8")).hexdigest()[:4].upper()
            c["unii"] = f"{tag}{idx:06d}"
        wd_cache: dict[str, dict[str, str]] = {}
        mega_regex = build_interaction_regex(known_substances)
        for sub in candidates:
            lbl = sub.get("fda_label") or {}
            raw_inter = lbl.pop("drug_interactions_raw", "")
            self_names = {n.lower() for n in (sub.get("_ingredient_names") or [])}
            lbl["label_interactions"] = extract_label_interactions_fast(
                raw_inter,
                self_names=self_names,
                self_unii="",
                known_substances=known_substances,
                mega_regex=mega_regex,
            )
    else:
        wd_cache = await enrich_candidates(candidates, known_substances)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    print(f"Mode lokalisasi: LLM ({model_name} @ {base_url}) -> output: {out_path}", flush=True)

    client = AsyncOpenAI(api_key=api_key, base_url=base_url, timeout=90.0)
    sem = asyncio.Semaphore(concurrency)
    batches = [
        [(sub, wd_cache.get(sub["unii"], {})) for sub in candidates[i : i + batch_size]]
        for i in range(0, len(candidates), batch_size)
    ]

    async def _run_one(
        bp: list[tuple[dict[str, Any], dict[str, str]]],
    ) -> tuple[list[tuple[dict[str, Any], dict[str, str]]], dict[str, dict[str, Any]], str | None]:
        out_map, err = await localize_batch(sem, client, model_name, bp)
        if delay > 0:
            await asyncio.sleep(delay)
        return bp, out_map, err

    tasks = [asyncio.create_task(_run_one(bp)) for bp in batches]
    written = 0
    failed_batches = 0
    t0 = time.time()

    with out_path.open("a", encoding="utf-8") as out_f:
        for fut in asyncio.as_completed(tasks):
            bp, out_map, err = await fut
            if err and err.startswith("INSUFFICIENT_BALANCE:"):
                print(f"  [STOP] Saldo API tidak mencukupi: {err[:180]}", file=sys.stderr)
                for t in tasks:
                    if not t.done():
                        t.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                break
            if not out_map:
                failed_batches += 1
                print(f"  [FAIL BATCH] {len(bp)} obat gagal: {(err or '')[:140]}", flush=True)
            else:
                sub_lookup = {s["unii"]: (s, wd) for s, wd in bp}
                for u, loc in out_map.items():
                    if u not in sub_lookup:
                        continue
                    sub, wd = sub_lookup[u]
                    rec = (
                        assemble_combo_record(sub, wd, loc, existing_ids)
                        if is_combo
                        else assemble_drug_record(sub, wd, loc, existing_ids)
                    )
                    rec["_contribution_meta"] = {
                        "contributor": contributor,
                        "source_partition": sub.get("_source_partition", ""),
                        "skos_top_group": loc["skos_top_group"],
                        "indication_synonyms": loc.get("indication_synonyms") or {},
                        "localization_mode": f"llm:{model_name}",
                    }
                    out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    written += 1
                out_f.flush()
            print(
                f"  Progres: +{written}/{len(candidates)} obat tersimpan ke {out_path.name} "
                f"(gagal-batch={failed_batches}, {time.time() - t0:.0f}s)",
                flush=True,
            )

    _, errs = load_contribution_file(out_path)
    if errs:
        print(f"ERROR validasi {out_path.name}: {errs[:5]}", file=sys.stderr)
        return 1
    print(f"EKSPANSI SUKSES ({time.time() - t0:.1f}s): {out_path} (+{written} obat valid)")
    return 0


async def run_main(args: argparse.Namespace) -> int:
    existing_uniis, existing_names, existing_ids, known_substances = load_existing_keys(
        DRUGS_JSON,
        CONTRIBUTIONS_DIR,
        include_remote_branches=not args.skip_remote_check,
    )
    if args.mode == "faers":
        out_path = (args.output or (CONTRIBUTIONS_DIR / "yopal_extra_faers.jsonl")).resolve()
        cands = collect_faers_candidates(OPENFDA_CATALOG_JSON, existing_uniis, existing_names)
        if args.limit > 0:
            cands = cands[: args.limit]
        print(f"Hasil scan OpenFDA Catalog FAERS: {len(cands)} kandidat unik baru siap dilokalisasi.")
        return await localize_list(
            cands,
            out_path=out_path,
            contributor=args.contributor,
            known_substances=known_substances,
            existing_ids=existing_ids,
            is_combo=False,
            batch_size=args.batch_size,
            concurrency=args.concurrency,
            delay=args.delay,
        )

    out_path = (args.output or (CONTRIBUTIONS_DIR / "yopal_extra_combo_rx.jsonl")).resolve()
    sigs = load_existing_combo_signatures(DRUGS_JSON, CONTRIBUTIONS_DIR)
    cands, scanned = collect_combo_candidates(
        args.data_dir,
        existing_names,
        sigs,
        min_score=args.min_score,
        include_otc=args.include_otc,
    )
    if args.limit > 0:
        cands = cands[: args.limit]
    print(f"Hasil scan Kombinasi Rx ({scanned} label non-teman): {len(cands)} kandidat kombinasi unik siap dilokalisasi.")
    return await localize_list(
        cands,
        out_path=out_path,
        contributor=args.contributor,
        known_substances=known_substances,
        existing_ids=existing_ids,
        is_combo=True,
        batch_size=args.batch_size,
        concurrency=args.concurrency,
        delay=args.delay,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest sumber tambahan (FAERS catalog & Kombinasi Rx non-partisi teman)")
    parser.add_argument("--mode", choices=["faers", "combo"], required=True)
    parser.add_argument("--contributor", default="yopal")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--batch-size", type=int, default=2)
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--delay", type=float, default=0.3)
    parser.add_argument("--min-score", type=int, default=14)
    parser.add_argument("--include-otc", action="store_true")
    parser.add_argument("--skip-remote-check", action="store_true")
    args = parser.parse_args()
    return asyncio.run(run_main(args))


if __name__ == "__main__":
    raise SystemExit(main())
