from __future__ import annotations

import hmac
import json
import shutil
import sys
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.services import ingest_store
from app.services.sparql_client import sparql_client

router = APIRouter(prefix="/api/admin/ingest", tags=["admin-ingest"])

MAX_UPLOAD_BYTES = 100 * 1024 * 1024  # 100 MB


def _get_base_dir() -> Path:
    here = Path(__file__).resolve()
    for cand in (here.parents[3], here.parents[2], Path("/app"), Path.cwd()):
        if (cand / "data").exists():
            return cand
    return here.parents[2]


def _get_runtime_dir() -> Path:
    settings = get_settings()
    base = _get_base_dir()
    p = Path(settings.runtime_dir)
    if not p.is_absolute():
        p = base / p
    for sub in ("contributions", "uploads", "cache", "logs"):
        (p / sub).mkdir(parents=True, exist_ok=True)
    return p


def _get_db_path() -> Path:
    db_path = ingest_store.get_db_path(_get_runtime_dir())
    ingest_store.init_db(db_path)
    return db_path


def _ensure_data_scripts_path() -> None:
    scripts_dir = str(_get_base_dir() / "data" / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)


def require_admin_auth(
    authorization: str | None = Header(default=None),
    x_admin_token: str | None = Header(default=None),
) -> str:
    expected = (get_settings().admin_dashboard_token or "").strip()
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="ADMIN_DASHBOARD_TOKEN belum dikonfigurasi pada server (.env).",
        )
    token = (x_admin_token or "").strip()
    if not token and authorization:
        parts = authorization.strip().split(" ", 1)
        if len(parts) == 2 and parts[0].lower() == "bearer":
            token = parts[1].strip()
    if not token or not hmac.compare_digest(token, expected):
        raise HTTPException(status_code=401, detail="Token admin tidak valid atau belum diisi.")
    return token


def _read_system_metrics(runtime_dir: Path) -> dict[str, Any]:
    disk = shutil.disk_usage(runtime_dir)
    mem_total_mb = 0
    mem_avail_mb = 0
    meminfo = Path("/proc/meminfo")
    if meminfo.exists():
        vals: dict[str, int] = {}
        for ln in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if ":" not in ln:
                continue
            k, v = ln.split(":", 1)
            nums = [tok for tok in v.strip().split() if tok.isdigit()]
            if nums:
                vals[k.strip()] = int(nums[0])
        mem_total_mb = round(vals.get("MemTotal", 0) / 1024)
        mem_avail_mb = round(vals.get("MemAvailable", vals.get("MemFree", 0)) / 1024)

    return {
        "disk_total_gb": round(disk.total / (1024 ** 3), 2),
        "disk_used_gb": round(disk.used / (1024 ** 3), 2),
        "disk_free_gb": round(disk.free / (1024 ** 3), 2),
        "mem_total_mb": mem_total_mb,
        "mem_used_mb": max(0, mem_total_mb - mem_avail_mb) if mem_total_mb else 0,
        "mem_available_mb": mem_avail_mb,
    }


class SourceJobRequest(BaseModel):
    source_type: str = Field(..., min_length=2, max_length=80)
    source_ref: str = Field(default="", max_length=1000)
    mode: str = Field(default="new_drugs", pattern="^(new_drugs|enrich)$")
    priority: int = Field(default=5, ge=1, le=10)
    params: dict[str, Any] = Field(default_factory=dict)


class WorkerConfigPatch(BaseModel):
    paused: bool | None = None
    auto_refill_24x7: bool | None = None
    auto_publish_threshold: int | None = Field(default=None, ge=1, le=2000)
    auto_publish_interval_minutes: int | None = Field(default=None, ge=10, le=10080)
    batch_size: int | None = Field(default=None, ge=1, le=10)
    concurrency: int | None = Field(default=None, ge=1, le=8)
    delay_sec: float | None = Field(default=None, ge=0.0, le=30.0)


@router.post("/auth/verify")
async def verify_admin_token(_: str = Depends(require_admin_auth)) -> dict[str, Any]:
    return {"status": "success", "authenticated": True}


@router.get("/overview")
async def get_overview(_: str = Depends(require_admin_auth)) -> dict[str, Any]:
    runtime_dir = _get_runtime_dir()
    db_path = _get_db_path()
    drugs_json = _get_base_dir() / "data" / "processed" / "drugs.json"

    catalog = ingest_store.get_catalog_stats(drugs_json)
    summary_24h = ingest_store.get_24h_summary(db_path)
    cfg = ingest_store.get_config(db_path)
    fuseki_ok, fuseki_detail = await sparql_client.check_health()

    settings = get_settings()
    active_model = (
        settings.llm_model
        or ("gemini-2.5-flash" if settings.gemini_api_key else (settings.ollama_model if settings.ollama_base_url else "tidak terkonfigurasi"))
    )

    jobs_all = ingest_store.list_jobs(db_path, limit=100)
    queue_counts = {
        "queued": sum(1 for j in jobs_all if j["status"] == "queued"),
        "running": sum(1 for j in jobs_all if j["status"] == "running"),
        "completed": sum(1 for j in jobs_all if j["status"] == "completed"),
        "failed": sum(1 for j in jobs_all if j["status"] == "failed"),
        "paused": sum(1 for j in jobs_all if j["status"] == "paused"),
    }

    return {
        "status": "success",
        "data": {
            "catalog": catalog,
            "summary_24h": summary_24h,
            "worker": cfg,
            "queue_counts": queue_counts,
            "fuseki": {"connected": fuseki_ok, "detail": fuseki_detail},
            "llm": {
                "model": active_model,
                "base_url": settings.llm_base_url or ("Google AI Studio" if settings.gemini_api_key else "-"),
            },
            "system": _read_system_metrics(runtime_dir),
        },
    }


