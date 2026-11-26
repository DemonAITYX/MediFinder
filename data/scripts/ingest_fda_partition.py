from __future__ import annotations

import argparse
import asyncio
import io
import json
import os
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from typing import Any, Iterator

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
from enrich_wikidata_ids import CACHE_PATH as WIKIDATA_CACHE_PATH
from enrich_wikidata_ids import query_wikidata_batch
from extract_openfda_faers import clean_title
from localize_1000_drugs import (
    _get_best_atc,
    assemble_drug_record,
    infer_skos_top_group_from_atc,
    load_env_file,
    localize_batch,
    sanitize_localized_payload,
    slugify,
)
from merge_contributions import list_contribution_files, load_contribution_file

BASE_DIR = Path(__file__).resolve().parents[2]
ENV_PATH = BASE_DIR / ".env"
DRUGS_JSON = BASE_DIR / "data" / "processed" / "drugs.json"
CONTRIBUTIONS_DIR = BASE_DIR / "data" / "contributions"
DEFAULT_DATA_DIR = BASE_DIR.parent / "DATA"
OPENFDA_MANIFEST_URL = "https://api.fda.gov/download.json"

UNII_RE = re.compile(r"^[A-Z0-9]{10}$")


def iter_results_from_stream(stream: io.TextIOBase) -> Iterator[dict[str, Any]]:
    """Streaming parser hemat memori untuk bulk JSON OpenFDA (baik file .json maupun dalam .json.zip)."""
    decoder = json.JSONDecoder()
    chunk_size = 4 * 1024 * 1024
    buf_str = ""
    in_array = False

    while True:
        chunk = stream.read(chunk_size)
        if not chunk and not buf_str:
            break
        buf_str += chunk

        if not in_array:
            idx = buf_str.find('"results"')
            if idx == -1:
                buf_str = buf_str[-64:]
                if not chunk:
                    break
                continue
            bracket = buf_str.find("[", idx)
            if bracket == -1:
                if not chunk:
                    break
                continue
            buf_str = buf_str[bracket + 1 :]
            in_array = True

        pos = 0
        length = len(buf_str)
        while pos < length:
            while pos < length and buf_str[pos] in " \r\n\t,":
                pos += 1
            if pos >= length:
                break
            if buf_str[pos] == "]":
                return
            try:
                obj, next_pos = decoder.raw_decode(buf_str, pos)
                if isinstance(obj, dict):
                    yield obj
                pos = next_pos
            except json.JSONDecodeError:
                break

        buf_str = buf_str[pos:]
        if not chunk and buf_str.strip() in ("", "]", "}"):
            break


def iter_openfda_label_file(path: Path) -> Iterator[dict[str, Any]]:
    """Membaca stream record OpenFDA dari file .json atau langsung dari arsip .json.zip."""
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path, "r") as zf:
            json_members = [m for m in zf.namelist() if m.lower().endswith(".json")]
            if not json_members:
                raise ValueError(f"Arsip ZIP tidak berisi file .json: {path}")
            with zf.open(json_members[0], "r") as raw_f:
                with io.TextIOWrapper(raw_f, encoding="utf-8") as text_f:
                    yield from iter_results_from_stream(text_f)
    else:
        with path.open("r", encoding="utf-8") as text_f:
            yield from iter_results_from_stream(text_f)


def fetch_label_manifest() -> tuple[str, list[dict[str, Any]]]:
    """Mengambil daftar partisi resmi OpenFDA /drug/label dari api.fda.gov/download.json."""
    with httpx.Client(timeout=30.0, follow_redirects=True) as client:
        resp = client.get(OPENFDA_MANIFEST_URL, headers={"User-Agent": "MediFinder/4.0"})
        resp.raise_for_status()
        manifest = resp.json()
    label_meta = manifest["results"]["drug"]["label"]
    export_date = str(label_meta.get("export_date") or manifest.get("meta", {}).get("last_updated") or "")
    partitions = label_meta.get("partitions") or []
    return export_date, partitions


