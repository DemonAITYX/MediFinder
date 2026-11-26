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

from validate_and_convert import DRUGBANK_ID_RE, validate_json_structure

BASE_DIR = Path(__file__).resolve().parents[2]
DEFAULT_CONTRIBUTIONS_DIR = BASE_DIR / "data" / "contributions"
DEFAULT_DRUGS_JSON = BASE_DIR / "data" / "processed" / "drugs.json"
DEFAULT_SKOS_META_JSON = BASE_DIR / "data" / "staging" / "localized_skos_metadata.json"

UNII_RE = re.compile(r"^[A-Z0-9]{10}$")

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


def load_contribution_file(path: Path) -> tuple[list[tuple[dict[str, Any], dict[str, Any]]], list[str]]:
    """Membaca & memvalidasi satu file .jsonl kontribusi obat secara ketat."""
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
) -> int:
    files = list_contribution_files(contributions_dir)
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
            f"VALIDASI KONTRIBUSI SUKSES: {len(files)} file, {total_records} entri obat valid."
        )
        for fp, entries in parsed_by_file:
            print(f"  - {fp.name}: {len(entries)} obat valid")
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
    skipped_dup_total = 0
    per_file_stats: list[tuple[str, int, int]] = []

    for fp, entries in parsed_by_file:
        added_here = 0
        skipped_here = 0
        for clean, meta in entries:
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

        per_file_stats.append((fp.name, added_here, skipped_here))

    merged = tier1 + tier2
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
        f"(+{added_total} baru, {skipped_dup_total} duplikat UNII/nama dilewati)"
    )
    for fname, add_c, dup_c in per_file_stats:
        print(f"  - {fname}: +{add_c} baru, {dup_c} duplikat dilewati")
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
    return merge_all(
        contributions_dir=args.contributions_dir,
        drugs_json_path=args.drugs_json,
        skos_meta_path=args.skos_meta,
        validate_only=args.validate_only,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    raise SystemExit(main())
