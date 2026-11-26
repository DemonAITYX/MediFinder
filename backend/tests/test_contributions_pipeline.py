from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_SCRIPTS_DIR = ROOT_DIR / "data" / "scripts"
if str(DATA_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(DATA_SCRIPTS_DIR))

import ingest_fda_partition  # noqa: E402
import merge_contributions  # noqa: E402


def _make_sample_drug(drug_id: str, name: str, unii: str, with_meta: bool = True) -> dict:
    rec = {
        "drug_id": drug_id,
        "generic_name": name,
        "catalog_source": "FDA-SPL-ID",
        "brand_names": [f"{name} Generik"],
        "active_ingredients": [{"name": name, "strength": "10 mg"}],
        "therapeutic_class": "Penghambat Enzim Uji",
        "description": f"{name} adalah obat uji validasi pipeline kontribusi shard.",
        "mechanism_of_action_id": "Menghambat target reseptor sesuai monograf uji.",
        "indications": ["Hipertensi"],
        "dosage": {
            "adult": "10 mg sekali sehari per oral.",
            "pediatric": "Lihat monograf klinis / atas anjuran dokter.",
            "max_daily_dose": "40 mg per hari.",
            "administration_route": "Oral",
        },
        "side_effects": [{"effect": "Pusing ringan", "frequency": "Sering (1-10%)"}],
        "interactions": [
            {
                "interacting_drug_or_ingredient": "Lithium",
                "severity": "Sedang",
                "description": "Pantau kadar serum lithium selama penggunaan bersamaan.",
            }
        ],
        "food_interactions": ["Dapat diminum sebelum atau sesudah makan."],
        "dublin_core": {
            "dc_title": f"Monograf Obat {name}",
            "dc_source": "OpenFDA Drug Label (SPL)",
            "dc_publisher": "MediFinder Semantic Health Data",
            "dc_date": "2026-11-27",
            "dc_language": "id",
        },
        "external_links": {
            "unii": unii,
            "atc_code": "C09AA01",
            "drugbank_id": "DB00177",
        },
    }
    if with_meta:
        rec["_contribution_meta"] = {
            "contributor": "bayu",
            "source_partition": "drug-label-0001-of-0014.json.zip",
            "skos_top_group": "kelas_top_kardiovaskular",
            "indication_synonyms": {"Hipertensi": ["darah tinggi", "tekanan darah tinggi"]},
        }
    return rec


def test_merge_contributions_validates_deduplicates_and_merges_skos(tmp_path: Path) -> None:
    contrib_dir = tmp_path / "contributions"
    contrib_dir.mkdir()
    drugs_json = tmp_path / "drugs.json"
    skos_meta = tmp_path / "skos_meta.json"

    # Baseline 1 obat IONI-ID
    base_drug = _make_sample_drug("obat-base", "BaseDrug", "AAAAAAAAAA", with_meta=False)
    base_drug["catalog_source"] = "IONI-ID"
    drugs_json.write_text(json.dumps([base_drug], ensure_ascii=False), encoding="utf-8")

    # Shard 1: 1 obat baru + 1 duplikat UNII terhadap baseline
    shard1 = contrib_dir / "anggota1_part01.jsonl"
    d_new1 = _make_sample_drug("obat-baru-1", "ObatBaruSatu", "BBBBBBBBBB")
    d_dup_base = _make_sample_drug("obat-dup-base", "BaseDrugAlias", "AAAAAAAAAA")
    shard1.write_text(
        json.dumps(d_new1) + "\n" + json.dumps(d_dup_base) + "\n",
        encoding="utf-8",
    )

    # Shard 2: 1 obat baru dengan drug_id bentrok tapi UNII beda + 1 duplikat UNII dari shard 1
    shard2 = contrib_dir / "anggota2_part02.jsonl"
    d_collision = _make_sample_drug("obat-baru-1", "ObatBaruDua", "CCCCCCCCCC")
    d_dup_s1 = _make_sample_drug("obat-dup-s1", "ObatBaruSatuClone", "BBBBBBBBBB")
    shard2.write_text(
        json.dumps(d_collision) + "\n" + json.dumps(d_dup_s1) + "\n",
        encoding="utf-8",
    )

    # 1. Mode --validate-only harus lulus (exit 0)
    assert (
        merge_contributions.merge_all(
            contributions_dir=contrib_dir,
            drugs_json_path=drugs_json,
            skos_meta_path=skos_meta,
            validate_only=True,
        )
        == 0
    )

    # 2. Mode merge penuh: baseline 1 + 2 obat baru unik = 3 obat total
    assert (
        merge_contributions.merge_all(
            contributions_dir=contrib_dir,
            drugs_json_path=drugs_json,
            skos_meta_path=skos_meta,
            validate_only=False,
        )
        == 0
    )

    merged = json.loads(drugs_json.read_text(encoding="utf-8"))
    assert len(merged) == 3
    assert merged[0]["drug_id"] == "obat-base"
    assert merged[0]["catalog_source"] == "IONI-ID"

    # Pastikan _contribution_meta bersih & tabrakan drug_id diselesaikan dengan suffix UNII
    ids = [d["drug_id"] for d in merged]
    assert "obat-baru-1" in ids
    assert "obat-baru-1-cccc" in ids
    assert all("_contribution_meta" not in d for d in merged)

    # Pastikan metadata SKOS ikut tergabung
    meta_out = json.loads(skos_meta.read_text(encoding="utf-8"))
    assert meta_out["class_to_top"]["Penghambat Enzim Uji"] == "kelas_top_kardiovaskular"
    assert "darah tinggi" in meta_out["indication_synonyms"]["Hipertensi"]


