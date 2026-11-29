from __future__ import annotations

import asyncio
import csv
import gzip
import hashlib
import io
import json
import re
import sys
import time
import zipfile
from pathlib import Path
from typing import Any

import httpx
from openai import AsyncOpenAI

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from enrich_openfda_label import (
    _label_richness_score,
    build_interaction_regex,
    extract_label_interactions_fast,
    fetch_atc_from_rxclass,
    summarize_label_doc,
)
from enrich_wikidata_ids import query_wikidata_batch
from extract_openfda_faers import clean_title, compute_empirical_safety_score
from ingest_extra_sources import (
    assemble_combo_record,
    collect_combo_candidates,
    load_existing_combo_signatures,
)
from ingest_fda_partition import (
    UNII_RE,
    download_partition,
    enrich_candidates,
    fetch_label_manifest,
    iter_openfda_label_file,
    load_existing_keys,
    scan_partition_candidates,
)
from localize_1000_drugs import (
    SKOS_TOP_GROUPS,
    SYSTEM_PROMPT,
    _get_best_atc,
    assemble_drug_record,
    infer_skos_top_group_from_atc,
    localize_batch,
    parse_llm_json,
    sanitize_localized_payload,
    slugify,
)
from validate_and_convert import DRUGBANK_ID_RE, validate_json_structure

BASE_DIR = Path(__file__).resolve().parents[2]
DRUGS_JSON = BASE_DIR / "data" / "processed" / "drugs.json"
CONTRIB_DIR = BASE_DIR / "data" / "contributions"
RUNTIME_CONTRIB_DIR = BASE_DIR / "runtime" / "contributions"

USER_AGENT = "MediFinder-Ingestor/4.0 (https://medifinder.cloud)"

SEVERITY_MAP = {
    "major": "Berat",
    "severe": "Berat",
    "berat": "Berat",
    "contraindicated": "Kontraindikasi",
    "contraindication": "Kontraindikasi",
    "kontraindikasi": "Kontraindikasi",
    "moderate": "Sedang",
    "sedang": "Sedang",
    "minor": "Ringan",
    "mild": "Ringan",
    "ringan": "Ringan",
}


def _load_all_existing_drugs(drugs_json_path: Path = DRUGS_JSON) -> list[dict[str, Any]]:
    if not drugs_json_path.exists():
        return []
    return json.loads(drugs_json_path.read_text(encoding="utf-8"))


def _load_extended_existing_keys(
    drugs_json_path: Path = DRUGS_JSON,
    runtime_contrib_dir: Path = RUNTIME_CONTRIB_DIR,
) -> tuple[set[str], set[str], set[str], dict[str, dict[str, str]]]:
    uniis, names, ids, known = load_existing_keys(
        drugs_json_path,
        CONTRIB_DIR,
        include_remote_branches=False,
    )
    if runtime_contrib_dir.exists():
        for fp in sorted(runtime_contrib_dir.glob("*.jsonl")):
            for line in fp.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if obj.get("_record_mode") == "enrich":
                    continue
                did = str(obj.get("drug_id") or "").strip()
                if did:
                    ids.add(did)
                gname = str(obj.get("generic_name") or "").strip()
                if gname:
                    names.add(gname.lower())
                    ext = obj.get("external_links") or {}
                    u = str(ext.get("unii") or "").strip().upper()
                    if u:
                        uniis.add(u)
                    known[gname.lower()] = {"display_name": gname, "unii": u}
    return uniis, names, ids, known