@router.get("/reports")
async def get_reports(
    hours: int = Query(default=24, ge=6, le=168),
    _: str = Depends(require_admin_auth),
) -> dict[str, Any]:
    db_path = _get_db_path()
    return {
        "status": "success",
        "data": {
            "hourly": ingest_store.get_hourly_report(db_path, hours=hours),
            "by_source": ingest_store.get_source_breakdown(db_path),
            "recent_events": ingest_store.get_recent_events(db_path, limit=50),
            "publish_runs": ingest_store.get_publish_runs(db_path, limit=20),
        },
    }


@router.get("/reports/export")
async def export_reports(
    format: str = Query(default="csv", pattern="^(csv|json)$"),
    _: str = Depends(require_admin_auth),
) -> Response:
    db_path = _get_db_path()
    if format == "json":
        payload = {
            "hourly": ingest_store.get_hourly_report(db_path, hours=24),
            "by_source": ingest_store.get_source_breakdown(db_path),
            "recent_events": ingest_store.get_recent_events(db_path, limit=500),
            "publish_runs": ingest_store.get_publish_runs(db_path, limit=50),
        }
        return Response(
            content=json.dumps(payload, ensure_ascii=False, indent=2),
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="medifinder_ingest_report.json"'},
        )
    csv_body = ingest_store.export_report_csv(db_path, limit=2000)
    return Response(
        content=csv_body,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="medifinder_ingest_report.csv"'},
    )


@router.get("/sources")
async def get_sources_catalog(_: str = Depends(require_admin_auth)) -> dict[str, Any]:
    catalog_path = _get_base_dir() / "data" / "sources_catalog.json"
    db_path = _get_db_path()
    sources: list[dict[str, Any]] = []
    if catalog_path.exists():
        sources = json.loads(catalog_path.read_text(encoding="utf-8"))
    breakdown = {row["source_type"]: row for row in ingest_store.get_source_breakdown(db_path)}
    for src in sources:
        st = breakdown.get(src["adapter_type"]) or breakdown.get(src["id"]) or {}
        src["stats"] = {
            "added": int(st.get("added") or 0),
            "enriched": int(st.get("enriched") or 0),
            "errors": int(st.get("errors") or 0),
            "last_event_at": st.get("last_event_at") or "",
        }
    return {"status": "success", "data": sources}


@router.get("/jobs")
async def list_ingest_jobs(
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    _: str = Depends(require_admin_auth),
) -> dict[str, Any]:
    db_path = _get_db_path()
    return {"status": "success", "data": ingest_store.list_jobs(db_path, status=status, limit=limit)}