def test_merge_contributions_rejects_invalid_schema(tmp_path: Path) -> None:
    contrib_dir = tmp_path / "contributions"
    contrib_dir.mkdir()
    bad_file = contrib_dir / "broken_part99.jsonl"
    bad_rec = _make_sample_drug("bad-1", "BadDrug", "INVALID_UNII")
    bad_file.write_text(json.dumps(bad_rec) + "\n", encoding="utf-8")

    rc = merge_contributions.merge_all(
        contributions_dir=contrib_dir,
        drugs_json_path=tmp_path / "drugs.json",
        skos_meta_path=tmp_path / "skos.json",
        validate_only=True,
    )
    assert rc == 1


def test_ingest_streams_openfda_json_zip(tmp_path: Path) -> None:
    zip_path = tmp_path / "drug-label-0001-of-0014.json.zip"
    payload = {
        "meta": {"results": {"total": 2}},
        "results": [
            {
                "set_id": "test-set-1",
                "indications_and_usage": ["Indicated for treatment of hypertension in adults."],
                "dosage_and_administration": ["Take 10 mg orally once daily."],
                "openfda": {
                    "unii": ["1234567890"],
                    "substance_name": ["TESTPRIL"],
                    "generic_name": ["TESTPRIL"],
                    "brand_name": ["TestprilBrand"],
                    "route": ["ORAL"],
                    "product_type": ["HUMAN PRESCRIPTION DRUG"],
                    "pharm_class_epc": ["Angiotensin Converting Enzyme Inhibitor [EPC]"],
                },
            },
            {
                "set_id": "test-set-2",
                "indications_and_usage": ["Already exists and should be skipped."],
                "dosage_and_administration": ["5 mg daily."],
                "openfda": {
                    "unii": ["EXISTING99"],
                    "substance_name": ["EXISTINGDRUG"],
                },
            },
        ],
    }
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("drug-label-0001-of-0014.json", json.dumps(payload))

    candidates, scanned = ingest_fda_partition.scan_partition_candidates(
        [zip_path],
        existing_uniis={"EXISTING99"},
        existing_names=set(),
    )
    assert scanned == 2
    assert len(candidates) == 1
    assert candidates[0]["unii"] == "1234567890"
    assert candidates[0]["substance_name"] == "Testpril"


def test_takeover_and_late_teammate_merge_cleanly(tmp_path: Path) -> None:
    """Jika satu partisi diambil alih (yopal_part04) lalu pemilik asli bangun & mengirim vshndrr_part04, merge tetap 0-konflik & bebas duplikat."""
    contrib_dir = tmp_path / "contributions"
    contrib_dir.mkdir()
    drugs_json = tmp_path / "drugs.json"
    skos_meta = tmp_path / "skos_meta.json"

    base_drug = _make_sample_drug("obat-base", "BaseDrug", "AAAAAAAAAA", with_meta=False)
    base_drug["catalog_source"] = "IONI-ID"
    drugs_json.write_text(json.dumps([base_drug], ensure_ascii=False), encoding="utf-8")

    # @yopalll ambil alih Part 04 (2 obat unik)
    yopal_p4 = contrib_dir / "yopal_part04.jsonl"
    yopal_p4.write_text(
        json.dumps(_make_sample_drug("takeover-1", "ObatTakeoverSatu", "DDDDDDDDDD"))
        + "\n"
        + json.dumps(_make_sample_drug("takeover-2", "ObatTakeoverDua", "EEEEEEEEEE"))
        + "\n",
        encoding="utf-8",
    )

    # @vshndrr bangun belakangan dan submit vshndrr_part04 dengan 1 overlap + 1 obat unik baru
    vasha_p4 = contrib_dir / "vshndrr_part04.jsonl"
    vasha_p4.write_text(
        json.dumps(_make_sample_drug("late-overlap", "ObatOverlap", "DDDDDDDDDD"))
        + "\n"
        + json.dumps(_make_sample_drug("late-unique", "ObatVashaBaru", "FFFFFFFFFF"))
        + "\n",
        encoding="utf-8",
    )

    assert merge_contributions.merge_all(contrib_dir, drugs_json, skos_meta, validate_only=True) == 0
    assert merge_contributions.merge_all(contrib_dir, drugs_json, skos_meta, validate_only=False) == 0

    merged = json.loads(drugs_json.read_text(encoding="utf-8"))
    uniis = [d["external_links"]["unii"] for d in merged]
    assert len(merged) == 4
    assert len(uniis) == len(set(uniis))
    assert set(uniis) == {"AAAAAAAAAA", "DDDDDDDDDD", "EEEEEEEEEE", "FFFFFFFFFF"}

