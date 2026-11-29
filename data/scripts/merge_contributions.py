from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from validate_and_convert import (
    ATC_RELAXED_RE,
    DRUGBANK_ID_RE,
    VALID_SEVERITIES,
    validate_json_structure,
)

BASE_DIR = Path(__file__).resolve().parents[2]
DEFAULT_CONTRIBUTIONS_DIR = BASE_DIR / "data" / "contributions"
DEFAULT_RUNTIME_CONTRIBUTIONS_DIR = BASE_DIR / "runtime" / "contributions"
DEFAULT_DRUGS_JSON = BASE_DIR / "data" / "processed" / "drugs.json"
DEFAULT_SKOS_META_JSON = BASE_DIR / "data" / "staging" / "localized_skos_metadata.json"

UNII_RE = re.compile(r"^[A-Z0-9]{10}$")

GENERIC_STRENGTH_MARKERS = (
    "sesuai kekuatan",
    "lihat label",
    "sesuai label",
    "tidak diketahui",
)
GENERIC_FREQ_MARKERS = (
    "frekuensi tidak diketahui",
    "dilaporkan pada uji klinis",
)

SKOS_TOP_GROUPS: set[str] = {
    "kelas_top_analgesik-antiinflamasi",
    "kelas_top_antibiotik",
    "kelas_top_antijamur-antivirus",
    "kelas_top_kardiovaskular",
    "kelas_top_hematologi-antitrombotik",
    "kelas_top_endokrin-metabolik",
    "kelas_top_alergi-imunologi",
    "kelas_top_kortikosteroid-imunomodulator",
    "kelas_top_saluran-napas",
    "kelas_top_saluran-cerna",
    "kelas_top_saraf-psikiatri",
    "kelas_top_vitamin-nutrisi",
    "kelas_top_onkologi-antineoplastik",
    "kelas_top_dermatologi",
    "kelas_top_genitourinari-reproduksi",
    "kelas_top_organ-sensorik",
    "kelas_top_antidot-diagnostik",
}


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "obat"