def download_partition(part_info: dict[str, Any], dest_dir: Path) -> Path:
    """Mengunduh satu file partisi OpenFDA .json.zip ke folder DATA lokal (skip jika sudah ada)."""
    url = str(part_info["file"])
    filename = url.rsplit("/", 1)[-1]
    dest_dir.mkdir(parents=True, exist_ok=True)
    zip_path = dest_dir / filename
    json_path = dest_dir / filename.removesuffix(".zip")

    if json_path.exists() and json_path.stat().st_size > 1024 * 1024:
        print(f"  [CACHE] Menggunakan file JSON lokal yang sudah ada: {json_path}")
        return json_path
    if zip_path.exists() and zip_path.stat().st_size > 1024 * 1024:
        print(f"  [CACHE] Menggunakan arsip ZIP lokal yang sudah ada: {zip_path}")
        return zip_path

    size_mb = part_info.get("size_mb", "?")
    print(f"  [DOWNLOAD] Mengunduh {filename} ({size_mb} MB) dari {url} ...")
    tmp_path = zip_path.with_suffix(".zip.part")
    downloaded = 0
    t0 = time.time()
    with httpx.Client(timeout=300.0, follow_redirects=True) as client:
        with client.stream("GET", url, headers={"User-Agent": "MediFinder/4.0"}) as resp:
            resp.raise_for_status()
            with tmp_path.open("wb") as out_f:
                for chunk in resp.iter_bytes(chunk_size=1024 * 1024):
                    out_f.write(chunk)
                    downloaded += len(chunk)
                    mb = downloaded / (1024 * 1024)
                    if downloaded % (20 * 1024 * 1024) < len(chunk):
                        print(f"    ... {mb:.1f} MB terunduh ({time.time() - t0:.0f}s)", flush=True)
    tmp_path.replace(zip_path)
    print(f"  [OK] Selesai mengunduh {zip_path} ({downloaded / (1024 * 1024):.1f} MB dalam {time.time() - t0:.1f}s)")
    return zip_path


def load_existing_keys(
    drugs_json_path: Path,
    contributions_dir: Path,
    include_remote_branches: bool = False,
) -> tuple[set[str], set[str], set[str], dict[str, dict[str, str]]]:
    """Memuat UNII, nama generik, dan drug_id yang sudah ada (lokal + branch remote PR aktif) agar bebas duplikasi."""
    existing_uniis: set[str] = set()
    existing_names: set[str] = set()
    existing_ids: set[str] = set()
    known_substances: dict[str, dict[str, str]] = {}

    def register(drug: dict[str, Any]) -> bool:
        did = str(drug.get("drug_id") or "").strip()
        if did:
            existing_ids.add(did)
        gname = str(drug.get("generic_name") or "").strip()
        ext = drug.get("external_links") or {}
        unii = str(ext.get("unii") or "").strip().upper()
        is_new_unii = bool(unii and unii not in existing_uniis)
        if unii:
            existing_uniis.add(unii)
        if gname:
            low = gname.lower()
            existing_names.add(low)
            known_substances[low] = {"display_name": gname, "unii": unii}
        return is_new_unii

    if drugs_json_path.exists():
        for d in json.loads(drugs_json_path.read_text(encoding="utf-8")):
            register(d)

    for fp in list_contribution_files(contributions_dir):
        for line in fp.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                register(json.loads(line))
            except json.JSONDecodeError:
                continue

    if include_remote_branches and (BASE_DIR / ".git").exists():
        try:
            subprocess.run(
                ["git", "fetch", "origin", "--quiet"],
                cwd=str(BASE_DIR),
                capture_output=True,
                text=True,
                timeout=10,
            )
            refs_proc = subprocess.run(
                ["git", "for-each-ref", "--format=%(refname:short)", "refs/remotes/origin/"],
                cwd=str(BASE_DIR),
                capture_output=True,
                text=True,
                timeout=5,
            )
            if refs_proc.returncode == 0:
                for ref in refs_proc.stdout.splitlines():
                    ref = ref.strip()
                    if not ref or ref.endswith("/HEAD"):
                        continue
                    tree_proc = subprocess.run(
                        ["git", "ls-tree", "-r", "--name-only", ref, "--", "data/contributions"],
                        cwd=str(BASE_DIR),
                        capture_output=True,
                        text=True,
                        timeout=5,
                    )
                    if tree_proc.returncode != 0:
                        continue
                    for rel_path in tree_proc.stdout.splitlines():
                        rel_path = rel_path.strip()
                        if not rel_path.endswith(".jsonl"):
                            continue
                        show_proc = subprocess.run(
                            ["git", "show", f"{ref}:{rel_path}"],
                            cwd=str(BASE_DIR),
                            capture_output=True,
                            text=True,
                            encoding="utf-8",
                            errors="replace",
                            timeout=10,
                        )
                        if show_proc.returncode != 0:
                            continue
                        added_from_remote = 0
                        for ln in show_proc.stdout.splitlines():
                            ln = ln.strip()
                            if not ln:
                                continue
                            try:
                                if register(json.loads(ln)):
                                    added_from_remote += 1
                            except json.JSONDecodeError:
                                continue
                        if added_from_remote > 0:
                            print(
                                f"  [REMOTE] Terdeteksi {ref}:{rel_path} (+{added_from_remote} UNII aktif dilewati otomatis agar bebas bentrok)."
                            )
        except Exception:
            pass

    return existing_uniis, existing_names, existing_ids, known_substances


