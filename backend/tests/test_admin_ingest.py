from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import app
from app.services import ingest_store

ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_SCRIPTS_DIR = ROOT_DIR / "data" / "scripts"
if str(DATA_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(DATA_SCRIPTS_DIR))

import merge_contributions  # noqa: E402
import source_adapters  # noqa: E402

client = TestClient(app)


def _setup_test_settings(tmp_path: Path, token: str = "secret-admin-token") -> Settings:
    return Settings(
        _env_file=None,
        admin_dashboard_token=token,
        runtime_dir=str(tmp_path / "runtime"),
    )


def test_admin_auth_rejects_missing_and_invalid_token(tmp_path: Path) -> None:
    s = _setup_test_settings(tmp_path, token="topsecret123")
    with patch("app.routers.admin_ingest.get_settings", return_value=s):
        resp_no_hdr = client.get("/api/admin/ingest/overview")
        assert resp_no_hdr.status_code == 401

        resp_wrong = client.post(
            "/api/admin/ingest/auth/verify",
            headers={"X-Admin-Token": "wrong"},
        )
        assert resp_wrong.status_code == 401

        resp_ok = client.post(
            "/api/admin/ingest/auth/verify",
            headers={"Authorization": "Bearer topsecret123"},
        )
        assert resp_ok.status_code == 200
        assert resp_ok.json()["authenticated"] is True


def test_admin_overview_reports_upload_preview_and_worker_controls(tmp_path: Path) -> None:
    s = _setup_test_settings(tmp_path, token="admin-ok")
    hdr = {"X-Admin-Token": "admin-ok"}

    sample_json = json.dumps(
        [
            {
                "drug_id": "test-cefixime-200",
                "generic_name": "Cefixime",
                "brand_names": ["Cefspan"],
                "active_ingredients": [{"name": "Cefixime", "strength": "200 mg"}],
                "therapeutic_class": "Antibiotik Sefalosporin",
                "description": "Sefalosporin generasi ketiga untuk infeksi bakteri.",
                "indications": ["Infeksi Saluran Kemih"],
                "dosage": {
                    "adult": "200-400 mg per hari",
                    "pediatric": "8 mg/kgBB/hari",
                    "max_daily_dose": "400 mg/hari",
                    "administration_route": "Oral",
                },
                "side_effects": [{"effect": "Diare ringan", "frequency": "Sering (1-10%)"}],
                "interactions": [],
                "dublin_core": {
                    "dc_title": "Cefixime 200 mg",
                    "dc_source": "Uji Upload",
                    "dc_publisher": "MediFinder",
                    "dc_date": "2026-11-29",
                    "dc_language": "id",
                },
            }
        ]
    )

    with (
        patch("app.routers.admin_ingest.get_settings", return_value=s),
        patch("app.routers.admin_ingest.sparql_client.check_health", new=AsyncMock(return_value=(True, "connected"))),
    ):
        # 1. Preview upload tanpa langsung antrekan
        prev_resp = client.post(
            "/api/admin/ingest/jobs/upload",
            headers=hdr,
            data={"raw_json": sample_json, "mode": "auto", "preview_only": "true"},
        )
        assert prev_resp.status_code == 200
        assert prev_resp.json()["preview"]["detected_format"] == "medifinder_schema"
        assert prev_resp.json()["preview"]["estimated_count"] == 1
        assert prev_resp.json()["preview"]["requires_llm"] is False

        # 2. Enqueue upload
        enq_resp = client.post(
            "/api/admin/ingest/jobs/upload",
            headers=hdr,
            data={"raw_json": sample_json, "mode": "auto", "preview_only": "false", "limit": "50"},
        )
        assert enq_resp.status_code == 200
        job_id = enq_resp.json()["data"]["id"]

        # 3. Pause / Resume / Config / Publish Now
        assert client.post("/api/admin/ingest/worker/pause", headers=hdr).json()["data"]["paused"] == "true"
        assert client.post("/api/admin/ingest/worker/resume", headers=hdr).json()["data"]["paused"] == "false"
        cfg_resp = client.patch(
            "/api/admin/ingest/worker/config",
            headers=hdr,
            json={"concurrency": 3, "batch_size": 4, "auto_publish_threshold": 75},
        )
        assert cfg_resp.status_code == 200
        assert cfg_resp.json()["data"]["concurrency"] == "3"
        assert cfg_resp.json()["data"]["auto_publish_threshold"] == "75"
        assert client.post("/api/admin/ingest/worker/publish-now", headers=hdr).status_code == 200

        # 4. Overview & Reports & CSV Export
        ov = client.get("/api/admin/ingest/overview", headers=hdr)
        assert ov.status_code == 200
        assert ov.json()["data"]["catalog"]["total_drugs"] > 0

        rep = client.get("/api/admin/ingest/reports", headers=hdr)
        assert rep.status_code == 200
        assert len(rep.json()["data"]["hourly"]) == 24

        csv_resp = client.get("/api/admin/ingest/reports/export?format=csv", headers=hdr)
        assert csv_resp.status_code == 200
        assert "drug_id" in csv_resp.text

        # 5. Cancel & Retry job
        assert client.post(f"/api/admin/ingest/jobs/{job_id}/cancel", headers=hdr).json()["data"]["status"] == "cancelled"
        assert client.post(f"/api/admin/ingest/jobs/{job_id}/retry", headers=hdr).json()["data"]["status"] == "queued"

        # 6. Sources catalog
        src_resp = client.get("/api/admin/ingest/sources", headers=hdr)
        assert src_resp.status_code == 200
        assert len(src_resp.json()["data"]) >= 15