def strip_meta(record: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Memisahkan metadata internal kontribusi (_contribution_meta) dari payload drugs.json."""
    clean = dict(record)
    meta = clean.pop("_contribution_meta", None)
    if not isinstance(meta, dict):
        meta = {}
    return clean, meta


def _validate_enrichment_entry(
    obj: dict[str, Any],
    meta: dict[str, Any],
    file_name: str,
    line_no: int,
) -> tuple[dict[str, Any], dict[str, Any], str | None]:
    """Memvalidasi satu baris shard enrichment (_record_mode='enrich')."""
    match = obj.get("match")
    patch = obj.get("patch")
    if not isinstance(match, dict) or not any(
        str(match.get(k) or "").strip() for k in ("drug_id", "unii", "generic_name")
    ):
        return {}, {}, f"{file_name}:{line_no}: enrichment wajib memiliki match (drug_id/unii/generic_name)."
    if not isinstance(patch, dict) or not patch:
        return {}, {}, f"{file_name}:{line_no}: enrichment wajib memiliki objek patch tidak kosong."

    match_unii = str(match.get("unii") or "").strip().upper()
    if match_unii and not UNII_RE.match(match_unii):
        return {}, {}, f"{file_name}:{line_no}: format match.unii tidak valid '{match_unii}'"

    for inter in patch.get("interactions") or []:
        if (
            not isinstance(inter, dict)
            or not inter.get("interacting_drug_or_ingredient")
            or not inter.get("severity")
            or not inter.get("description")
        ):
            return {}, {}, f"{file_name}:{line_no}: patch.interactions tidak lengkap."
        if inter["severity"] not in VALID_SEVERITIES:
            return {}, {}, f"{file_name}:{line_no}: severity interaksi patch tidak valid '{inter['severity']}'"

    for se in patch.get("side_effects") or []:
        if not isinstance(se, dict) or not se.get("effect") or not se.get("frequency"):
            return {}, {}, f"{file_name}:{line_no}: patch.side_effects wajib memiliki effect & frequency."

    for ing in patch.get("active_ingredients") or []:
        if not isinstance(ing, dict) or not ing.get("name") or not ing.get("strength"):
            return {}, {}, f"{file_name}:{line_no}: patch.active_ingredients wajib memiliki name & strength."

    ext = patch.get("external_links") or {}
    if isinstance(ext, dict):
        atc = str(ext.get("atc_code") or "").strip().upper()
        if atc and not ATC_RELAXED_RE.match(atc):
            return {}, {}, f"{file_name}:{line_no}: format ATC patch tidak valid '{atc}'"
        db_id = str(ext.get("drugbank_id") or "").strip()
        if db_id and not DRUGBANK_ID_RE.match(db_id):
            return {}, {}, f"{file_name}:{line_no}: format DrugBank ID patch tidak valid '{db_id}'"
        p_unii = str(ext.get("unii") or "").strip().upper()
        if p_unii and not UNII_RE.match(p_unii):
            return {}, {}, f"{file_name}:{line_no}: format UNII patch tidak valid '{p_unii}'"

    enrich_meta = dict(meta)
    enrich_meta["_record_mode"] = "enrich"
    enrich_meta["_match"] = match
    return dict(patch), enrich_meta, None


def _is_generic_marker(val: str, markers: tuple[str, ...]) -> bool:
    low = (val or "").strip().lower()
    return not low or any(m in low for m in markers)


def _apply_enrichment_patch(target: dict[str, Any], patch: dict[str, Any]) -> bool:
    """Menggabungkan patch relasi/efek samping/zat aktif/link ke entitas obat eksisting tanpa duplikasi."""
    changed = False
    is_ioni = target.get("catalog_source", "IONI-ID") == "IONI-ID"

    # 1. Interactions
    new_inters = patch.get("interactions") or []
    if isinstance(new_inters, list) and new_inters:
        cur_inters = target.setdefault("interactions", [])
        seen_t = {
            str(x.get("interacting_drug_or_ingredient") or "").strip().lower()
            for x in cur_inters
            if isinstance(x, dict)
        }
        for inter in new_inters:
            if len(cur_inters) >= 40:
                break
            tgt_name = str(inter.get("interacting_drug_or_ingredient") or "").strip()
            key = tgt_name.lower()
            if not key or key in seen_t or key == str(target.get("generic_name") or "").strip().lower():
                continue
            seen_t.add(key)
            cur_inters.append(
                {
                    "interacting_drug_or_ingredient": tgt_name[:120],
                    "severity": inter["severity"],
                    "description": str(inter["description"]).strip()[:300],
                }
            )
            changed = True

    # 2. Side effects (dedupe + upgrade frekuensi generik)
    new_ses = patch.get("side_effects") or []
    if isinstance(new_ses, list) and new_ses:
        cur_ses = target.setdefault("side_effects", [])
        by_eff = {
            str(x.get("effect") or "").strip().lower(): x
            for x in cur_ses
            if isinstance(x, dict) and x.get("effect")
        }
        for se in new_ses:
            eff_name = str(se.get("effect") or "").strip()
            freq_val = str(se.get("frequency") or "").strip()
            if not eff_name or not freq_val:
                continue
            key = eff_name.lower()
            if key in by_eff:
                existing = by_eff[key]
                if _is_generic_marker(existing.get("frequency", ""), GENERIC_FREQ_MARKERS) and not _is_generic_marker(
                    freq_val, GENERIC_FREQ_MARKERS
                ):
                    existing["frequency"] = freq_val[:80]
                    changed = True
            elif len(cur_ses) < 25:
                item = {"effect": eff_name[:140], "frequency": freq_val[:80]}
                cur_ses.append(item)
                by_eff[key] = item
                changed = True

    # 3. Active ingredients (upgrade kekuatan generik atau tambah yang kurang)
    new_ings = patch.get("active_ingredients") or []
    if isinstance(new_ings, list) and new_ings:
        cur_ings = target.setdefault("active_ingredients", [])
        by_ing = {
            str(x.get("name") or "").strip().lower(): x
            for x in cur_ings
            if isinstance(x, dict) and x.get("name")
        }
        for ing in new_ings:
            iname = str(ing.get("name") or "").strip()
            istrength = str(ing.get("strength") or "").strip()
            if not iname or not istrength:
                continue
            key = iname.lower()
            if key in by_ing:
                existing = by_ing[key]
                if _is_generic_marker(existing.get("strength", ""), GENERIC_STRENGTH_MARKERS) and not _is_generic_marker(
                    istrength, GENERIC_STRENGTH_MARKERS
                ):
                    existing["strength"] = istrength[:120]
                    changed = True
            elif not is_ioni and len(cur_ings) == 1 and len(new_ings) == 1:
                # Perbarui strength jika patch merujuk zat yang sama dengan ejaan sedikit berbeda (salt/base)
                if _is_generic_marker(cur_ings[0].get("strength", ""), GENERIC_STRENGTH_MARKERS) and not _is_generic_marker(
                    istrength, GENERIC_STRENGTH_MARKERS
                ):
                    cur_ings[0]["strength"] = istrength[:120]
                    changed = True

    # 4. Food interactions
    new_fi = patch.get("food_interactions") or []
    if isinstance(new_fi, list) and new_fi:
        cur_fi = target.setdefault("food_interactions", [])
        placeholder = "ikuti petunjuk konsumsi terhadap makanan pada label resmi"
        clean_new = [str(f).strip() for f in new_fi if str(f).strip()]
        if clean_new and len(cur_fi) == 1 and placeholder in cur_fi[0].lower():
            cur_fi.clear()
        seen_fi = {str(x).strip().lower() for x in cur_fi}
        for fi in clean_new:
            if fi.lower() not in seen_fi and len(cur_fi) < 5:
                seen_fi.add(fi.lower())
                cur_fi.append(fi[:220])
                changed = True

    # 5. External links
    patch_ext = patch.get("external_links") or {}
    if isinstance(patch_ext, dict) and patch_ext:
        cur_ext = target.setdefault("external_links", {})
        for key in (
            "atc_code",
            "drugbank_id",
            "drugbank_url",
            "cas_number",
            "unii",
            "rxcui",
            "dbpedia_uri",
            "pubchem_cid",
            "chembl_id",
            "bioavailability",
            "elimination_half_life",
        ):
            val = patch_ext.get(key)
            if val is None:
                continue
            val_s = str(val).strip()
            if val_s and not str(cur_ext.get(key) or "").strip():
                cur_ext[key] = val_s
                changed = True

    # 6. Pharmacologic classes
    patch_pc = patch.get("pharmacologic_classes") or {}
    if isinstance(patch_pc, dict) and patch_pc:
        cur_pc = target.setdefault("pharmacologic_classes", {})
        for k in ("epc", "moa", "pe", "cs"):
            vals = patch_pc.get(k) or []
            if isinstance(vals, list) and vals:
                bucket = cur_pc.setdefault(k, [])
                for v in vals:
                    vs = str(v).strip()
                    if vs and vs not in bucket and len(bucket) < 8:
                        bucket.append(vs)
                        changed = True

    # 7. Mechanism of action (hanya isi jika belum spesifik & bukan IONI-ID)
    patch_moa = str(patch.get("mechanism_of_action_id") or "").strip()
    if patch_moa and not is_ioni:
        cur_moa = str(target.get("mechanism_of_action_id") or "").strip()
        if not cur_moa or cur_moa.startswith("Bekerja sebagai "):
            target["mechanism_of_action_id"] = patch_moa[:550]
            changed = True

    # 8. FAERS safety profile
    patch_fa = patch.get("faers_safety_profile")
    if isinstance(patch_fa, dict) and patch_fa:
        cur_fa = target.get("faers_safety_profile")
        cur_rep = int((cur_fa or {}).get("primary_suspect_reports") or 0)
        new_rep = int(patch_fa.get("primary_suspect_reports") or 0)
        if not cur_fa or new_rep > cur_rep:
            target["faers_safety_profile"] = patch_fa
            changed = True

    return changed


def load_contribution_file(path: Path) -> tuple[list[tuple[dict[str, Any], dict[str, Any]]], list[str]]:
    """Membaca & memvalidasi satu file .jsonl kontribusi obat (new_drugs dan enrich) secara ketat."""
    errors: list[str] = []
    entries: list[tuple[dict[str, Any], dict[str, Any]]] = []
    seen_ids: set[str] = set()
    seen_uniis: set[str] = set()

    raw_lines = path.read_text(encoding="utf-8").splitlines()
    for line_no, raw in enumerate(raw_lines, start=1):
        line = raw.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            errors.append(f"{path.name}:{line_no}: JSON tidak valid ({exc})")
            continue
        if not isinstance(obj, dict):
            errors.append(f"{path.name}:{line_no}: setiap baris wajib berupa JSON object.")
            continue

        clean, meta = strip_meta(obj)
        if clean.get("_record_mode") == "enrich":
            patch, enrich_meta, err_msg = _validate_enrichment_entry(clean, meta, path.name, line_no)
            if err_msg:
                errors.append(err_msg)
                continue
            entries.append((patch, enrich_meta))
            continue

        try:
            validate_json_structure([clean])
        except ValueError as exc:
            errors.append(f"{path.name}:{line_no}: {exc}")
            continue

        drug_id = str(clean["drug_id"]).strip()
        if drug_id in seen_ids:
            errors.append(f"{path.name}:{line_no}: duplikasi drug_id internal '{drug_id}'")
            continue
        seen_ids.add(drug_id)

        ext = clean.get("external_links") or {}
        unii = str(ext.get("unii") or "").strip().upper()
        if unii:
            if not UNII_RE.match(unii):
                errors.append(f"{path.name}:{line_no}: format UNII tidak valid '{unii}' (harus 10 karakter alfanumerik)")
                continue
            if unii in seen_uniis:
                errors.append(f"{path.name}:{line_no}: duplikasi UNII internal '{unii}'")
                continue
            seen_uniis.add(unii)

        db_id = str(ext.get("drugbank_id") or "").strip()
        if db_id and not DRUGBANK_ID_RE.match(db_id):
            errors.append(f"{path.name}:{line_no}: format DrugBank ID tidak valid '{db_id}'")
            continue

        top_grp = str(meta.get("skos_top_group") or "").strip()
        if top_grp and top_grp not in SKOS_TOP_GROUPS:
            errors.append(
                f"{path.name}:{line_no}: _contribution_meta.skos_top_group tidak dikenal '{top_grp}'"
            )
            continue

        entries.append((clean, meta))

    return entries, errors


def list_contribution_files(contributions_dir: Path) -> list[Path]:
    if not contributions_dir.exists():
        return []
    return sorted(p for p in contributions_dir.glob("*.jsonl") if p.is_file())


def merge_all(
    contributions_dir: Path,
    drugs_json_path: Path,
    skos_meta_path: Path,
    validate_only: bool = False,
    dry_run: bool = False,
    extra_contributions_dirs: list[Path] | None = None,
) -> int:
    search_dirs: list[Path] = [contributions_dir]
    for extra_d in extra_contributions_dirs or []:
        if extra_d and extra_d.resolve() not in {p.resolve() for p in search_dirs}:
            search_dirs.append(extra_d)

    files: list[Path] = []
    seen_files: set[Path] = set()
    for d in search_dirs:
        for fp in list_contribution_files(d):
            rfp = fp.resolve()
            if rfp not in seen_files:
                seen_files.add(rfp)
                files.append(fp)

    if not files:
        print(f"OK: Belum ada file *.jsonl di {contributions_dir} (0 file kontribusi).")
        return 0

    all_errors: list[str] = []
    parsed_by_file: list[tuple[Path, list[tuple[dict[str, Any], dict[str, Any]]]]] = []
    total_records = 0

    for fp in files:
        entries, errs = load_contribution_file(fp)
        all_errors.extend(errs)
        parsed_by_file.append((fp, entries))
        total_records += len(entries)

    if all_errors:
        print(f"ERROR VALIDASI KONTRIBUSI ({len(all_errors)} masalah):", file=sys.stderr)
        for err in all_errors[:40]:
            print(f"  - {err}", file=sys.stderr)
        if len(all_errors) > 40:
            print(f"  ... dan {len(all_errors) - 40} error lainnya.", file=sys.stderr)
        return 1

    if validate_only:
        print(
            f"VALIDASI KONTRIBUSI SUKSES: {len(files)} file, {total_records} entri valid."
        )
        for fp, entries in parsed_by_file:
            print(f"  - {fp.name}: {len(entries)} entri valid")
        return 0

    if not drugs_json_path.exists():
        print(f"ERROR: Baseline drugs.json tidak ditemukan di {drugs_json_path}", file=sys.stderr)
        return 1

    baseline: list[dict[str, Any]] = json.loads(drugs_json_path.read_text(encoding="utf-8"))
    tier1: list[dict[str, Any]] = []
    tier2: list[dict[str, Any]] = []
    for d in baseline:
        if d.get("catalog_source", "IONI-ID") == "IONI-ID":
            d["catalog_source"] = "IONI-ID"
            tier1.append(d)
        else:
            tier2.append(d)

    seen_ids: set[str] = {str(d["drug_id"]).strip() for d in baseline}
    seen_uniis: set[str] = {
        str((d.get("external_links") or {}).get("unii") or "").strip().upper()
        for d in baseline
        if (d.get("external_links") or {}).get("unii") and len(d.get("active_ingredients") or []) <= 1
    }
    seen_names: set[str] = {str(d["generic_name"]).strip().lower() for d in baseline}
    seen_combo_sigs: set[tuple[str, ...]] = {
        tuple(sorted(str(i.get("name") or "").strip().lower() for i in (d.get("active_ingredients") or []) if i.get("name")))
        for d in baseline
        if len(d.get("active_ingredients") or []) > 1
    }

    skos_meta: dict[str, Any] = {"class_to_top": {}, "indication_synonyms": {}}
    if skos_meta_path.exists():
        try:
            loaded_meta = json.loads(skos_meta_path.read_text(encoding="utf-8"))
            if isinstance(loaded_meta, dict):
                skos_meta["class_to_top"] = dict(loaded_meta.get("class_to_top") or {})
                skos_meta["indication_synonyms"] = dict(loaded_meta.get("indication_synonyms") or {})
        except json.JSONDecodeError:
            pass

    added_total = 0
    enriched_total = 0
    skipped_dup_total = 0
    per_file_stats: list[tuple[str, int, int, int]] = []
    enrichment_queue: list[tuple[Path, dict[str, Any], dict[str, Any]]] = []

    for fp, entries in parsed_by_file:
        added_here = 0
        skipped_here = 0
        for clean, meta in entries:
            if meta.get("_record_mode") == "enrich":
                enrichment_queue.append((fp, clean, meta))
                continue

            ext = clean.get("external_links") or {}
            unii = str(ext.get("unii") or "").strip().upper()
            gname_key = str(clean["generic_name"]).strip().lower()
            ings = clean.get("active_ingredients") or []
            combo_sig = (
                tuple(sorted(str(i.get("name") or "").strip().lower() for i in ings if i.get("name")))
                if len(ings) > 1
                else ()
            )

            is_dup = (gname_key in seen_names) or (
                (bool(combo_sig) and combo_sig in seen_combo_sigs)
                if len(ings) > 1
                else (bool(unii) and unii in seen_uniis)
            )
            if is_dup:
                skipped_here += 1
                skipped_dup_total += 1
                continue

            drug_id = str(clean["drug_id"]).strip()
            if drug_id in seen_ids:
                suffix = unii[:4].lower() if unii else slugify(fp.stem)[:6]
                candidate_id = f"{drug_id}-{suffix}"
                counter = 2
                while candidate_id in seen_ids:
                    candidate_id = f"{drug_id}-{suffix}{counter}"
                    counter += 1
                clean["drug_id"] = candidate_id
                if isinstance(clean.get("dublin_core"), dict):
                    clean["dublin_core"]["dc_identifier"] = f"urn:medifinder:drug:{candidate_id}"
                drug_id = candidate_id

            if not clean.get("catalog_source"):
                clean["catalog_source"] = "FDA-SPL-ID"

            seen_ids.add(drug_id)
            if unii and len(ings) <= 1:
                seen_uniis.add(unii)
            if len(ings) > 1 and combo_sig:
                seen_combo_sigs.add(combo_sig)
            seen_names.add(gname_key)
            tier2.append(clean)
            added_here += 1
            added_total += 1

            # Kumpulkan metadata SKOS untuk sync_skos_schema.py
            tclass = str(clean.get("therapeutic_class") or "").strip()
            top_grp = str(meta.get("skos_top_group") or "").strip()
            if tclass and top_grp in SKOS_TOP_GROUPS:
                skos_meta["class_to_top"].setdefault(tclass, top_grp)
            for ind_k, syn_v in (meta.get("indication_synonyms") or {}).items():
                if not isinstance(syn_v, list):
                    continue
                cur = skos_meta["indication_synonyms"].setdefault(str(ind_k).strip(), [])
                for sv in syn_v:
                    sv_clean = str(sv).strip()
                    if sv_clean and sv_clean not in cur:
                        cur.append(sv_clean)

        per_file_stats.append((fp.name, added_here, 0, skipped_here))

    merged = tier1 + tier2

    # Pass 2: Terapkan patch enrichment relasi/efek samping/zat aktif ke obat yang ada
    if enrichment_queue:
        by_id: dict[str, dict[str, Any]] = {}
        by_unii: dict[str, list[dict[str, Any]]] = {}
        by_name: dict[str, dict[str, Any]] = {}
        for d in merged:
            by_id[str(d["drug_id"]).strip()] = d
            by_name[str(d["generic_name"]).strip().lower()] = d
            du = str((d.get("external_links") or {}).get("unii") or "").strip().upper()
            if du:
                by_unii.setdefault(du, []).append(d)

        enrich_counts_by_file: dict[str, int] = {}
        for fp, patch, meta in enrichment_queue:
            match = meta.get("_match") or {}
            mid = str(match.get("drug_id") or "").strip()
            munii = str(match.get("unii") or "").strip().upper()
            mname = str(match.get("generic_name") or "").strip().lower()
            target_drug = by_id.get(mid) if mid else None
            if target_drug is None and munii and munii in by_unii:
                target_drug = by_unii[munii][0]
            if target_drug is None and mname:
                target_drug = by_name.get(mname)
            if target_drug is not None and _apply_enrichment_patch(target_drug, patch):
                enriched_total += 1
                enrich_counts_by_file[fp.name] = enrich_counts_by_file.get(fp.name, 0) + 1

        per_file_stats = [
            (fname, add_c, enrich_counts_by_file.get(fname, enr_c), dup_c)
            for fname, add_c, enr_c, dup_c in per_file_stats
        ]

    validate_json_structure(merged)

    if not dry_run:
        drugs_json_path.parent.mkdir(parents=True, exist_ok=True)
        drugs_json_path.write_text(
            json.dumps(merged, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        skos_meta_path.parent.mkdir(parents=True, exist_ok=True)
        skos_meta_path.write_text(
            json.dumps(skos_meta, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    mode_label = "[DRY-RUN] " if dry_run else ""
    print(
        f"{mode_label}MERGE KONTRIBUSI SUKSES: {len(baseline)} -> {len(merged)} obat "
        f"(+{added_total} baru, +{enriched_total} diperkaya, {skipped_dup_total} duplikat UNII/nama dilewati)"
    )
    for fname, add_c, enr_c, dup_c in per_file_stats:
        print(f"  - {fname}: +{add_c} baru, +{enr_c} diperkaya, {dup_c} duplikat dilewati")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validasi & gabungkan kontribusi shard data/contributions/*.jsonl ke data/processed/drugs.json"
    )
    parser.add_argument(
        "--contributions-dir",
        type=Path,
        default=DEFAULT_CONTRIBUTIONS_DIR,
        help="Folder kontribusi shard JSONL (default: data/contributions)",
    )
    parser.add_argument(
        "--extra-contributions-dir",
        type=Path,
        action="append",
        default=[],
        help="Folder kontribusi tambahan (mis. runtime/contributions pada worker 24/7 VPS)",
    )
    parser.add_argument(
        "--drugs-json",
        type=Path,
        default=DEFAULT_DRUGS_JSON,
        help="Path baseline/output drugs.json (default: data/processed/drugs.json)",
    )
    parser.add_argument(
        "--skos-meta",
        type=Path,
        default=DEFAULT_SKOS_META_JSON,
        help="Path metadata SKOS (default: data/staging/localized_skos_metadata.json)",
    )
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="Hanya validasi seluruh file di data/contributions/*.jsonl tanpa mengubah drugs.json (untuk CI)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simulasi merge tanpa menulis ulang drugs.json",
    )
    args = parser.parse_args()
    extra_dirs = list(args.extra_contributions_dir or [])
    if (
        not args.validate_only
        and not extra_dirs
        and args.contributions_dir.resolve() == DEFAULT_CONTRIBUTIONS_DIR.resolve()
        and DEFAULT_RUNTIME_CONTRIBUTIONS_DIR.exists()
    ):
        extra_dirs.append(DEFAULT_RUNTIME_CONTRIBUTIONS_DIR)
    return merge_all(
        contributions_dir=args.contributions_dir,
        drugs_json_path=args.drugs_json,
        skos_meta_path=args.skos_meta,
        validate_only=args.validate_only,
        dry_run=args.dry_run,
        extra_contributions_dirs=extra_dirs,
    )


if __name__ == "__main__":
    raise SystemExit(main())