def scan_partition_candidates(
    input_paths: list[Path],
    existing_uniis: set[str],
    existing_names: set[str],
) -> tuple[list[dict[str, Any]], int]:
    """Memindai partisi OpenFDA drug-label dan memilih zat aktif tunggal baru terlengkap per UNII."""
    best_by_unii: dict[str, tuple[int, dict[str, Any], str]] = {}
    scanned = 0

    for fp in input_paths:
        print(f"  [SCAN] Memindai {fp.name} ...", flush=True)
        for doc in iter_openfda_label_file(fp):
            scanned += 1
            openfda = doc.get("openfda") or {}
            uniis = openfda.get("unii") or []
            subs = openfda.get("substance_name") or []
            if len(uniis) != 1 or len(subs) > 1:
                continue

            unii = str(uniis[0]).strip().upper()
            if not UNII_RE.match(unii) or unii in existing_uniis:
                continue

            raw_name = (subs[0] if subs else (openfda.get("generic_name") or [""])[0]) or ""
            sub_name = clean_title(str(raw_name))
            if not sub_name or len(sub_name) < 3 or sub_name.lower() in existing_names:
                continue

            if not doc.get("indications_and_usage") or not doc.get("dosage_and_administration"):
                continue

            score = _label_richness_score(doc)
            prev = best_by_unii.get(unii)
            if prev is None or score > prev[0]:
                lbl = summarize_label_doc(doc)
                if not lbl.get("indications_and_usage") or not lbl.get("dosage_and_administration"):
                    continue
                is_otc = any("OTC" in pt for pt in (lbl.get("product_type") or [])) and not any(
                    "PRESCRIPTION" in pt for pt in (lbl.get("product_type") or [])
                )
                sub_entry: dict[str, Any] = {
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
                    "_source_partition": fp.name,
                    "_richness_score": score,
                }
                best_by_unii[unii] = (score, sub_entry, fp.name)

    ranked = sorted(
        best_by_unii.values(),
        key=lambda x: (-x[0], x[1]["substance_name"]),
    )
    return [item[1] for item in ranked], scanned