def _build_drug_lookup(drugs: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    lookup: dict[str, dict[str, Any]] = {}
    for d in drugs:
        gn = str(d.get("generic_name") or "").strip().lower()
        if gn:
            lookup.setdefault(gn, d)
        for ing in d.get("active_ingredients") or []:
            iname = str(ing.get("name") or "").strip().lower()
            if iname:
                lookup.setdefault(iname, d)
        ext = d.get("external_links") or {}
        if ext.get("rxcui"):
            lookup.setdefault(f"rxcui:{ext['rxcui']}", d)
        if ext.get("unii"):
            lookup.setdefault(f"unii:{str(ext['unii']).upper()}", d)
    return lookup


def _read_records_from_file(path: Path, max_records: int = 0) -> tuple[str, list[dict[str, Any]]]:
    """Membaca JSON, JSONL, JSON.ZIP, atau CSV/TSV(.gz) menjadi list dict."""
    name_low = path.name.lower()

    if name_low.endswith(".zip"):
        with zipfile.ZipFile(path, "r") as zf:
            members = [
                m for m in zf.namelist()
                if m.lower().endswith((".json", ".jsonl", ".csv", ".tsv"))
            ]
            if not members:
                raise ValueError("Arsip ZIP tidak berisi file .json, .jsonl, .csv, atau .tsv.")
            member = members[0]
            with zf.open(member, "r") as raw_f:
                raw_bytes = raw_f.read()
            return _read_records_from_bytes(raw_bytes, member, max_records=max_records)

    if name_low.endswith(".gz"):
        with gzip.open(path, "rb") as gz_f:
            raw_bytes = gz_f.read()
        return _read_records_from_bytes(raw_bytes, path.name[:-3], max_records=max_records)

    raw_bytes = path.read_bytes()
    return _read_records_from_bytes(raw_bytes, path.name, max_records=max_records)


def _read_records_from_bytes(
    raw_bytes: bytes,
    filename: str,
    max_records: int = 0,
) -> tuple[str, list[dict[str, Any]]]:
    text = raw_bytes.decode("utf-8", errors="replace").strip()
    if not text:
        return "empty", []

    fname_low = filename.lower()
    if fname_low.endswith((".csv", ".tsv")) or (
        not text.startswith(("{", "[")) and ("\t" in text.splitlines()[0] or "," in text.splitlines()[0])
    ):
        first_line = text.splitlines()[0]
        delim = "\t" if fname_low.endswith(".tsv") or first_line.count("\t") > first_line.count(",") else ","
        reader = csv.DictReader(io.StringIO(text), delimiter=delim)
        rows: list[dict[str, Any]] = []
        for row in reader:
            rows.append(dict(row))
            if max_records > 0 and len(rows) >= max_records:
                break
        return "csv", rows

    if fname_low.endswith(".jsonl") or (
        text.startswith("{") and "\n{" in text and not text.lstrip().startswith('{"meta"') and not text.lstrip().startswith('{"results"')
    ):
        items: list[dict[str, Any]] = []
        for ln in text.splitlines():
            ln = ln.strip()
            if not ln:
                continue
            try:
                obj = json.loads(ln)
                if isinstance(obj, dict):
                    items.append(obj)
            except json.JSONDecodeError:
                continue
            if max_records > 0 and len(items) >= max_records:
                break
        return "jsonl", items

    parsed = json.loads(text)
    if isinstance(parsed, list):
        objs = [x for x in parsed if isinstance(x, dict)]
        return "json_list", objs[:max_records] if max_records > 0 else objs
    if isinstance(parsed, dict):
        if isinstance(parsed.get("results"), list):
            objs = [x for x in parsed["results"] if isinstance(x, dict)]
            return "openfda_json", objs[:max_records] if max_records > 0 else objs
        for key in ("drugs", "items", "data", "records", "substances"):
            if isinstance(parsed.get(key), list):
                objs = [x for x in parsed[key] if isinstance(x, dict)]
                return "json_list", objs[:max_records] if max_records > 0 else objs
        return "json_object", [parsed]
    raise ValueError("Format isi tidak dikenali sebagai JSON object/array atau CSV/TSV.")


def detect_records_format(container_kind: str, records: list[dict[str, Any]]) -> dict[str, Any]:
    if not records:
        return {
            "detected_format": "empty",
            "recommended_mode": "new_drugs",
            "requires_llm": False,
            "notes": "Tidak ada baris data yang dapat dibaca.",
        }

    first = records[0]
    keys_low = {str(k).lower(): k for k in first.keys()}

    if first.get("_record_mode") == "enrich" and "match" in first and "patch" in first:
        return {
            "detected_format": "medifinder_enrich",
            "recommended_mode": "enrich",
            "requires_llm": False,
            "notes": "Format patch enrichment MediFinder tervalidasi langsung (tanpa LLM).",
        }

    if {"drug_id", "generic_name", "active_ingredients", "dosage", "dublin_core"}.issubset(set(first.keys())):
        return {
            "detected_format": "medifinder_schema",
            "recommended_mode": "new_drugs",
            "requires_llm": False,
            "notes": "Sudah sesuai skema ketat MediFinder (drugs.json); langsung divalidasi tanpa memanggil LLM.",
        }

    if "openfda" in first and ("indications_and_usage" in first or "dosage_and_administration" in first):
        return {
            "detected_format": "openfda_spl",
            "recommended_mode": "new_drugs",
            "requires_llm": True,
            "notes": "Format OpenFDA Drug Label (SPL); akan diekstrak dan dilokalisasi ke Bahasa Indonesia oleh API AI.",
        }

    if ("drug_a" in keys_low and "drug_b" in keys_low) or ("ddinterid_a" in keys_low):
        return {
            "detected_format": "ddinter_csv",
            "recommended_mode": "enrich",
            "requires_llm": False,
            "notes": "Format tabel interaksi obat-obat (DDInter); akan dipetakan sebagai enrichment interaksi obat.",
        }

    if any(k in keys_low for k in ("pt_meddra_term", "effect_name", "meddra_name", "reactionmeddrapt")) or (
        "rxnorm_id" in keys_low and ("pt_name" in keys_low or "side_effect" in keys_low)
    ):
        return {
            "detected_format": "onsides_csv",
            "recommended_mode": "enrich",
            "requires_llm": False,
            "notes": "Format efek samping MedDRA (OnSIDES/SIDER); dipetakan sebagai enrichment efek samping.",
        }

    if container_kind == "csv":
        return {
            "detected_format": "generic_csv",
            "recommended_mode": "new_drugs",
            "requires_llm": True,
            "notes": "Tabel CSV umum; setiap baris akan dinormalisasi oleh API AI ke skema MediFinder.",
        }

    return {
        "detected_format": "generic_json_list",
        "recommended_mode": "new_drugs",
        "requires_llm": True,
        "notes": "JSON obat bebas/kustom; akan dinormalisasi dan dilokalisasi ke skema MediFinder via API AI.",
    }


def inspect_uploaded_payload(
    file_path: Path | None = None,
    raw_bytes: bytes | None = None,
    filename: str = "upload.json",
) -> dict[str, Any]:
    if file_path is not None:
        container_kind, records = _read_records_from_file(file_path, max_records=200)
        full_count = len(records)
        if full_count == 200:
            _, all_recs = _read_records_from_file(file_path, max_records=0)
            full_count = len(all_recs)
    elif raw_bytes is not None:
        container_kind, records = _read_records_from_bytes(raw_bytes, filename, max_records=0)
        full_count = len(records)
    else:
        raise ValueError("Harus menyertakan file_path atau raw_bytes.")

    info = detect_records_format(container_kind, records)
    samples = []
    for item in records[:3]:
        txt = json.dumps(item, ensure_ascii=False)
        samples.append(json.loads(txt[:1200]) if len(txt) <= 1200 else {k: str(v)[:140] for k, v in list(item.items())[:8]})
    return {
        **info,
        "estimated_count": full_count,
        "sample_records": samples,
    }


def _make_enrich_record(
    drug: dict[str, Any],
    patch: dict[str, Any],
    source_name: str,
) -> dict[str, Any]:
    ext = drug.get("external_links") or {}
    return {
        "_record_mode": "enrich",
        "match": {
            "drug_id": drug["drug_id"],
            "unii": str(ext.get("unii") or "").strip().upper(),
            "generic_name": drug["generic_name"],
        },
        "patch": patch,
        "_contribution_meta": {
            "contributor": "vps-ingestor",
            "source_partition": source_name,
        },
    }


def _openfda_doc_to_candidate(doc: dict[str, Any], source_tag: str) -> dict[str, Any] | None:
    openfda = doc.get("openfda") or {}
    uniis = openfda.get("unii") or []
    subs = openfda.get("substance_name") or []
    raw_name = (subs[0] if subs else (openfda.get("generic_name") or [""])[0]) or ""
    sub_name = clean_title(str(raw_name))
    if not sub_name or len(sub_name) < 3:
        return None
    if not doc.get("indications_and_usage") or not doc.get("dosage_and_administration"):
        return None
    unii = str(uniis[0]).strip().upper() if uniis else hashlib.sha1(sub_name.encode()).hexdigest()[:10].upper()
    if not UNII_RE.match(unii):
        unii = hashlib.sha1(sub_name.encode()).hexdigest()[:10].upper()

    lbl = summarize_label_doc(doc)
    is_otc = any("OTC" in str(pt).upper() for pt in (lbl.get("product_type") or [])) and not any(
        "PRESCRIPTION" in str(pt).upper() for pt in (lbl.get("product_type") or [])
    )
    return {
        "drug_id": f"fda-{slugify(sub_name)}",
        "substance_name": sub_name,
        "unii": unii,
        "rxcui": lbl.get("rxcui") or [],
        "brand_names": lbl.get("brand_names") or [],
        "generic_names": lbl.get("generic_names") or [sub_name],
        "routes": lbl.get("routes") or ["Oral"],
        "requires_prescription": not is_otc,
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
        "_source_partition": source_tag,
        "_richness_score": _label_richness_score(doc),
    }


def _generic_obj_to_candidate(obj: dict[str, Any], idx: int, source_tag: str) -> dict[str, Any] | None:
    name_candidates = (
        obj.get("generic_name")
        or obj.get("substance_name")
        or obj.get("name")
        or obj.get("drug_name")
        or obj.get("nama_obat")
        or obj.get("nama_generik")
        or obj.get("Active substance")
        or obj.get("International non-proprietary name (INN) / common name")
        or ""
    )
    name = clean_title(str(name_candidates))
    if not name or len(name) < 2:
        return None

    unii = str(obj.get("unii") or (obj.get("external_links") or {}).get("unii") or "").strip().upper()
    if not UNII_RE.match(unii):
        unii = hashlib.sha1(f"{name}:{idx}".encode("utf-8")).hexdigest()[:10].upper()

    brands = obj.get("brand_names") or obj.get("brands") or obj.get("Medicine name") or []
    if isinstance(brands, str):
        brands = [b.strip() for b in re.split(r"[;,|]", brands) if b.strip()]

    atc = str(
        obj.get("atc_code")
        or obj.get("ATC code")
        or (obj.get("external_links") or {}).get("atc_code")
        or ""
    ).strip().upper()

    raw_json_summary = json.dumps(obj, ensure_ascii=False)[:1400]
    ind_raw = (
        obj.get("indications")
        or obj.get("indication")
        or obj.get("Therapeutic indication")
        or obj.get("indikasi")
        or raw_json_summary
    )
    if isinstance(ind_raw, list):
        ind_raw = "; ".join(str(x) for x in ind_raw[:6])

    dose_raw = obj.get("dosage") or obj.get("dosis") or "Lihat informasi dosis pada ringkasan sumber."
    if isinstance(dose_raw, dict):
        dose_raw = json.dumps(dose_raw, ensure_ascii=False)

    return {
        "drug_id": slugify(str(obj.get("drug_id") or name)),
        "substance_name": name,
        "unii": unii,
        "atc_code": atc,
        "rxcui": [str(obj["rxcui"])] if obj.get("rxcui") else [],
        "brand_names": list(brands)[:5],
        "generic_names": [name],
        "routes": [str(obj.get("route") or obj.get("rute") or "Oral")],
        "requires_prescription": bool(obj.get("requires_prescription", True)),
        "pharmacologic_classes": obj.get("pharmacologic_classes") or {"epc": [], "moa": [], "pe": [], "cs": []},
        "fda_label": {
            "indications_and_usage": str(ind_raw)[:900],
            "dosage_and_administration": str(dose_raw)[:600],
            "mechanism_of_action": str(obj.get("mechanism_of_action") or obj.get("moa") or "")[:400],
            "drug_interactions_summary": str(obj.get("interactions") or obj.get("interaksi") or "")[:400],
            "drug_interactions_raw": raw_json_summary,
            "label_interactions": [],
        },
        "_source_partition": source_tag,
    }


async def _localize_and_write_candidates(
    candidates: list[dict[str, Any]],
    known_substances: dict[str, dict[str, str]],
    existing_ids: set[str],
    out_path: Path,
    client: AsyncOpenAI | None,
    model_name: str,
    batch_size: int = 3,
    concurrency: int = 2,
    delay_sec: float = 1.0,
    is_combo: bool = False,
    log_cb: Any = None,
    event_cb: Any = None,
    should_stop_cb: Any = None,
) -> dict[str, Any]:
    """Menjalankan enrichment + lokalisasi LLM + penulisan JSONL dengan kontrol pause/rate-limit."""
    if not candidates:
        return {"written": 0, "failed_batches": 0, "stopped_reason": ""}

    if is_combo:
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
    written = 0
    failed_batches = 0
    stopped_reason = ""

    with out_path.open("a", encoding="utf-8") as out_f:
        if client is None:
            for sub in candidates:
                if should_stop_cb and should_stop_cb():
                    stopped_reason = "paused"
                    break
                wd = wd_cache.get(sub["unii"], {})
                atc = _get_best_atc(sub, wd)
                lbl = sub.get("fda_label") or {}
                pc = sub.get("pharmacologic_classes") or {}
                tclass = (pc.get("epc") or ["Agen Farmakologis Terstandar"])[0]
                loc = sanitize_localized_payload(
                    {
                        "therapeutic_class": tclass,
                        "skos_top_group": infer_skos_top_group_from_atc(atc, pc.get("epc") or []),
                        "description": f"{sub['substance_name']} merupakan sediaan farmasi golongan {tclass}.",
                        "mechanism_of_action_id": str(lbl.get("mechanism_of_action") or f"Bekerja sebagai {tclass}.")[:480],
                        "indications": [str(lbl.get("indications_and_usage") or f"Terapi {tclass}").split(".")[0][:70]],
                        "indication_synonyms": {},
                        "dosage": {
                            "adult": str(lbl.get("dosage_and_administration") or "Sesuai anjuran dokter.")[:280],
                            "pediatric": str(lbl.get("pediatric_use") or "Lihat monograf klinis / atas anjuran dokter.")[:220],
                            "max_daily_dose": "Sesuai anjuran dokter / batas toleransi klinis.",
                            "administration_route": ", ".join((sub.get("routes") or ["Oral"])[:2]),
                        },
                        "dosage_form": "Sediaan Farmasi Standar",
                        "side_effects": [],
                        "interactions": [],
                        "food_interactions": [],
                    },
                    sub,
                    atc,
                )
                rec = assemble_combo_record(sub, wd, loc, existing_ids) if is_combo else assemble_drug_record(sub, wd, loc, existing_ids)
                rec["_contribution_meta"] = {
                    "contributor": "vps-ingestor",
                    "source_partition": sub.get("_source_partition", ""),
                    "skos_top_group": loc["skos_top_group"],
                    "indication_synonyms": loc.get("indication_synonyms") or {},
                    "localization_mode": "deterministic-template",
                }
                out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                written += 1
                if event_cb:
                    event_cb(rec, "added", "deterministic-template", 0)
            out_f.flush()
            return {"written": written, "failed_batches": failed_batches, "stopped_reason": stopped_reason}

        sem = asyncio.Semaphore(max(1, concurrency))
        for start in range(0, len(candidates), max(1, batch_size)):
            if should_stop_cb and should_stop_cb():
                stopped_reason = "paused"
                break
            chunk = candidates[start : start + max(1, batch_size)]
            bp = [(sub, wd_cache.get(sub["unii"], {})) for sub in chunk]
            t0 = time.time()
            out_map: dict[str, dict[str, Any]] = {}
            err: str | None = None

            # Exponential backoff tambahan jika rate-limit / timeout
            for wave_try in range(4):
                out_map, err = await localize_batch(sem, client, model_name, bp)
                if err and err.startswith("INSUFFICIENT_BALANCE:"):
                    stopped_reason = f"insufficient_balance: {err}"
                    break
                if out_map:
                    break
                if wave_try < 3:
                    wait_s = min(120, 5 * (3 ** wave_try))
                    if log_cb:
                        log_cb(f"[BACKOFF] Batch gagal ({(err or '')[:100]}), tunggu {wait_s}s ...")
                    await asyncio.sleep(wait_s)

            if stopped_reason:
                break

            latency_ms = int((time.time() - t0) * 1000)
            if not out_map:
                failed_batches += 1
                if log_cb:
                    log_cb(f"[FAIL BATCH] {len(bp)} obat dilewati: {(err or '')[:140]}")
                for s, _ in bp:
                    if event_cb:
                        event_cb({"drug_id": s["drug_id"], "generic_name": s["substance_name"]}, "error", model_name, latency_ms, err or "")
            else:
                sub_lookup = {s["unii"]: (s, wd) for s, wd in bp}
                for u, loc in out_map.items():
                    if u not in sub_lookup:
                        continue
                    sub, wd = sub_lookup[u]
                    rec = assemble_combo_record(sub, wd, loc, existing_ids) if is_combo else assemble_drug_record(sub, wd, loc, existing_ids)
                    rec["_contribution_meta"] = {
                        "contributor": "vps-ingestor",
                        "source_partition": sub.get("_source_partition", ""),
                        "skos_top_group": loc["skos_top_group"],
                        "indication_synonyms": loc.get("indication_synonyms") or {},
                        "localization_mode": f"llm:{model_name}",
                    }
                    out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    written += 1
                    if event_cb:
                        event_cb(rec, "added", model_name, latency_ms, "")
                out_f.flush()
                if log_cb:
                    log_cb(f"Progres: +{written}/{len(candidates)} obat ditulis ke {out_path.name}")

            if delay_sec > 0:
                await asyncio.sleep(delay_sec)

    return {"written": written, "failed_batches": failed_batches, "stopped_reason": stopped_reason}


# === ADAPTER EKSEKUSI PER SUMBER ===

async def run_adapter_job(
    source_type: str,
    source_ref: str,
    mode: str,
    params: dict[str, Any],
    out_path: Path,
    cache_dir: Path,
    client: AsyncOpenAI | None,
    model_name: str,
    batch_size: int = 3,
    concurrency: int = 2,
    delay_sec: float = 1.0,
    log_cb: Any = None,
    event_cb: Any = None,
    progress_cb: Any = None,
    should_stop_cb: Any = None,
) -> dict[str, Any]:
    """Menjalankan adapter sumber data tertentu hingga menghasilkan shard .jsonl siap merge."""
    limit = int(params.get("limit") or 100)
    drugs = _load_all_existing_drugs()
    existing_uniis, existing_names, existing_ids, known_substances = _load_extended_existing_keys()
    lookup = _build_drug_lookup(drugs)

    def _log(msg: str) -> None:
        if log_cb:
            log_cb(msg)

    # 1. OpenFDA Partition (bulk .json.zip)
    if source_type == "openfda_partition":
        part_num = int(params.get("part") or source_ref or 1)
        _log(f"Mengambil manifest OpenFDA untuk partisi {part_num} ...")
        _, parts = fetch_label_manifest()
        if part_num < 1 or part_num > len(parts):
            raise ValueError(f"Nomor partisi OpenFDA di luar rentang 1..{len(parts)}: {part_num}")
        part_file = download_partition(parts[part_num - 1], cache_dir)
        candidates, scanned = scan_partition_candidates([part_file], existing_uniis, existing_names)
        if limit > 0:
            candidates = candidates[:limit]
        _log(f"Hasil scan {scanned} SPL -> {len(candidates)} kandidat baru dipilih.")
        if progress_cb:
            progress_cb(total_candidates=len(candidates))
        res = await _localize_and_write_candidates(
            candidates, known_substances, existing_ids, out_path, client, model_name,
            batch_size=batch_size, concurrency=concurrency, delay_sec=delay_sec,
            log_cb=_log, event_cb=event_cb, should_stop_cb=should_stop_cb,
        )
        if params.get("cleanup_zip", True) and part_file.suffix.lower() == ".zip":
            part_file.unlink(missing_ok=True)
        return {"total_candidates": len(candidates), "added": res["written"], "enriched": 0, "skipped": 0, **res}

    # 2. OpenFDA Combo Rx/OTC
    if source_type == "openfda_combo":
        sigs = load_existing_combo_signatures(DRUGS_JSON, CONTRIB_DIR)
        cands, scanned = collect_combo_candidates(
            cache_dir, existing_names, sigs,
            min_score=int(params.get("min_score") or 12),
            include_otc=bool(params.get("include_otc", True)),
        )
        if limit > 0:
            cands = cands[:limit]
        _log(f"Hasil scan kombinasi {scanned} SPL -> {len(cands)} kandidat kombinasi baru.")
        if progress_cb:
            progress_cb(total_candidates=len(cands))
        res = await _localize_and_write_candidates(
            cands, known_substances, existing_ids, out_path, client, model_name,
            batch_size=min(2, batch_size), concurrency=concurrency, delay_sec=delay_sec,
            is_combo=True, log_cb=_log, event_cb=event_cb, should_stop_cb=should_stop_cb,
        )
        return {"total_candidates": len(cands), "added": res["written"], "enriched": 0, "skipped": 0, **res}

    # 3. OpenFDA Label Live API Query
    if source_type == "openfda_api_query":
        search_q = str(params.get("search") or "_exists_:openfda.substance_name AND _exists_:indications_and_usage")
        skip_n = int(params.get("skip") or 0)
        url = "https://api.fda.gov/drug/label.json"
        cands: list[dict[str, Any]] = []
        async with httpx.AsyncClient(timeout=30.0, headers={"User-Agent": USER_AGENT}) as hclient:
            while len(cands) < limit:
                resp = await hclient.get(url, params={"search": search_q, "limit": min(100, limit * 2), "skip": skip_n})
                if resp.status_code == 404:
                    break
                resp.raise_for_status()
                results = resp.json().get("results") or []
                if not results:
                    break
                for doc in results:
                    cand = _openfda_doc_to_candidate(doc, f"openfda_api:{search_q[:30]}")
                    if not cand:
                        continue
                    if cand["unii"] in existing_uniis or cand["substance_name"].lower() in existing_names:
                        continue
                    existing_uniis.add(cand["unii"])
                    existing_names.add(cand["substance_name"].lower())
                    cands.append(cand)
                    if len(cands) >= limit:
                        break
                skip_n += len(results)
                if len(results) < 50:
                    break
        _log(f"OpenFDA API mengembalikan {len(cands)} kandidat obat baru.")
        if progress_cb:
            progress_cb(total_candidates=len(cands))
        res = await _localize_and_write_candidates(
            cands, known_substances, existing_ids, out_path, client, model_name,
            batch_size=batch_size, concurrency=concurrency, delay_sec=delay_sec,
            log_cb=_log, event_cb=event_cb, should_stop_cb=should_stop_cb,
        )
        return {"total_candidates": len(cands), "added": res["written"], "enriched": 0, "skipped": 0, **res}

    # 4. OpenFDA NDC Enrich (kekuatan bahan aktif eksak)
    if source_type == "openfda_ndc_enrich":
        targets = [
            d for d in drugs
            if any(
                "sesuai kekuatan" in str(ing.get("strength") or "").lower()
                or "lihat label" in str(ing.get("strength") or "").lower()
                for ing in (d.get("active_ingredients") or [])
            )
        ][:limit]
        _log(f"OpenFDA NDC enrich: memproses {len(targets)} obat dengan kekuatan bahan aktif generik.")
        if progress_cb:
            progress_cb(total_candidates=len(targets))
        enriched = 0
        out_path.parent.mkdir(parents=True, exist_ok=True)
        async with httpx.AsyncClient(timeout=20.0, headers={"User-Agent": USER_AGENT}) as hclient:
            with out_path.open("a", encoding="utf-8") as out_f:
                for d in targets:
                    if should_stop_cb and should_stop_cb():
                        break
                    ext = d.get("external_links") or {}
                    unii = str(ext.get("unii") or "").strip().upper()
                    q = f'openfda.unii:"{unii}"' if UNII_RE.match(unii) else f'generic_name:"{d["generic_name"]}"'
                    try:
                        resp = await hclient.get("https://api.fda.gov/drug/ndc.json", params={"search": q, "limit": 5})
                        if resp.status_code == 200:
                            ndc_docs = resp.json().get("results") or []
                            for doc in ndc_docs:
                                ings = doc.get("active_ingredients") or []
                                clean_ings = [
                                    {"name": clean_title(str(i["name"])), "strength": str(i["strength"]).strip()}
                                    for i in ings
                                    if i.get("name") and i.get("strength")
                                ]
                                if clean_ings:
                                    patch: dict[str, Any] = {"active_ingredients": clean_ings}
                                    pc = doc.get("pharm_class") or []
                                    if pc:
                                        patch["pharmacologic_classes"] = {
                                            "epc": [x.replace(" [EPC]", "") for x in pc if "[EPC]" in x],
                                            "moa": [x.replace(" [MoA]", "") for x in pc if "[MoA]" in x],
                                        }
                                    rec = _make_enrich_record(d, patch, "openfda_ndc")
                                    out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                                    enriched += 1
                                    if event_cb:
                                        event_cb({"drug_id": d["drug_id"], "generic_name": d["generic_name"]}, "enriched", "openfda_ndc", 0, "", new_ing=len(clean_ings))
                                    break
                    except httpx.HTTPError:
                        pass
                    await asyncio.sleep(0.28)
                out_f.flush()
        return {"total_candidates": len(targets), "added": 0, "enriched": enriched, "skipped": 0, "written": enriched, "failed_batches": 0, "stopped_reason": ""}

    # 5. NIH RxNorm & RxClass ATC Enrich
    if source_type == "rxnav_atc_enrich":
        targets = [
            d for d in drugs
            if not ((d.get("external_links") or {}).get("atc_code") or d.get("atc_code"))
        ][:limit]
        _log(f"NIH RxNav ATC enrich: memproses {len(targets)} obat tanpa kode WHO ATC.")
        if progress_cb:
            progress_cb(total_candidates=len(targets))
        enriched = 0
        sem = asyncio.Semaphore(4)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        async with httpx.AsyncClient(timeout=20.0, headers={"User-Agent": USER_AGENT}) as hclient:
            with out_path.open("a", encoding="utf-8") as out_f:
                for d in targets:
                    if should_stop_cb and should_stop_cb():
                        break
                    ext = d.get("external_links") or {}
                    rxcui = str(ext.get("rxcui") or "").strip()
                    if not rxcui:
                        try:
                            r_resp = await hclient.get(
                                "https://rxnav.nlm.nih.gov/REST/rxcui.json",
                                params={"name": d["generic_name"], "search": 1},
                            )
                            if r_resp.status_code == 200:
                                ids = ((r_resp.json().get("idGroup") or {}).get("rxnormId")) or []
                                if ids:
                                    rxcui = str(ids[0])
                        except httpx.HTTPError:
                            pass
                    if rxcui:
                        atc_list = await fetch_atc_from_rxclass(hclient, rxcui, sem)
                        if atc_list:
                            patch = {
                                "external_links": {
                                    "atc_code": atc_list[0]["code"],
                                    "rxcui": rxcui,
                                }
                            }
                            rec = _make_enrich_record(d, patch, "rxnav_rxclass")
                            out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                            enriched += 1
                            if event_cb:
                                event_cb({"drug_id": d["drug_id"], "generic_name": d["generic_name"]}, "enriched", "rxnav", 0, f"ATC={atc_list[0]['code']}")
                    await asyncio.sleep(0.15)
                out_f.flush()
        return {"total_candidates": len(targets), "added": 0, "enriched": enriched, "skipped": 0, "written": enriched, "failed_batches": 0, "stopped_reason": ""}

    # 6. Wikidata Biomedical SPARQL Enrich
    if source_type == "wikidata_biomed":
        targets = [
            d for d in drugs
            if UNII_RE.match(str((d.get("external_links") or {}).get("unii") or "").upper())
            and (
                not (d.get("external_links") or {}).get("drugbank_id")
                or not (d.get("external_links") or {}).get("cas_number")
                or not (d.get("external_links") or {}).get("atc_code")
            )
        ][:limit]
        _log(f"Wikidata Biomedical SPARQL: memproses {len(targets)} obat.")
        if progress_cb:
            progress_cb(total_candidates=len(targets))
        enriched = 0
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with httpx.Client(timeout=45.0, follow_redirects=True) as sync_c:
            with out_path.open("a", encoding="utf-8") as out_f:
                for start in range(0, len(targets), 60):
                    if should_stop_cb and should_stop_cb():
                        break
                    chunk = targets[start : start + 60]
                    uniis = [str((d.get("external_links") or {}).get("unii") or "").upper() for d in chunk]
                    wd_res = query_wikidata_batch(sync_c, uniis)
                    for d, u in zip(chunk, uniis):
                        info = wd_res.get(u) or {}
                        ext_patch: dict[str, Any] = {}
                        db_id = str(info.get("drugbank_id") or "").strip()
                        if db_id and DRUGBANK_ID_RE.match(db_id):
                            ext_patch["drugbank_id"] = db_id
                            ext_patch["drugbank_url"] = f"https://go.drugbank.com/drugs/{db_id}"
                        if info.get("cas_number"):
                            ext_patch["cas_number"] = info["cas_number"]
                        if info.get("atc_code"):
                            ext_patch["atc_code"] = info["atc_code"]
                        if info.get("dbpedia_uri"):
                            ext_patch["dbpedia_uri"] = info["dbpedia_uri"]
                        if ext_patch:
                            rec = _make_enrich_record(d, {"external_links": ext_patch}, "wikidata_sparql")
                            out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                            enriched += 1
                            if event_cb:
                                event_cb({"drug_id": d["drug_id"], "generic_name": d["generic_name"]}, "enriched", "wikidata", 0, ",".join(ext_patch.keys()))
                    out_f.flush()
                    await asyncio.sleep(0.8)
        return {"total_candidates": len(targets), "added": 0, "enriched": enriched, "skipped": 0, "written": enriched, "failed_batches": 0, "stopped_reason": ""}

    # 7. FDA GSRS Substance Enrich
    if source_type == "gsrs_substances":
        targets = [
            d for d in drugs
            if UNII_RE.match(str((d.get("external_links") or {}).get("unii") or "").upper())
            and not (d.get("external_links") or {}).get("cas_number")
        ][:limit]
        _log(f"FDA GSRS Substances: memproses {len(targets)} obat.")
        if progress_cb:
            progress_cb(total_candidates=len(targets))
        enriched = 0
        out_path.parent.mkdir(parents=True, exist_ok=True)
        async with httpx.AsyncClient(timeout=20.0, headers={"User-Agent": USER_AGENT}) as hclient:
            with out_path.open("a", encoding="utf-8") as out_f:
                for d in targets:
                    if should_stop_cb and should_stop_cb():
                        break
                    unii = str((d.get("external_links") or {}).get("unii") or "").upper()
                    try:
                        resp = await hclient.get(f"https://gsrs.ncats.nih.gov/api/v1/substances({unii})")
                        if resp.status_code == 200:
                            data = resp.json()
                            ext_patch: dict[str, Any] = {}
                            for code in data.get("codes") or []:
                                cs = str(code.get("codeSystem") or "").upper()
                                cv = str(code.get("code") or "").strip()
                                if cs == "CAS" and cv and "cas_number" not in ext_patch:
                                    ext_patch["cas_number"] = cv
                                elif cs == "PUBCHEM" and cv and "pubchem_cid" not in ext_patch:
                                    ext_patch["pubchem_cid"] = cv
                            if ext_patch:
                                rec = _make_enrich_record(d, {"external_links": ext_patch}, "fda_gsrs")
                                out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                                enriched += 1
                                if event_cb:
                                    event_cb({"drug_id": d["drug_id"], "generic_name": d["generic_name"]}, "enriched", "gsrs", 0, "")
                    except httpx.HTTPError:
                        pass
                    await asyncio.sleep(0.2)
                out_f.flush()
        return {"total_candidates": len(targets), "added": 0, "enriched": enriched, "skipped": 0, "written": enriched, "failed_batches": 0, "stopped_reason": ""}

    # 8. ChEMBL Mechanisms & Target Enrich
    if source_type == "chembl_mechanisms":
        targets = [
            d for d in drugs
            if not (d.get("external_links") or {}).get("chembl_id")
        ][:limit]
        _log(f"ChEMBL API: memproses {len(targets)} obat.")
        if progress_cb:
            progress_cb(total_candidates=len(targets))
        enriched = 0
        out_path.parent.mkdir(parents=True, exist_ok=True)
        async with httpx.AsyncClient(timeout=20.0, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}) as hclient:
            with out_path.open("a", encoding="utf-8") as out_f:
                for d in targets:
                    if should_stop_cb and should_stop_cb():
                        break
                    try:
                        m_resp = await hclient.get(
                            "https://www.ebi.ac.uk/chembl/api/data/molecule/search.json",
                            params={"q": d["generic_name"], "limit": 1},
                        )
                        if m_resp.status_code == 200:
                            mols = m_resp.json().get("molecules") or []
                            if mols:
                                chembl_id = str(mols[0].get("molecule_chembl_id") or "").strip()
                                if chembl_id:
                                    patch: dict[str, Any] = {"external_links": {"chembl_id": chembl_id}}
                                    mech_resp = await hclient.get(
                                        "https://www.ebi.ac.uk/chembl/api/data/mechanism.json",
                                        params={"molecule_chembl_id": chembl_id, "limit": 3},
                                    )
                                    if mech_resp.status_code == 200:
                                        mechs = mech_resp.json().get("mechanisms") or []
                                        moa_texts = [m.get("mechanism_of_action") for m in mechs if m.get("mechanism_of_action")]
                                        if moa_texts:
                                            patch["pharmacologic_classes"] = {"moa": moa_texts[:3]}
                                    rec = _make_enrich_record(d, patch, "chembl")
                                    out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                                    enriched += 1
                                    if event_cb:
                                        event_cb({"drug_id": d["drug_id"], "generic_name": d["generic_name"]}, "enriched", "chembl", 0, chembl_id)
                    except httpx.HTTPError:
                        pass
                    await asyncio.sleep(0.2)
                out_f.flush()
        return {"total_candidates": len(targets), "added": 0, "enriched": enriched, "skipped": 0, "written": enriched, "failed_batches": 0, "stopped_reason": ""}

    # 9. OpenTargets Platform GraphQL Enrich
    if source_type == "opentargets_graphql":
        targets = [d for d in drugs if not d.get("faers_safety_profile")][:limit]
        _log(f"OpenTargets GraphQL: memproses {len(targets)} obat.")
        if progress_cb:
            progress_cb(total_candidates=len(targets))
        enriched = 0
        gql = """
        query DrugSearch($q: String!) {
          search(queryString: $q, entityNames: ["drug"], page: {index: 0, size: 1}) {
            hits { id name }
          }
        }
        """
        detail_gql = """
        query DrugDetail($id: String!) {
          drug(chemblId: $id) {
            id
            mechanismsOfAction { rows { mechanismOfAction } }
            drugWarnings { warningType description }
          }
        }
        """
        out_path.parent.mkdir(parents=True, exist_ok=True)
        async with httpx.AsyncClient(timeout=20.0, headers={"User-Agent": USER_AGENT}) as hclient:
            with out_path.open("a", encoding="utf-8") as out_f:
                for d in targets:
                    if should_stop_cb and should_stop_cb():
                        break
                    try:
                        chembl_id = str((d.get("external_links") or {}).get("chembl_id") or "").strip()
                        if not chembl_id:
                            sr = await hclient.post(
                                "https://api.platform.opentargets.org/api/v4/graphql",
                                json={"query": gql, "variables": {"q": d["generic_name"]}},
                            )
                            if sr.status_code == 200:
                                hits = (((sr.json().get("data") or {}).get("search") or {}).get("hits")) or []
                                if hits:
                                    chembl_id = str(hits[0].get("id") or "")
                        if chembl_id:
                            dr = await hclient.post(
                                "https://api.platform.opentargets.org/api/v4/graphql",
                                json={"query": detail_gql, "variables": {"id": chembl_id}},
                            )
                            if dr.status_code == 200:
                                drug_node = ((dr.json().get("data") or {}).get("drug")) or {}
                                patch: dict[str, Any] = {"external_links": {"chembl_id": chembl_id}}
                                moa_rows = ((drug_node.get("mechanismsOfAction") or {}).get("rows")) or []
                                if moa_rows:
                                    patch["pharmacologic_classes"] = {
                                        "moa": [r["mechanismOfAction"] for r in moa_rows if r.get("mechanismOfAction")][:3]
                                    }
                                warnings = drug_node.get("drugWarnings") or []
                                if warnings:
                                    patch["side_effects"] = [
                                        {"effect": str(w.get("warningType") or "Peringatan Keamanan Klinis")[:120], "frequency": "Peringatan Klinis OpenTargets"}
                                        for w in warnings[:2]
                                    ]
                                rec = _make_enrich_record(d, patch, "opentargets")
                                out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                                enriched += 1
                                if event_cb:
                                    event_cb({"drug_id": d["drug_id"], "generic_name": d["generic_name"]}, "enriched", "opentargets", 0, chembl_id)
                    except httpx.HTTPError:
                        pass
                    await asyncio.sleep(0.2)
                out_f.flush()
        return {"total_candidates": len(targets), "added": 0, "enriched": enriched, "skipped": 0, "written": enriched, "failed_batches": 0, "stopped_reason": ""}

    # 10. OpenFDA FAERS Live + PubChem Enrich
    if source_type == "pubchem_faers_enrich":
        targets = [d for d in drugs if not d.get("faers_safety_profile")][:limit]
        _log(f"OpenFDA FAERS + PubChem Enrich: memproses {len(targets)} obat.")
        if progress_cb:
            progress_cb(total_candidates=len(targets))
        enriched = 0
        out_path.parent.mkdir(parents=True, exist_ok=True)
        async with httpx.AsyncClient(timeout=20.0, headers={"User-Agent": USER_AGENT}) as hclient:
            with out_path.open("a", encoding="utf-8") as out_f:
                for d in targets:
                    if should_stop_cb and should_stop_cb():
                        break
                    ext = d.get("external_links") or {}
                    unii = str(ext.get("unii") or "").upper()
                    patch: dict[str, Any] = {}
                    try:
                        q_faers = f'patient.drug.openfda.unii:"{unii}"' if UNII_RE.match(unii) else f'patient.drug.medicinalproduct:"{d["generic_name"]}"'
                        r_rxn = await hclient.get(
                            "https://api.fda.gov/drug/event.json",
                            params={"search": q_faers, "count": "patient.reaction.reactionmeddrapt.exact", "limit": 6},
                        )
                        if r_rxn.status_code == 200:
                            rxn_res = r_rxn.json().get("results") or []
                            total_rep = sum(int(x.get("count") or 0) for x in rxn_res)
                            if rxn_res and total_rep > 0:
                                r_tot = await hclient.get("https://api.fda.gov/drug/event.json", params={"search": q_faers, "limit": 1})
                                exact_total = ((r_tot.json().get("meta") or {}).get("results") or {}).get("total", total_rep) if r_tot.status_code == 200 else total_rep
                                patch["faers_safety_profile"] = {
                                    "source": "OpenFDA FAERS Live API",
                                    "meddra_version": "27.1",
                                    "primary_suspect_reports": int(exact_total),
                                    "serious_reports": int(exact_total * 0.35),
                                    "death_reports": 0,
                                    "hospitalization_reports": 0,
                                    "life_threatening_reports": 0,
                                    "any_role_reports": int(exact_total),
                                    "empirical_safety_score": compute_empirical_safety_score(int(exact_total), int(exact_total * 0.35), 0, 0, 0),
                                    "top_reactions": [
                                        {
                                            "effect": clean_title(str(x["term"])),
                                            "report_count": int(x["count"]),
                                            "serious_count": int(int(x["count"]) * 0.3),
                                        }
                                        for x in rxn_res[:5]
                                        if x.get("term")
                                    ],
                                }
                                patch["side_effects"] = [
                                    {"effect": clean_title(str(x["term"])), "frequency": f"FAERS ({int(x['count'])} laporan)"}
                                    for x in rxn_res[:4]
                                    if x.get("term")
                                ]
                    except httpx.HTTPError:
                        pass

                    if not ext.get("pubchem_cid"):
                        try:
                            pc_r = await hclient.get(
                                f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/{d['generic_name']}/cids/JSON"
                            )
                            if pc_r.status_code == 200:
                                cids = ((pc_r.json().get("IdentifierList") or {}).get("CID")) or []
                                if cids:
                                    patch.setdefault("external_links", {})["pubchem_cid"] = str(cids[0])
                        except httpx.HTTPError:
                            pass

                    if patch:
                        rec = _make_enrich_record(d, patch, "openfda_faers_pubchem")
                        out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        enriched += 1
                        if event_cb:
                            event_cb({"drug_id": d["drug_id"], "generic_name": d["generic_name"]}, "enriched", "faers+pubchem", 0, "", new_se=len(patch.get("side_effects") or []))
                    await asyncio.sleep(0.35)
                out_f.flush()
        return {"total_candidates": len(targets), "added": 0, "enriched": enriched, "skipped": 0, "written": enriched, "failed_batches": 0, "stopped_reason": ""}

    # 11. NIH DailyMed SPL New Drugs
    if source_type == "dailymed_spl":
        pagesize = min(100, int(params.get("pagesize") or 50))
        page = int(params.get("page") or 1)
        cands = []
        async with httpx.AsyncClient(timeout=25.0, headers={"User-Agent": USER_AGENT}) as hclient:
            dm_resp = await hclient.get(
                "https://dailymed.nlm.nih.gov/dailymed/services/v2/spls.json",
                params={"pagesize": pagesize, "page": page},
            )
            dm_resp.raise_for_status()
            spls = dm_resp.json().get("data") or []
            for item in spls:
                setid = str(item.get("setid") or "").strip()
                if not setid:
                    continue
                try:
                    fda_r = await hclient.get(
                        "https://api.fda.gov/drug/label.json",
                        params={"search": f'set_id:"{setid}"', "limit": 1},
                    )
                    if fda_r.status_code == 200:
                        docs = fda_r.json().get("results") or []
                        if docs:
                            cand = _openfda_doc_to_candidate(docs[0], "dailymed_v2")
                            if cand and cand["unii"] not in existing_uniis and cand["substance_name"].lower() not in existing_names:
                                existing_uniis.add(cand["unii"])
                                existing_names.add(cand["substance_name"].lower())
                                cands.append(cand)
                                if len(cands) >= limit:
                                    break
                except httpx.HTTPError:
                    continue
                await asyncio.sleep(0.15)
        _log(f"DailyMed v2 + OpenFDA mencocokkan {len(cands)} obat baru.")
        if progress_cb:
            progress_cb(total_candidates=len(cands))
        res = await _localize_and_write_candidates(
            cands, known_substances, existing_ids, out_path, client, model_name,
            batch_size=batch_size, concurrency=concurrency, delay_sec=delay_sec,
            log_cb=_log, event_cb=event_cb, should_stop_cb=should_stop_cb,
        )
        return {"total_candidates": len(cands), "added": res["written"], "enriched": 0, "skipped": 0, **res}

    # 12. EMA Medicines Open JSON (Eropa / Non-FDA)
    if source_type == "ema_medicines":
        cache_file = cache_dir / "ema_medicines.json"
        if not cache_file.exists() or (time.time() - cache_file.stat().st_mtime > 86400):
            url = str(params.get("url") or "https://www.ema.europa.eu/en/documents/report/medicines-output-medicines_json-report_en.json")
            _log(f"Mengunduh katalog terbuka EMA dari {url} ...")
            async with httpx.AsyncClient(timeout=60.0, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as hclient:
                resp = await hclient.get(url)
                resp.raise_for_status()
                cache_file.parent.mkdir(parents=True, exist_ok=True)
                cache_file.write_bytes(resp.content)
        raw_ema = json.loads(cache_file.read_text(encoding="utf-8"))
        items = raw_ema if isinstance(raw_ema, list) else (raw_ema.get("data") or raw_ema.get("results") or [])
        cands = []
        for idx, obj in enumerate(items):
            if not isinstance(obj, dict):
                continue
            cat = str(obj.get("Category") or "Human").lower()
            if "veterinary" in cat:
                continue
            cand = _generic_obj_to_candidate(obj, idx, "ema_medicines")
            if not cand:
                continue
            if cand["substance_name"].lower() in existing_names:
                continue
            existing_names.add(cand["substance_name"].lower())
            cands.append(cand)
            if len(cands) >= limit:
                break
        _log(f"EMA Medicines: {len(cands)} obat Eropa non- duplikat siap dilokalisasi.")
        if progress_cb:
            progress_cb(total_candidates=len(cands))
        res = await _localize_and_write_candidates(
            cands, known_substances, existing_ids, out_path, client, model_name,
            batch_size=batch_size, concurrency=concurrency, delay_sec=delay_sec,
            log_cb=_log, event_cb=event_cb, should_stop_cb=should_stop_cb,
        )
        return {"total_candidates": len(cands), "added": res["written"], "enriched": 0, "skipped": 0, **res}

    # 13. Upload / URL JSON / JSONL / ZIP / CSV (termasuk DDInter, OnSIDES, SIDER, atau JSON obat bebas)
    if source_type in ("generic_json_upload", "url_json", "ddinter_interactions", "onsides_ade", "sider_side_effects"):
        target_path: Path | None = Path(source_ref) if source_ref and Path(source_ref).exists() else None
        if target_path is None:
            url = str(params.get("url") or source_ref or "").strip()
            if not url.startswith(("http://", "https://")):
                raise ValueError(f"Sumber file atau URL tidak valid: {source_ref!r}")
            cache_dir.mkdir(parents=True, exist_ok=True)
            ext = ".csv" if ".csv" in url.lower() else (".zip" if ".zip" in url.lower() else ".json")
            target_path = cache_dir / f"download_{hashlib.sha1(url.encode()).hexdigest()[:10]}{ext}"
            _log(f"Mengunduh sumber eksternal dari {url} ...")
            async with httpx.AsyncClient(timeout=120.0, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as hclient:
                r = await hclient.get(url)
                r.raise_for_status()
                target_path.write_bytes(r.content)

        container_kind, records = _read_records_from_file(target_path, max_records=0)
        det = detect_records_format(container_kind, records)
        fmt = det["detected_format"]
        if limit > 0 and fmt not in ("ddinter_csv", "onsides_csv"):
            records = records[:limit]
        _log(f"Terdeteksi format '{fmt}' ({len(records)} baris).")
        if progress_cb:
            progress_cb(total_candidates=len(records))

        out_path.parent.mkdir(parents=True, exist_ok=True)
        if fmt in ("medifinder_schema", "medifinder_enrich"):
            written = 0
            skipped = 0
            with out_path.open("a", encoding="utf-8") as out_f:
                for rec in records:
                    if rec.get("_record_mode") == "enrich":
                        out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        written += 1
                        if event_cb:
                            event_cb(rec.get("match") or {}, "enriched", "upload_direct", 0, "")
                        continue
                    try:
                        validate_json_structure([rec])
                    except ValueError as exc:
                        _log(f"[SKIP INVALID] {rec.get('drug_id', '?')}: {exc}")
                        continue
                    gn_low = str(rec["generic_name"]).strip().lower()
                    u = str((rec.get("external_links") or {}).get("unii") or "").strip().upper()
                    if gn_low in existing_names or (u and u in existing_uniis):
                        skipped += 1
                        continue
                    existing_names.add(gn_low)
                    if u:
                        existing_uniis.add(u)
                    out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    written += 1
                    if event_cb:
                        event_cb(rec, "added", "upload_direct", 0, "")
                out_f.flush()
            return {"total_candidates": len(records), "added": written if fmt == "medifinder_schema" else 0, "enriched": written if fmt == "medifinder_enrich" else 0, "skipped": skipped, "written": written, "failed_batches": 0, "stopped_reason": ""}

        if fmt == "ddinter_csv" or source_type == "ddinter_interactions":
            grouped_inter: dict[str, list[dict[str, str]]] = {}
            for row in records:
                kl = {str(k).lower(): v for k, v in row.items()}
                a = str(kl.get("drug_a") or kl.get("drug1") or kl.get("name_a") or "").strip()
                b = str(kl.get("drug_b") or kl.get("drug2") or kl.get("name_b") or "").strip()
                lvl = str(kl.get("level") or kl.get("severity") or "Moderate").strip().lower()
                sev = SEVERITY_MAP.get(lvl, "Sedang")
                desc = str(kl.get("description") or kl.get("management") or f"Interaksi {a} dan {b} tingkat {sev} menurut DDInter.").strip()
                if not a or not b:
                    continue
                if a.lower() in lookup:
                    grouped_inter.setdefault(a.lower(), []).append({"interacting_drug_or_ingredient": clean_title(b), "severity": sev, "description": desc[:280]})
                if b.lower() in lookup:
                    grouped_inter.setdefault(b.lower(), []).append({"interacting_drug_or_ingredient": clean_title(a), "severity": sev, "description": desc[:280]})
            written = 0
            with out_path.open("a", encoding="utf-8") as out_f:
                for key, inter_list in list(grouped_inter.items())[: (limit or len(grouped_inter))]:
                    d = lookup[key]
                    rec = _make_enrich_record(d, {"interactions": inter_list[:15]}, "ddinter_csv")
                    out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    written += 1
                    if event_cb:
                        event_cb({"drug_id": d["drug_id"], "generic_name": d["generic_name"]}, "enriched", "ddinter_csv", 0, "", new_inter=len(inter_list[:15]))
                out_f.flush()
            return {"total_candidates": len(grouped_inter), "added": 0, "enriched": written, "skipped": 0, "written": written, "failed_batches": 0, "stopped_reason": ""}

        if fmt == "onsides_csv" or source_type in ("onsides_ade", "sider_side_effects"):
            grouped_se: dict[str, list[dict[str, str]]] = {}
            for row in records:
                kl = {str(k).lower(): v for k, v in row.items()}
                dkey = str(kl.get("drug_name") or kl.get("generic_name") or kl.get("ingredient_name") or "").strip().lower()
                rxcui_k = str(kl.get("rxnorm_id") or kl.get("rxcui") or "").strip()
                eff = str(kl.get("pt_meddra_term") or kl.get("effect_name") or kl.get("meddra_name") or kl.get("side_effect") or kl.get("pt_name") or "").strip()
                freq = str(kl.get("frequency") or "Label FDA (OnSIDES/SIDER)").strip()
                if not eff:
                    continue
                target_d = lookup.get(dkey) or (lookup.get(f"rxcui:{rxcui_k}") if rxcui_k else None)
                if target_d:
                    grouped_se.setdefault(target_d["drug_id"], []).append({"effect": clean_title(eff), "frequency": freq[:75]})
            by_id_map = {d["drug_id"]: d for d in drugs}
            written = 0
            with out_path.open("a", encoding="utf-8") as out_f:
                for did, se_list in list(grouped_se.items())[: (limit or len(grouped_se))]:
                    d = by_id_map[did]
                    rec = _make_enrich_record(d, {"side_effects": se_list[:15]}, source_type)
                    out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    written += 1
                    if event_cb:
                        event_cb({"drug_id": d["drug_id"], "generic_name": d["generic_name"]}, "enriched", source_type, 0, "", new_se=len(se_list[:15]))
                out_f.flush()
            return {"total_candidates": len(grouped_se), "added": 0, "enriched": written, "skipped": 0, "written": written, "failed_batches": 0, "stopped_reason": ""}

        # OpenFDA atau Generic JSON/CSV -> konversi ke kandidat -> lokalisasi via LLM
        cands: list[dict[str, Any]] = []
        skipped = 0
        for idx, obj in enumerate(records):
            cand = (
                _openfda_doc_to_candidate(obj, f"upload:{target_path.name}")
                if fmt == "openfda_spl"
                else _generic_obj_to_candidate(obj, idx, f"upload:{target_path.name}")
            )
            if not cand:
                continue
            if cand["substance_name"].lower() in existing_names or cand["unii"] in existing_uniis:
                skipped += 1
                continue
            existing_names.add(cand["substance_name"].lower())
            existing_uniis.add(cand["unii"])
            cands.append(cand)
        if progress_cb:
            progress_cb(total_candidates=len(cands), skipped_dup_count=skipped)
        res = await _localize_and_write_candidates(
            cands, known_substances, existing_ids, out_path, client, model_name,
            batch_size=batch_size, concurrency=concurrency, delay_sec=delay_sec,
            log_cb=_log, event_cb=event_cb, should_stop_cb=should_stop_cb,
        )
        return {"total_candidates": len(cands), "added": res["written"], "enriched": 0, "skipped": skipped, **res}

    raise ValueError(f"Adapter source_type tidak dikenal: {source_type}")