def test_merge_contributions_supports_extra_runtime_enrichment_patches(tmp_path: Path) -> None:
    contrib_git = tmp_path / "git_contrib"
    contrib_runtime = tmp_path / "runtime_contrib"
    contrib_git.mkdir()
    contrib_runtime.mkdir()
    drugs_json = tmp_path / "drugs.json"
    skos_meta = tmp_path / "skos_meta.json"

    base_drug = {
        "drug_id": "test-drug-x",
        "generic_name": "DrugX",
        "catalog_source": "FDA-SPL-ID",
        "brand_names": ["BrandX"],
        "active_ingredients": [{"name": "DrugX", "strength": "Sesuai kekuatan sediaan pada label resmi"}],
        "therapeutic_class": "Analgesik",
        "description": "Obat uji enrichment.",
        "indications": ["Nyeri"],
        "dosage": {
            "adult": "500 mg",
            "pediatric": "Lihat monograf klinis",
            "max_daily_dose": "2000 mg",
            "administration_route": "Oral",
        },
        "side_effects": [{"effect": "Mual", "frequency": "Frekuensi tidak diketahui"}],
        "interactions": [],
        "dublin_core": {
            "dc_title": "DrugX",
            "dc_source": "OpenFDA",
            "dc_publisher": "MediFinder",
            "dc_date": "2026-11-29",
            "dc_language": "id",
        },
        "external_links": {"unii": "AAAAAAAAAA"},
    }
    drugs_json.write_text(json.dumps([base_drug], ensure_ascii=False), encoding="utf-8")

    # Runtime shard berisi enrichment patch (interaksi baru + efek samping + strength konkret + ATC/DrugBank)
    enrich_line = {
        "_record_mode": "enrich",
        "match": {"drug_id": "test-drug-x", "unii": "AAAAAAAAAA", "generic_name": "DrugX"},
        "patch": {
            "interactions": [
                {
                    "interacting_drug_or_ingredient": "Warfarin",
                    "severity": "Berat",
                    "description": "Meningkatkan risiko perdarahan.",
                }
            ],
            "side_effects": [
                {"effect": "Mual", "frequency": "Sering (5%)"},
                {"effect": "Pusing", "frequency": "Jarang (<1%)"},
            ],
            "active_ingredients": [{"name": "DrugX", "strength": "500 mg/1"}],
            "external_links": {"atc_code": "N02BE01", "drugbank_id": "DB00316"},
        },
    }
    (contrib_runtime / "vps_enrich_1.jsonl").write_text(json.dumps(enrich_line) + "\n", encoding="utf-8")

    rc = merge_contributions.merge_all(
        contributions_dir=contrib_git,
        drugs_json_path=drugs_json,
        skos_meta_path=skos_meta,
        extra_contributions_dirs=[contrib_runtime],
    )
    assert rc == 0

    merged = json.loads(drugs_json.read_text(encoding="utf-8"))
    assert len(merged) == 1
    d = merged[0]
    assert d["interactions"][0]["interacting_drug_or_ingredient"] == "Warfarin"
    assert d["active_ingredients"][0]["strength"] == "500 mg/1"
    assert d["external_links"]["atc_code"] == "N02BE01"
    assert d["external_links"]["drugbank_id"] == "DB00316"
    se_map = {s["effect"]: s["frequency"] for s in d["side_effects"]}
    assert se_map["Mual"] == "Sering (5%)"
    assert se_map["Pusing"] == "Jarang (<1%)"


def test_ingest_store_claim_and_hourly_report(tmp_path: Path) -> None:
    db_path = ingest_store.get_db_path(tmp_path)
    ingest_store.init_db(db_path)
    j1 = ingest_store.create_job(db_path, source_type="rxnav_atc_enrich", mode="enrich", priority=3)
    j2 = ingest_store.create_job(db_path, source_type="generic_json_upload", mode="new_drugs", priority=9)

    claimed = ingest_store.claim_next_job(db_path)
    assert claimed is not None
    assert claimed["id"] == j2["id"]  # priority 9 menang atas priority 3
    assert claimed["status"] == "running"

    ingest_store.record_drug_event(
        db_path=db_path,
        job_id=j2["id"],
        drug_id="paracetamol-500mg",
        generic_name="Paracetamol",
        source_type="generic_json_upload",
        action="added",
        new_interactions=2,
        new_side_effects=3,
        new_ingredients=1,
    )
    s24 = ingest_store.get_24h_summary(db_path)
    assert s24["added_24h"] == 1
    assert s24["interactions_24h"] == 2
    assert j1["id"] != j2["id"]


def test_source_adapters_detect_ddinter_csv_and_generic_json() -> None:
    ddinter_csv = b"DDInterID_A,Drug_A,DDInterID_B,Drug_B,Level\nDD01,Ibuprofen,DD02,Captopril,Moderate\n"
    info_csv = source_adapters.inspect_uploaded_payload(raw_bytes=ddinter_csv, filename="ddinter.csv")
    assert info_csv["detected_format"] == "ddinter_csv"
    assert info_csv["recommended_mode"] == "enrich"
    assert info_csv["estimated_count"] == 1

    generic_json = b'[{"name": "Cefadroxil", "indication": "Infeksi tenggorokan"}]'
    info_gen = source_adapters.inspect_uploaded_payload(raw_bytes=generic_json, filename="custom.json")
    assert info_gen["detected_format"] == "generic_json_list"
    assert info_gen["requires_llm"] is True
