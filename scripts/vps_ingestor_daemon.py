from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openai import AsyncOpenAI

BASE_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = BASE_DIR / "backend"
DATA_SCRIPTS_DIR = BASE_DIR / "data" / "scripts"
for p in (str(BASE_DIR), str(BACKEND_DIR), str(DATA_SCRIPTS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.services import ingest_store  # noqa: E402
from localize_1000_drugs import load_env_file  # noqa: E402
from source_adapters import run_adapter_job  # noqa: E402

GOOGLE_AI_STUDIO_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"

AUTO_REFILL_WAVES: list[tuple[str, str, str, dict[str, Any]]] = [
    ("rxnav_atc_enrich", "rxnav_auto", "enrich", {"limit": 120}),
    ("wikidata_biomed", "wikidata_auto", "enrich", {"limit": 120}),
    ("openfda_ndc_enrich", "ndc_auto", "enrich", {"limit": 80}),
    ("openfda_partition", "part-1", "new_drugs", {"part": 1, "limit": 80, "cleanup_zip": True}),
    ("chembl_mechanisms", "chembl_auto", "enrich", {"limit": 60}),
    ("pubchem_faers_enrich", "faers_auto", "enrich", {"limit": 60}),
    ("openfda_partition", "part-2", "new_drugs", {"part": 2, "limit": 80, "cleanup_zip": True}),
    ("ema_medicines", "ema_auto", "new_drugs", {"limit": 40}),
    ("openfda_partition", "part-3", "new_drugs", {"part": 3, "limit": 80, "cleanup_zip": True}),
    ("dailymed_spl", "dailymed_auto", "new_drugs", {"limit": 30, "pagesize": 40}),
    ("openfda_partition", "part-4", "new_drugs", {"part": 4, "limit": 80, "cleanup_zip": True}),
    ("openfda_partition", "part-5", "new_drugs", {"part": 5, "limit": 80, "cleanup_zip": True}),
    ("openfda_partition", "part-6", "new_drugs", {"part": 6, "limit": 80, "cleanup_zip": True}),
    ("openfda_partition", "part-7", "new_drugs", {"part": 7, "limit": 80, "cleanup_zip": True}),
    ("openfda_partition", "part-8", "new_drugs", {"part": 8, "limit": 80, "cleanup_zip": True}),
    ("openfda_partition", "part-9", "new_drugs", {"part": 9, "limit": 80, "cleanup_zip": True}),
    ("openfda_partition", "part-10", "new_drugs", {"part": 10, "limit": 80, "cleanup_zip": True}),
    ("openfda_partition", "part-11", "new_drugs", {"part": 11, "limit": 80, "cleanup_zip": True}),
    ("openfda_partition", "part-12", "new_drugs", {"part": 12, "limit": 80, "cleanup_zip": True}),
    ("openfda_partition", "part-13", "new_drugs", {"part": 13, "limit": 80, "cleanup_zip": True}),
    ("openfda_partition", "part-14", "new_drugs", {"part": 14, "limit": 80, "cleanup_zip": True}),
]


def _resolve_runtime_dir() -> Path:
    raw = os.environ.get("RUNTIME_DIR") or "runtime"
    p = Path(raw)
    if not p.is_absolute():
        p = BASE_DIR / p
    for sub in ("contributions", "uploads", "cache", "logs"):
        (p / sub).mkdir(parents=True, exist_ok=True)
    return p


def _build_llm_client() -> tuple[AsyncOpenAI | None, str]:
    env_vals = load_env_file(BASE_DIR / ".env")
    base_url = (os.environ.get("LLM_BASE_URL") or env_vals.get("LLM_BASE_URL") or "").strip()
    api_key = (os.environ.get("LLM_API_KEY") or env_vals.get("LLM_API_KEY") or "").strip()
    model_name = (os.environ.get("LLM_MODEL") or env_vals.get("LLM_MODEL") or "deepseek-chat").strip()
    gemini_key = (os.environ.get("GEMINI_API_KEY") or env_vals.get("GEMINI_API_KEY") or "").strip()

    if base_url:
        if "host.docker.internal" in base_url and not Path("/.dockerenv").exists():
            base_url = base_url.replace("host.docker.internal", "127.0.0.1")
        return AsyncOpenAI(api_key=api_key or "local-router", base_url=base_url, timeout=90.0), model_name

    if gemini_key:
        return (
            AsyncOpenAI(api_key=gemini_key, base_url=GOOGLE_AI_STUDIO_BASE_URL, timeout=60.0),
            "gemini-2.5-flash",
        )

    return None, "deterministic-template"


def _cleanup_disk_if_low(cache_dir: Path, min_free_gb: float = 10.0) -> None:
    try:
        usage = shutil.disk_usage(cache_dir)
        free_gb = usage.free / (1024 ** 3)
        if free_gb < min_free_gb:
            for zp in sorted(cache_dir.glob("*.zip"), key=lambda x: x.stat().st_mtime):
                zp.unlink(missing_ok=True)
    except OSError:
        pass


def _parse_iso(ts: str) -> float:
    if not ts:
        return 0.0
    try:
        return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return 0.0


def _maybe_publish_to_fuseki(db_path: Path, runtime_dir: Path, force: bool = False) -> None:
    cfg = ingest_store.get_config(db_path)
    pending = int(cfg.get("pending_publish_changes") or 0)
    threshold = max(1, int(cfg.get("auto_publish_threshold") or 50))
    interval_min = max(10, int(cfg.get("auto_publish_interval_minutes") or 360))
    last_pub = _parse_iso(cfg.get("last_publish_at") or "")
    requested = cfg.get("publish_requested") == "true"

    due_by_count = pending >= threshold
    due_by_time = pending > 0 and (time.time() - last_pub) >= (interval_min * 60)

    if not (force or requested or due_by_count or due_by_time):
        return

    trigger = "manual" if (force or requested) else "auto"
    drugs_json = BASE_DIR / "data" / "processed" / "drugs.json"
    before_stats = ingest_store.get_catalog_stats(drugs_json)
    ingest_store.touch_heartbeat(db_path, worker_status="publishing", active_job_id="")

    cmd = [
        sys.executable,
        str(BASE_DIR / "scripts" / "publish_to_web.py"),
        "--reasoning",
        "fast",
        "--skip-named-graphs",
        "--json-summary",
        "--extra-contributions-dir",
        str(runtime_dir / "contributions"),
    ]
    env = dict(os.environ)
    t0 = time.time()
    proc = subprocess.run(cmd, cwd=str(BASE_DIR), env=env, capture_output=True, text=True)
    duration = round(time.time() - t0, 2)

    if proc.returncode != 0:
        err_msg = (proc.stderr or proc.stdout or f"exit {proc.returncode}")[-500:]
        ingest_store.record_publish_run(
            db_path=db_path,
            triggered_by=trigger,
            drugs_before=before_stats["total_drugs"],
            drugs_after=before_stats["total_drugs"],
            interactions_after=before_stats["total_interactions"],
            side_effects_after=before_stats["total_side_effects"],
            duration_sec=duration,
            status="failed",
            error=err_msg,
        )
        ingest_store.set_config_values(db_path, {"publish_requested": "false"})
        return

    summary = {}
    for line in proc.stdout.splitlines():
        if line.startswith("PUBLISH_SUMMARY_JSON:"):
            try:
                summary = json.loads(line.split(":", 1)[1])
            except json.JSONDecodeError:
                pass
    after_stats = ingest_store.get_catalog_stats(drugs_json)
    ingest_store.record_publish_run(
        db_path=db_path,
        triggered_by=trigger,
        drugs_before=before_stats["total_drugs"],
        drugs_after=int(summary.get("drugs_count") or after_stats["total_drugs"]),
        interactions_after=int(summary.get("interactions_count") or after_stats["total_interactions"]),
        side_effects_after=int(summary.get("side_effects_count") or after_stats["total_side_effects"]),
        duration_sec=duration,
        status="success",
    )
    ingest_store.set_config_values(
        db_path,
        {
            "pending_publish_changes": "0",
            "publish_requested": "false",
            "last_publish_at": ingest_store.utc_now_iso(),
        },
    )


async def _execute_job(db_path: Path, runtime_dir: Path, job: dict[str, Any]) -> str:
    job_id = int(job["id"])
    source_type = str(job["source_type"])
    source_ref = str(job.get("source_ref") or "")
    mode = str(job.get("mode") or "new_drugs")
    params = dict(job.get("params") or {})

    out_path = Path(job["output_file"]) if job.get("output_file") else (runtime_dir / "contributions" / f"vps_{source_type}_{job_id}.jsonl")
    log_path = Path(job["log_file"]) if job.get("log_file") else (runtime_dir / "logs" / f"job_{job_id}.log")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    ingest_store.update_job(db_path, job_id, output_file=str(out_path), log_file=str(log_path))
    ingest_store.touch_heartbeat(db_path, worker_status="running", active_job_id=job_id)

    def _log(msg: str) -> None:
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{ts}] {msg}"
        print(line, flush=True)
        with log_path.open("a", encoding="utf-8") as lf:
            lf.write(line + "\n")

    added_running = 0
    enriched_running = 0
    skipped_running = 0

    def _on_event(
        rec: dict[str, Any],
        action: str,
        model_used: str,
        latency_ms: int,
        detail: str = "",
        new_inter: int | None = None,
        new_se: int | None = None,
        new_ing: int | None = None,
    ) -> None:
        nonlocal added_running, enriched_running
        if action == "added":
            added_running += 1
            ni = new_inter if new_inter is not None else len(rec.get("interactions") or [])
            nse = new_se if new_se is not None else len(rec.get("side_effects") or [])
            ning = new_ing if new_ing is not None else len(rec.get("active_ingredients") or [])
        elif action == "enriched":
            enriched_running += 1
            ni = new_inter or 0
            nse = new_se or 0
            ning = new_ing or 0
        else:
            ni = nse = ning = 0

        ingest_store.record_drug_event(
            db_path=db_path,
            job_id=job_id,
            drug_id=str(rec.get("drug_id") or "-"),
            generic_name=str(rec.get("generic_name") or "-"),
            source_type=source_type,
            action=action,
            new_interactions=ni,
            new_side_effects=nse,
            new_ingredients=ning,
            model_used=model_used,
            latency_ms=latency_ms,
            detail=detail,
        )
        ingest_store.update_job(
            db_path,
            job_id,
            processed_count=added_running + enriched_running + skipped_running,
            added_count=added_running,
            enriched_count=enriched_running,
        )
        ingest_store.touch_heartbeat(db_path, worker_status="running", active_job_id=job_id)

    def _on_progress(**kwargs: Any) -> None:
        nonlocal skipped_running
        if "skipped_dup_count" in kwargs:
            skipped_running = int(kwargs["skipped_dup_count"])
        ingest_store.update_job(db_path, job_id, **kwargs)

    def _should_stop() -> bool:
        cfg_now = ingest_store.get_config(db_path)
        j_now = ingest_store.get_job(db_path, job_id)
        return cfg_now.get("paused") == "true" or (j_now is not None and j_now.get("status") == "cancelled")

    cfg = ingest_store.get_config(db_path)
    batch_size = max(1, int(params.get("batch_size") or cfg.get("batch_size") or 3))
    concurrency = max(1, int(params.get("concurrency") or cfg.get("concurrency") or 2))
    delay_sec = max(0.0, float(params.get("delay_sec") or cfg.get("delay_sec") or 1.0))

    client, model_name = _build_llm_client()
    _log(f"Memulai Job #{job_id}: source={source_type} mode={mode} model={model_name}")

    try:
        res = await run_adapter_job(
            source_type=source_type,
            source_ref=source_ref,
            mode=mode,
            params=params,
            out_path=out_path,
            cache_dir=runtime_dir / "cache",
            client=client,
            model_name=model_name,
            batch_size=batch_size,
            concurrency=concurrency,
            delay_sec=delay_sec,
            log_cb=_log,
            event_cb=_on_event,
            progress_cb=_on_progress,
            should_stop_cb=_should_stop,
        )
    except Exception as exc:
        _log(f"ERROR Job #{job_id}: {exc}")
        ingest_store.update_job(
            db_path,
            job_id,
            status="failed",
            last_error=str(exc)[:400],
            finished_at=ingest_store.utc_now_iso(),
        )
        return "failed"

    stopped = str(res.get("stopped_reason") or "")
    added_n = int(res.get("added") or 0)
    enriched_n = int(res.get("enriched") or 0)
    skipped_n = int(res.get("skipped") or 0)
    failed_b = int(res.get("failed_batches") or 0)

    if stopped.startswith("insufficient_balance"):
        ingest_store.update_job(
            db_path,
            job_id,
            status="paused",
            added_count=added_n,
            enriched_count=enriched_n,
            skipped_dup_count=skipped_n,
            failed_batches=failed_b,
            last_error=stopped[:400],
        )
        if added_n + enriched_n > 0:
            ingest_store.increment_pending_publish(db_path, added_n + enriched_n)
        return "paused_balance"

    j_latest = ingest_store.get_job(db_path, job_id)
    final_status = "cancelled" if (j_latest and j_latest.get("status") == "cancelled") else ("paused" if stopped == "paused" else "completed")
    ingest_store.update_job(
        db_path,
        job_id,
        status=final_status,
        total_candidates=int(res.get("total_candidates") or (added_n + enriched_n + skipped_n)),
        processed_count=added_n + enriched_n + skipped_n,
        added_count=added_n,
        enriched_count=enriched_n,
        skipped_dup_count=skipped_n,
        failed_batches=failed_b,
        finished_at=ingest_store.utc_now_iso() if final_status in ("completed", "cancelled") else "",
    )
    if added_n + enriched_n > 0:
        ingest_store.increment_pending_publish(db_path, added_n + enriched_n)
    _log(f"Job #{job_id} selesai ({final_status}): +{added_n} baru, +{enriched_n} diperkaya, {skipped_n} duplikat.")
    _cleanup_disk_if_low(runtime_dir / "cache")
    return final_status


def _enqueue_next_auto_wave(db_path: Path) -> dict[str, Any] | None:
    cfg = ingest_store.get_config(db_path)
    if cfg.get("auto_refill_24x7") != "true":
        return None
    cursor = int(cfg.get("auto_refill_cursor") or 0)
    wave_idx = cursor % len(AUTO_REFILL_WAVES)
    src_type, src_ref, mode, params = AUTO_REFILL_WAVES[wave_idx]
    ingest_store.set_config_values(db_path, {"auto_refill_cursor": str((cursor + 1) % len(AUTO_REFILL_WAVES))})
    return ingest_store.create_job(
        db_path=db_path,
        source_type=src_type,
        source_ref=src_ref,
        mode=mode,
        priority=1,
        params=params,
    )


async def daemon_loop(once: bool = False, poll_interval: float = 5.0) -> int:
    runtime_dir = _resolve_runtime_dir()
    db_path = ingest_store.get_db_path(runtime_dir)
    ingest_store.init_db(db_path)
    requeued = ingest_store.requeue_stale_running_jobs(db_path)
    if requeued:
        print(f"Recovery: {requeued} job 'running' dikembalikan ke antrean.", flush=True)

    empty_waves = 0
    while True:
        _maybe_publish_to_fuseki(db_path, runtime_dir, force=False)
        cfg = ingest_store.get_config(db_path)

        if cfg.get("paused") == "true":
            ingest_store.touch_heartbeat(db_path, worker_status="paused", active_job_id="")
            if once:
                return 0
            await asyncio.sleep(poll_interval)
            continue

        job = ingest_store.claim_next_job(db_path)
        if job is None:
            if once:
                ingest_store.touch_heartbeat(db_path, worker_status="idle", active_job_id="")
                return 0
            job = _enqueue_next_auto_wave(db_path)
            if job is not None:
                job = ingest_store.claim_next_job(db_path)

        if job is None:
            ingest_store.touch_heartbeat(db_path, worker_status="idle", active_job_id="")
            await asyncio.sleep(poll_interval)
            continue

        outcome = await _execute_job(db_path, runtime_dir, job)
        _maybe_publish_to_fuseki(db_path, runtime_dir, force=False)

        if outcome == "paused_balance":
            ingest_store.touch_heartbeat(db_path, worker_status="paused_balance", active_job_id="")
            if once:
                return 0
            await asyncio.sleep(1800)
            continue

        j_after = ingest_store.get_job(db_path, int(job["id"])) or {}
        if int(j_after.get("added_count") or 0) + int(j_after.get("enriched_count") or 0) == 0:
            empty_waves += 1
        else:
            empty_waves = 0

        if once:
            ingest_store.touch_heartbeat(db_path, worker_status="idle", active_job_id="")
            return 0

        # Cooldown ringan antar wave otomatis agar tidak spam API eksternal
        if empty_waves >= 4:
            ingest_store.touch_heartbeat(db_path, worker_status="cooldown", active_job_id="")
            await asyncio.sleep(180)
            empty_waves = 0
        else:
            await asyncio.sleep(poll_interval)


def main() -> int:
    parser = argparse.ArgumentParser(description="Daemon 24/7 Ekstraksi & Auto-Publish MediFinder")
    parser.add_argument("--once", action="store_true", help="Proses 1 job di antrean lalu keluar")
    parser.add_argument("--poll-interval", type=float, default=5.0)
    args = parser.parse_args()
    return asyncio.run(daemon_loop(once=args.once, poll_interval=args.poll_interval))


if __name__ == "__main__":
    raise SystemExit(main())