@router.get("/jobs/{job_id}/logs")
async def get_job_logs(
    job_id: int,
    tail: int = Query(default=150, ge=10, le=500),
    _: str = Depends(require_admin_auth),
) -> dict[str, Any]:
    db_path = _get_db_path()
    job = ingest_store.get_job(db_path, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job tidak ditemukan.")
    log_file = Path(job["log_file"]) if job.get("log_file") else (_get_runtime_dir() / "logs" / f"job_{job_id}.log")
    lines: list[str] = []
    if log_file.exists():
        all_lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
        lines = all_lines[-tail:]
    return {"status": "success", "data": {"job_id": job_id, "lines": lines}}


@router.post("/jobs/source")
async def create_source_job(
    payload: SourceJobRequest,
    _: str = Depends(require_admin_auth),
) -> dict[str, Any]:
    db_path = _get_db_path()
    job = ingest_store.create_job(
        db_path=db_path,
        source_type=payload.source_type,
        source_ref=payload.source_ref,
        mode=payload.mode,
        priority=payload.priority,
        params=payload.params,
    )
    return {"status": "success", "data": job}


@router.post("/jobs/upload")
async def upload_json_or_source_job(
    file: UploadFile | None = File(default=None),
    raw_json: str = Form(default=""),
    mode: str = Form(default="auto"),
    preview_only: bool = Form(default=False),
    limit: int = Form(default=200),
    priority: int = Form(default=8),
    _: str = Depends(require_admin_auth),
) -> dict[str, Any]:
    runtime_dir = _get_runtime_dir()
    uploads_dir = runtime_dir / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)

    _ensure_data_scripts_path()
    from source_adapters import inspect_uploaded_payload  # noqa: E402

    ts = int(time.time() * 1000)
    saved_path: Path | None = None

    if file is not None and file.filename:
        safe_name = Path(file.filename).name.replace(" ", "_")
        saved_path = uploads_dir / f"{ts}_{safe_name}"
        total_written = 0
        try:
            with saved_path.open("wb") as out_f:
                while True:
                    chunk = await file.read(1024 * 1024)
                    if not chunk:
                        break
                    total_written += len(chunk)
                    if total_written > MAX_UPLOAD_BYTES:
                        raise HTTPException(status_code=413, detail="Ukuran file melebihi batas 100 MB.")
                    out_f.write(chunk)
        except Exception:
            saved_path.unlink(missing_ok=True)
            raise
    elif raw_json.strip():
        saved_path = uploads_dir / f"{ts}_pasted.json"
        raw_bytes = raw_json.encode("utf-8")
        if len(raw_bytes) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Ukuran teks JSON melebihi batas.")
        saved_path.write_bytes(raw_bytes)
    else:
        raise HTTPException(status_code=400, detail="Unggah file (.json/.jsonl/.zip/.csv) atau isi teks raw_json.")

    try:
        inspection = inspect_uploaded_payload(file_path=saved_path)
    except Exception as exc:
        saved_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Gagal membaca format file/JSON: {exc}") from exc

    if preview_only:
        saved_path.unlink(missing_ok=True)
        return {"status": "success", "preview": inspection}

    resolved_mode = inspection["recommended_mode"] if mode == "auto" else mode
    if resolved_mode not in ("new_drugs", "enrich"):
        resolved_mode = "new_drugs"

    src_type = "generic_json_upload"
    if inspection["detected_format"] == "ddinter_csv":
        src_type = "ddinter_interactions"
    elif inspection["detected_format"] == "onsides_csv":
        src_type = "onsides_ade"

    db_path = _get_db_path()
    job = ingest_store.create_job(
        db_path=db_path,
        source_type=src_type,
        source_ref=str(saved_path),
        mode=resolved_mode,
        priority=max(1, min(10, int(priority))),
        params={"limit": max(0, int(limit)), "detected_format": inspection["detected_format"]},
    )
    return {"status": "success", "preview": inspection, "data": job}


@router.post("/jobs/{job_id}/cancel")
async def cancel_ingest_job(job_id: int, _: str = Depends(require_admin_auth)) -> dict[str, Any]:
    job = ingest_store.cancel_job(_get_db_path(), job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job tidak ditemukan.")
    return {"status": "success", "data": job}


@router.post("/jobs/{job_id}/retry")
async def retry_ingest_job(job_id: int, _: str = Depends(require_admin_auth)) -> dict[str, Any]:
    job = ingest_store.retry_job(_get_db_path(), job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job tidak ditemukan.")
    return {"status": "success", "data": job}


@router.post("/worker/pause")
async def pause_worker(_: str = Depends(require_admin_auth)) -> dict[str, Any]:
    cfg = ingest_store.set_config_values(_get_db_path(), {"paused": "true"})
    return {"status": "success", "data": cfg}


@router.post("/worker/resume")
async def resume_worker(_: str = Depends(require_admin_auth)) -> dict[str, Any]:
    cfg = ingest_store.set_config_values(_get_db_path(), {"paused": "false"})
    return {"status": "success", "data": cfg}


@router.post("/worker/publish-now")
async def request_publish_now(_: str = Depends(require_admin_auth)) -> dict[str, Any]:
    cfg = ingest_store.set_config_values(_get_db_path(), {"publish_requested": "true"})
    return {
        "status": "success",
        "message": "Permintaan publish ke Fuseki telah dijadwalkan untuk dieksekusi worker.",
        "data": cfg,
    }


@router.patch("/worker/config")
async def patch_worker_config(
    payload: WorkerConfigPatch,
    _: str = Depends(require_admin_auth),
) -> dict[str, Any]:
    updates: dict[str, Any] = {}
    if payload.paused is not None:
        updates["paused"] = "true" if payload.paused else "false"
    if payload.auto_refill_24x7 is not None:
        updates["auto_refill_24x7"] = "true" if payload.auto_refill_24x7 else "false"
    if payload.auto_publish_threshold is not None:
        updates["auto_publish_threshold"] = str(payload.auto_publish_threshold)
    if payload.auto_publish_interval_minutes is not None:
        updates["auto_publish_interval_minutes"] = str(payload.auto_publish_interval_minutes)
    if payload.batch_size is not None:
        updates["batch_size"] = str(payload.batch_size)
    if payload.concurrency is not None:
        updates["concurrency"] = str(payload.concurrency)
    if payload.delay_sec is not None:
        updates["delay_sec"] = str(payload.delay_sec)

    cfg = ingest_store.set_config_values(_get_db_path(), updates) if updates else ingest_store.get_config(_get_db_path())
    return {"status": "success", "data": cfg}