async def enrich_candidates(
    candidates: list[dict[str, Any]],
    known_substances: dict[str, dict[str, str]],
    skip_wikidata: bool = False,
    skip_rxclass: bool = False,
) -> dict[str, dict[str, str]]:
    """Memperkaya kandidat baru dengan interaksi SPL, Wikidata (DrugBank/ATC/CAS/DBpedia), dan NIH RxClass."""
    # 1. Interaksi SPL lokal
    combined_known = dict(known_substances)
    for sub in candidates:
        combined_known[sub["substance_name"].lower()] = {
            "display_name": sub["substance_name"],
            "unii": sub["unii"],
        }
    mega_regex = build_interaction_regex(combined_known)
    for sub in candidates:
        lbl = sub.get("fda_label") or {}
        raw_inter = lbl.pop("drug_interactions_raw", "")
        self_names = {sub["substance_name"].lower()} | {g.lower() for g in sub.get("generic_names", [])}
        lbl["label_interactions"] = extract_label_interactions_fast(
            raw_inter,
            self_names=self_names,
            self_unii=sub["unii"],
            known_substances=combined_known,
            mega_regex=mega_regex,
        )

    # 2. Wikidata SPARQL cache + batch query
    wd_cache: dict[str, dict[str, str]] = {}
    if WIKIDATA_CACHE_PATH.exists():
        try:
            wd_cache = json.loads(WIKIDATA_CACHE_PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            wd_cache = {}

    if not skip_wikidata:
        missing_uniis = [s["unii"] for s in candidates if s["unii"] not in wd_cache]
        if missing_uniis:
            print(f"  [WIKIDATA] Mengambil DrugBank/ATC/CAS untuk {len(missing_uniis)} UNII baru ...", flush=True)
            with httpx.Client(timeout=45.0, follow_redirects=True) as sync_client:
                for start in range(0, len(missing_uniis), 80):
                    chunk = missing_uniis[start : start + 80]
                    res = query_wikidata_batch(sync_client, chunk)
                    for u in chunk:
                        wd_cache[u] = res.get(u, {})
                    time.sleep(0.5)
            WIKIDATA_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
            WIKIDATA_CACHE_PATH.write_text(
                json.dumps(wd_cache, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

    # 3. NIH RxClass fallback ATC
    if not skip_rxclass:
        need_rx = [
            s
            for s in candidates
            if not _get_best_atc(s, wd_cache.get(s["unii"], {})) and (s.get("rxcui") or [])
        ]
        if need_rx:
            print(f"  [RXCLASS] Mengambil kode WHO ATC untuk {len(need_rx)} obat via NIH RxClass ...", flush=True)
            sem = asyncio.Semaphore(4)
            async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as aclient:
                tasks = [
                    fetch_atc_from_rxclass(aclient, str(s["rxcui"][0]), sem)
                    for s in need_rx
                ]
                results = await asyncio.gather(*tasks)
            for s, atc_list in zip(need_rx, results):
                if atc_list:
                    s["atc_classes"] = atc_list
                    s["atc_code"] = atc_list[0]["code"]

    return wd_cache


def build_deterministic_localized(sub: dict[str, Any], atc_code: str) -> dict[str, Any]:
    """Fallback lokalisasi deterministik tanpa LLM (hanya untuk mode --no-llm / uji cepat)."""
    lbl = sub.get("fda_label") or {}
    pc = sub.get("pharmacologic_classes") or {}
    tclass = (pc.get("epc") or ["Agen Farmakologis Terstandar"])[0]
    top_group = infer_skos_top_group_from_atc(atc_code, pc.get("epc") or [])
    raw_ind = str(lbl.get("indications_and_usage") or "").split(".")[0][:70].strip()
    return sanitize_localized_payload(
        {
            "therapeutic_class": tclass,
            "skos_top_group": top_group,
            "description": f"{sub['substance_name']} merupakan sediaan farmasi golongan {tclass} berdasarkan monograf resmi OpenFDA SPL.",
            "mechanism_of_action_id": str(
                lbl.get("mechanism_of_action")
                or lbl.get("clinical_pharmacology")
                or f"Bekerja sebagai {tclass} sesuai monograf klinis OpenFDA SPL."
            )[:480],
            "indications": [raw_ind] if raw_ind else [f"Terapi {tclass}"],
            "indication_synonyms": {},
            "dosage": {
                "adult": str(lbl.get("dosage_and_administration") or "")[:280],
                "pediatric": str(lbl.get("pediatric_use") or "Lihat monograf klinis / atas anjuran dokter.")[:220],
                "max_daily_dose": str(lbl.get("max_daily_dose") or "Sesuai anjuran dokter dan batas toleransi klinis.")[:180],
                "administration_route": ", ".join((sub.get("routes") or ["Oral"])[:2]),
            },
            "dosage_form": "Sediaan Farmasi Standar",
            "side_effects": [],
            "interactions": [],
            "food_interactions": [],
        },
        sub,
        atc_code,
    )


def parse_shard(shard_str: str | None) -> tuple[int, int]:
    if not shard_str:
        return 1, 1
    m = re.fullmatch(r"(\d+)/(\d+)", shard_str.strip())
    if not m:
        raise ValueError(f"Format --shard tidak valid: {shard_str!r} (contoh: 1/4)")
    idx, total = int(m.group(1)), int(m.group(2))
    if idx < 1 or total < 1 or idx > total:
        raise ValueError(f"Nilai --shard harus 1 <= k <= N, didapat {idx}/{total}")
    return idx, total


async def run_ingest(args: argparse.Namespace) -> int:
    if args.list_parts:
        export_date, parts = fetch_label_manifest()
        print(f"OpenFDA /drug/label Bulk Partitions (export_date={export_date}, total={len(parts)} partisi):")
        for idx, p in enumerate(parts, start=1):
            print(f"  Part {idx:02d} | {p['size_mb']:>6} MB | {p['records']:>6} label | {p['file']}")
        return 0

    input_paths: list[Path] = []
    part_tag = "custom"
    if args.part:
        part_nums = [int(x.strip()) for x in args.part.split(",") if x.strip()]
        export_date, parts = fetch_label_manifest()
        print(f"OpenFDA Manifest /drug/label (export={export_date}, total {len(parts)} partisi)")
        for num in part_nums:
            if num < 1 or num > len(parts):
                print(f"ERROR: Nomor partisi {num} di luar rentang 1..{len(parts)}", file=sys.stderr)
                return 1
            input_paths.append(download_partition(parts[num - 1], args.data_dir))
        part_tag = "part" + "-".join(f"{n:02d}" for n in part_nums)

    if args.input:
        for ip in args.input:
            if not ip.exists():
                print(f"ERROR: File input tidak ditemukan: {ip}", file=sys.stderr)
                return 1
            input_paths.append(ip)
        if not args.part:
            part_tag = slugify(args.input[0].stem)[:24]

    if not input_paths:
        print(
            "ERROR: Wajib menentukan --part <nomor> (mis. --part 1) atau --input <path file .json/.zip>.",
            file=sys.stderr,
        )
        return 1

    contributor_slug = slugify(args.contributor)
    out_path = (args.output or (CONTRIBUTIONS_DIR / f"{contributor_slug}_{part_tag}.jsonl")).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    shard_idx, shard_total = parse_shard(args.shard)

    existing_uniis, existing_names, existing_ids, known_substances = load_existing_keys(
        DRUGS_JSON,
        CONTRIBUTIONS_DIR,
        include_remote_branches=not getattr(args, "skip_remote_check", False),
    )
    print(
        f"Baseline terdeteksi: {len(existing_uniis)} UNII & {len(existing_ids)} drug_id sudah ada "
        f"(otomatis dilewati agar bebas duplikat)."
    )

    candidates, scanned = scan_partition_candidates(input_paths, existing_uniis, existing_names)
    if shard_total > 1:
        candidates = [c for i, c in enumerate(candidates) if (i % shard_total) == (shard_idx - 1)]
    if args.limit > 0:
        candidates = candidates[: args.limit]

    print(
        f"Hasil scan: {scanned} label SPL dipindai -> {len(candidates)} kandidat zat aktif baru terpilih "
        f"(shard {shard_idx}/{shard_total})."
    )
    if not candidates:
        print("Tidak ada obat baru yang tersisa pada partisi/shard ini.")
        return 0

    wd_cache = await enrich_candidates(
        candidates,
        known_substances,
        skip_wikidata=args.skip_wikidata,
        skip_rxclass=args.skip_rxclass,
    )

    # Siapkan LLM bila tidak --no-llm
    client: AsyncOpenAI | None = None
    model_name = "deterministic-template"
    if not args.no_llm:
        env_vals = load_env_file(ENV_PATH)
        base_url = os.environ.get("LLM_BASE_URL") or env_vals.get("LLM_BASE_URL") or ""
        api_key = os.environ.get("LLM_API_KEY") or env_vals.get("LLM_API_KEY") or "local-router"
        model_name = os.environ.get("LLM_MODEL") or env_vals.get("LLM_MODEL") or "deepseek-chat"
        if not base_url:
            print(
                "ERROR: LLM_BASE_URL belum diset di .env. Isi .env atau jalankan dengan --no-llm untuk mode uji template.",
                file=sys.stderr,
            )
            return 1
        if "host.docker.internal" in base_url and not Path("/.dockerenv").exists():
            base_url = base_url.replace("host.docker.internal", "127.0.0.1")
        client = AsyncOpenAI(api_key=api_key, base_url=base_url, timeout=90.0)
        print(f"Mode lokalisasi: LLM ({model_name} @ {base_url}) -> output: {out_path}")
    else:
        print(f"Mode lokalisasi: DETERMINISTIK (--no-llm) -> output: {out_path}")

    written = 0
    failed_batches = 0
    t0 = time.time()

    with out_path.open("a", encoding="utf-8") as out_f:
        if args.no_llm:
            for sub in candidates:
                wd = wd_cache.get(sub["unii"], {})
                loc = build_deterministic_localized(sub, _get_best_atc(sub, wd))
                rec = assemble_drug_record(sub, wd, loc, existing_ids)
                rec["_contribution_meta"] = {
                    "contributor": args.contributor,
                    "source_partition": sub.get("_source_partition", ""),
                    "skos_top_group": loc["skos_top_group"],
                    "indication_synonyms": loc.get("indication_synonyms") or {},
                    "localization_mode": "deterministic-template",
                }
                out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                written += 1
        else:
            assert client is not None
            sem = asyncio.Semaphore(args.concurrency)
            batches: list[list[tuple[dict[str, Any], dict[str, str]]]] = [
                [(sub, wd_cache.get(sub["unii"], {})) for sub in candidates[i : i + args.batch_size]]
                for i in range(0, len(candidates), args.batch_size)
            ]

            async def _run_batch(
                bp: list[tuple[dict[str, Any], dict[str, str]]],
            ) -> tuple[list[tuple[dict[str, Any], dict[str, str]]], dict[str, dict[str, Any]], str | None]:
                out_map, err = await localize_batch(sem, client, model_name, bp)
                if args.delay > 0:
                    await asyncio.sleep(args.delay)
                return bp, out_map, err

            tasks = [asyncio.create_task(_run_batch(bp)) for bp in batches]
            stop_balance = False
            for fut in asyncio.as_completed(tasks):
                bp, out_map, err = await fut
                if err and err.startswith("INSUFFICIENT_BALANCE:"):
                    print(f"  [STOP] Saldo API tidak mencukupi: {err[:180]}", file=sys.stderr)
                    stop_balance = True
                    for t in tasks:
                        if not t.done():
                            t.cancel()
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
                        rec = assemble_drug_record(sub, wd, loc, existing_ids)
                        rec["_contribution_meta"] = {
                            "contributor": args.contributor,
                            "source_partition": sub.get("_source_partition", ""),
                            "skos_top_group": loc["skos_top_group"],
                            "indication_synonyms": loc.get("indication_synonyms") or {},
                            "localization_mode": f"llm:{model_name}",
                        }
                        out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        written += 1
                    out_f.flush()
                elapsed = time.time() - t0
                print(
                    f"  Progres: +{written}/{len(candidates)} obat tersimpan ke {out_path.name} "
                    f"(gagal-batch={failed_batches}, {elapsed:.0f}s)",
                    flush=True,
                )
            if stop_balance:
                await asyncio.gather(*tasks, return_exceptions=True)

    entries, errs = load_contribution_file(out_path)
    if errs:
        print(f"PERINGATAN: Ditemukan {len(errs)} masalah validasi pada {out_path.name}:", file=sys.stderr)
        for e in errs[:10]:
            print(f"  - {e}", file=sys.stderr)
        return 1

    print(f"\nINGEST PARTISI SUKSES ({time.time() - t0:.1f}s):")
    print(f"  - File kontribusi : {out_path} (total {len(entries)} obat valid, +{written} sesi ini)")
    print("  - Langkah berikutnya:")
    print(f"      git add {out_path.relative_to(BASE_DIR).as_posix()}")
    print(f'      git commit -m "feat(data): tambah {written} obat OpenFDA ({part_tag}) oleh {args.contributor}"')
    print("      git push -u origin HEAD")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Ingest & lokalisasi partisi OpenFDA /drug/label ke file shard anti-konflik data/contributions/*.jsonl"
    )
    parser.add_argument(
        "--list-parts",
        action="store_true",
        help="Tampilkan daftar 14 partisi resmi OpenFDA /drug/label beserta link download & ukuran",
    )
    parser.add_argument(
        "--part",
        type=str,
        default="",
        help="Nomor partisi resmi OpenFDA /drug/label (1-14), bisa lebih dari satu dipisah koma (mis. --part 1 atau --part 1,2)",
    )
    parser.add_argument(
        "--input",
        type=Path,
        nargs="*",
        default=[],
        help="Path file lokal OpenFDA .json atau .json.zip (jika sudah download manual)",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help="Folder penyimpanan arsip mentah OpenFDA di luar repo Git (default: ../DATA)",
    )
    parser.add_argument(
        "--contributor",
        type=str,
        default="tim",
        help="Nama/handle kontributor untuk penamaan file shard (mis. bayu, vshndrr, albariqi, yopal, nabil)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Override path file output JSONL (default: data/contributions/<contributor>_part<NN>.jsonl)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=100,
        help="Jumlah maksimal obat baru per eksekusi (default: 100, 0 = semua obat baru dalam partisi)",
    )
    parser.add_argument(
        "--shard",
        type=str,
        default="",
        help="Opsional pemecah partisi k/N bila 2+ orang membagi partisi yang sama (mis. 1/2)",
    )
    parser.add_argument("--batch-size", type=int, default=3, help="Jumlah obat per request LLM (default: 3)")
    parser.add_argument("--concurrency", type=int, default=3, help="Jumlah batch LLM paralel (default: 3)")
    parser.add_argument("--delay", type=float, default=0.2, help="Jeda antar gelombang LLM dalam detik")
    parser.add_argument(
        "--no-llm",
        action="store_true",
        help="Gunakan template deterministik tanpa panggil LLM (untuk uji cepat / tanpa API key)",
    )
    parser.add_argument("--skip-wikidata", action="store_true", help="Lewati query Wikidata SPARQL")
    parser.add_argument("--skip-rxclass", action="store_true", help="Lewati query NIH RxClass")
    parser.add_argument(
        "--skip-remote-check",
        action="store_true",
        help="Lewati pengecekan file data/contributions/*.jsonl di branch remote origin/*",
    )
    args = parser.parse_args()
    return asyncio.run(run_ingest(args))


if __name__ == "__main__":
    raise SystemExit(main())
