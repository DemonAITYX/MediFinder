from __future__ import annotations

import csv
import io
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

DEFAULT_WORKER_CONFIG: dict[str, str] = {
    "paused": "false",
    "auto_refill_24x7": "true",
    "auto_publish_threshold": "50",
    "auto_publish_interval_minutes": "360",
    "batch_size": "3",
    "concurrency": "2",
    "delay_sec": "1.0",
    "active_job_id": "",
    "worker_heartbeat_at": "",
    "worker_status": "idle",
    "last_publish_at": "",
    "pending_publish_changes": "0",
    "publish_requested": "false",
    "auto_refill_cursor": "0",
}

_CATALOG_CACHE: dict[str, Any] = {"path": "", "mtime": -1.0, "size": -1, "stats": None}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_db_path(runtime_dir: Path | str) -> Path:
    return Path(runtime_dir) / "ingestor.db"


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=10.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


def init_db(db_path: Path) -> None:
    conn = _connect(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_type TEXT NOT NULL,
                source_ref TEXT NOT NULL DEFAULT '',
                mode TEXT NOT NULL DEFAULT 'new_drugs',
                status TEXT NOT NULL DEFAULT 'queued',
                priority INTEGER NOT NULL DEFAULT 5,
                params_json TEXT NOT NULL DEFAULT '{}',
                total_candidates INTEGER NOT NULL DEFAULT 0,
                processed_count INTEGER NOT NULL DEFAULT 0,
                added_count INTEGER NOT NULL DEFAULT 0,
                enriched_count INTEGER NOT NULL DEFAULT 0,
                skipped_dup_count INTEGER NOT NULL DEFAULT 0,
                failed_batches INTEGER NOT NULL DEFAULT 0,
                output_file TEXT NOT NULL DEFAULT '',
                log_file TEXT NOT NULL DEFAULT '',
                last_error TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                started_at TEXT NOT NULL DEFAULT '',
                finished_at TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_jobs_status_prio
                ON jobs(status, priority DESC, id ASC);

            CREATE TABLE IF NOT EXISTS drug_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id INTEGER NOT NULL,
                drug_id TEXT NOT NULL,
                generic_name TEXT NOT NULL,
                source_type TEXT NOT NULL,
                action TEXT NOT NULL,
                new_interactions INTEGER NOT NULL DEFAULT 0,
                new_side_effects INTEGER NOT NULL DEFAULT 0,
                new_ingredients INTEGER NOT NULL DEFAULT 0,
                model_used TEXT NOT NULL DEFAULT '',
                latency_ms INTEGER NOT NULL DEFAULT 0,
                detail TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_drug_events_created
                ON drug_events(created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_drug_events_job
                ON drug_events(job_id);

            CREATE TABLE IF NOT EXISTS publish_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                triggered_by TEXT NOT NULL DEFAULT 'auto',
                drugs_before INTEGER NOT NULL DEFAULT 0,
                drugs_after INTEGER NOT NULL DEFAULT 0,
                interactions_after INTEGER NOT NULL DEFAULT 0,
                side_effects_after INTEGER NOT NULL DEFAULT 0,
                duration_sec REAL NOT NULL DEFAULT 0.0,
                status TEXT NOT NULL DEFAULT 'success',
                error TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS worker_config (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        now = utc_now_iso()
        for k, v in DEFAULT_WORKER_CONFIG.items():
            conn.execute(
                "INSERT OR IGNORE INTO worker_config(key, value, updated_at) VALUES (?, ?, ?)",
                (k, v, now),
            )
    finally:
        conn.close()


def _row_to_job(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    d = dict(row)
    try:
        d["params"] = json.loads(d.get("params_json") or "{}")
    except json.JSONDecodeError:
        d["params"] = {}
    return d


def create_job(
    db_path: Path,
    source_type: str,
    source_ref: str = "",
    mode: str = "new_drugs",
    priority: int = 5,
    params: dict[str, Any] | None = None,
    output_file: str = "",
    log_file: str = "",
) -> dict[str, Any]:
    init_db(db_path)
    now = utc_now_iso()
    params_str = json.dumps(params or {}, ensure_ascii=False)
    conn = _connect(db_path)
    try:
        cur = conn.execute(
            """
            INSERT INTO jobs (
                source_type, source_ref, mode, status, priority, params_json,
                output_file, log_file, created_at, updated_at
            ) VALUES (?, ?, ?, 'queued', ?, ?, ?, ?, ?, ?)
            """,
            (source_type, source_ref, mode, int(priority), params_str, output_file, log_file, now, now),
        )
        job_id = cur.lastrowid
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return _row_to_job(row) or {}
    finally:
        conn.close()


def get_job(db_path: Path, job_id: int) -> dict[str, Any] | None:
    init_db(db_path)
    conn = _connect(db_path)
    try:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (int(job_id),)).fetchone()
        return _row_to_job(row)
    finally:
        conn.close()


def list_jobs(
    db_path: Path,
    status: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    init_db(db_path)
    conn = _connect(db_path)
    try:
        if status:
            rows = conn.execute(
                "SELECT * FROM jobs WHERE status = ? ORDER BY id DESC LIMIT ?",
                (status, int(limit)),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM jobs ORDER BY CASE WHEN status='running' THEN 0 WHEN status='queued' THEN 1 ELSE 2 END, priority DESC, id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
        return [j for r in rows if (j := _row_to_job(r)) is not None]
    finally:
        conn.close()


def claim_next_job(db_path: Path) -> dict[str, Any] | None:
    init_db(db_path)
    conn = _connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM jobs WHERE status = 'queued' ORDER BY priority DESC, id ASC LIMIT 1"
        ).fetchone()
        if row is None:
            conn.execute("COMMIT")
            return None
        now = utc_now_iso()
        conn.execute(
            "UPDATE jobs SET status = 'running', started_at = CASE WHEN started_at = '' THEN ? ELSE started_at END, updated_at = ? WHERE id = ?",
            (now, now, row["id"]),
        )
        conn.execute("COMMIT")
        updated = conn.execute("SELECT * FROM jobs WHERE id = ?", (row["id"],)).fetchone()
        return _row_to_job(updated)
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def update_job(db_path: Path, job_id: int, **fields: Any) -> dict[str, Any] | None:
    if not fields:
        return get_job(db_path, job_id)
    allowed = {
        "status",
        "total_candidates",
        "processed_count",
        "added_count",
        "enriched_count",
        "skipped_dup_count",
        "failed_batches",
        "output_file",
        "log_file",
        "last_error",
        "started_at",
        "finished_at",
    }
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return get_job(db_path, job_id)
    updates["updated_at"] = utc_now_iso()

    set_clause = ", ".join(f"{k} = ?" for k in updates.keys())
    values = list(updates.values()) + [int(job_id)]
    init_db(db_path)
    conn = _connect(db_path)
    try:
        conn.execute(f"UPDATE jobs SET {set_clause} WHERE id = ?", values)
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (int(job_id),)).fetchone()
        return _row_to_job(row)
    finally:
        conn.close()


def cancel_job(db_path: Path, job_id: int) -> dict[str, Any] | None:
    job = get_job(db_path, job_id)
    if not job:
        return None
    if job["status"] in ("completed", "cancelled"):
        return job
    return update_job(db_path, job_id, status="cancelled", finished_at=utc_now_iso())


def retry_job(db_path: Path, job_id: int) -> dict[str, Any] | None:
    job = get_job(db_path, job_id)
    if not job:
        return None
    return update_job(
        db_path,
        job_id,
        status="queued",
        last_error="",
        finished_at="",
    )


def requeue_stale_running_jobs(db_path: Path) -> int:
    """Mengembalikan job berstatus 'running' menjadi 'queued' saat daemon baru restart."""
    init_db(db_path)
    conn = _connect(db_path)
    try:
        now = utc_now_iso()
        cur = conn.execute(
            "UPDATE jobs SET status = 'queued', updated_at = ? WHERE status = 'running'",
            (now,),
        )
        return int(cur.rowcount or 0)
    finally:
        conn.close()


def record_drug_event(
    db_path: Path,
    job_id: int,
    drug_id: str,
    generic_name: str,
    source_type: str,
    action: str,
    new_interactions: int = 0,
    new_side_effects: int = 0,
    new_ingredients: int = 0,
    model_used: str = "",
    latency_ms: int = 0,
    detail: str = "",
) -> None:
    init_db(db_path)
    conn = _connect(db_path)
    try:
        conn.execute(
            """
            INSERT INTO drug_events (
                job_id, drug_id, generic_name, source_type, action,
                new_interactions, new_side_effects, new_ingredients,
                model_used, latency_ms, detail, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(job_id),
                drug_id,
                generic_name,
                source_type,
                action,
                int(new_interactions),
                int(new_side_effects),
                int(new_ingredients),
                model_used,
                int(latency_ms),
                detail[:400],
                utc_now_iso(),
            ),
        )
    finally:
        conn.close()


def record_publish_run(
    db_path: Path,
    triggered_by: str,
    drugs_before: int,
    drugs_after: int,
    interactions_after: int,
    side_effects_after: int,
    duration_sec: float,
    status: str,
    error: str = "",
) -> None:
    init_db(db_path)
    conn = _connect(db_path)
    try:
        conn.execute(
            """
            INSERT INTO publish_runs (
                triggered_by, drugs_before, drugs_after, interactions_after,
                side_effects_after, duration_sec, status, error, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                triggered_by,
                int(drugs_before),
                int(drugs_after),
                int(interactions_after),
                int(side_effects_after),
                float(duration_sec),
                status,
                error[:500],
                utc_now_iso(),
            ),
        )
    finally:
        conn.close()


def get_config(db_path: Path) -> dict[str, str]:
    init_db(db_path)
    conn = _connect(db_path)
    try:
        rows = conn.execute("SELECT key, value FROM worker_config").fetchall()
        cfg = dict(DEFAULT_WORKER_CONFIG)
        for r in rows:
            cfg[str(r["key"])] = str(r["value"])
        return cfg
    finally:
        conn.close()


def set_config_values(db_path: Path, updates: dict[str, Any]) -> dict[str, str]:
    init_db(db_path)
    now = utc_now_iso()
    conn = _connect(db_path)
    try:
        for k, v in updates.items():
            conn.execute(
                """
                INSERT INTO worker_config(key, value, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (str(k), str(v), now),
            )
    finally:
        conn.close()
    return get_config(db_path)


def increment_pending_publish(db_path: Path, delta: int) -> int:
    cfg = get_config(db_path)
    cur = int(cfg.get("pending_publish_changes") or 0)
    nxt = max(0, cur + int(delta))
    set_config_values(db_path, {"pending_publish_changes": str(nxt)})
    return nxt


def touch_heartbeat(
    db_path: Path,
    worker_status: str = "idle",
    active_job_id: str | int = "",
) -> None:
    set_config_values(
        db_path,
        {
            "worker_heartbeat_at": utc_now_iso(),
            "worker_status": worker_status,
            "active_job_id": str(active_job_id or ""),
        },
    )


def get_catalog_stats(drugs_json_path: Path) -> dict[str, Any]:
    if not drugs_json_path.exists():
        return {
            "total_drugs": 0,
            "ioni_count": 0,
            "fda_count": 0,
            "other_count": 0,
            "total_interactions": 0,
            "drugs_with_interactions": 0,
            "total_side_effects": 0,
            "drugs_with_side_effects": 0,
            "total_ingredients": 0,
            "with_atc_count": 0,
            "with_drugbank_count": 0,
            "with_faers_count": 0,
            "pct_atc": 0.0,
            "pct_drugbank": 0.0,
            "pct_faers": 0.0,
        }
    st = drugs_json_path.stat()
    path_s = str(drugs_json_path.resolve())
    if (
        _CATALOG_CACHE["path"] == path_s
        and _CATALOG_CACHE["mtime"] == st.st_mtime
        and _CATALOG_CACHE["size"] == st.st_size
        and _CATALOG_CACHE["stats"] is not None
    ):
        return dict(_CATALOG_CACHE["stats"])

    drugs = json.loads(drugs_json_path.read_text(encoding="utf-8"))
    total = len(drugs)
    ioni = sum(1 for d in drugs if d.get("catalog_source", "IONI-ID") == "IONI-ID")
    fda = sum(1 for d in drugs if d.get("catalog_source") == "FDA-SPL-ID")
    other = max(0, total - ioni - fda)
    drugs_with_inter = sum(1 for d in drugs if d.get("interactions"))
    total_inter = sum(len(d.get("interactions") or []) for d in drugs)
    drugs_with_se = sum(1 for d in drugs if d.get("side_effects"))
    total_se = sum(len(d.get("side_effects") or []) for d in drugs)
    total_ing = sum(len(d.get("active_ingredients") or []) for d in drugs)
    with_atc = sum(
        1
        for d in drugs
        if d.get("atc_code") or (d.get("external_links") or {}).get("atc_code")
    )
    with_db = sum(
        1
        for d in drugs
        if (d.get("external_links") or {}).get("drugbank_id")
    )
    with_faers = sum(1 for d in drugs if d.get("faers_safety_profile"))
    denom = max(1, total)

    stats = {
        "total_drugs": total,
        "ioni_count": ioni,
        "fda_count": fda,
        "other_count": other,
        "total_interactions": total_inter,
        "drugs_with_interactions": drugs_with_inter,
        "total_side_effects": total_se,
        "drugs_with_side_effects": drugs_with_se,
        "total_ingredients": total_ing,
        "with_atc_count": with_atc,
        "with_drugbank_count": with_db,
        "with_faers_count": with_faers,
        "pct_atc": round(with_atc * 100.0 / denom, 1),
        "pct_drugbank": round(with_db * 100.0 / denom, 1),
        "pct_faers": round(with_faers * 100.0 / denom, 1),
    }
    _CATALOG_CACHE.update(
        {"path": path_s, "mtime": st.st_mtime, "size": st.st_size, "stats": dict(stats)}
    )
    return stats


def get_24h_summary(db_path: Path) -> dict[str, int]:
    init_db(db_path)
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn = _connect(db_path)
    try:
        row = conn.execute(
            """
            SELECT
                SUM(CASE WHEN action = 'added' THEN 1 ELSE 0 END) AS added_24h,
                SUM(CASE WHEN action = 'enriched' THEN 1 ELSE 0 END) AS enriched_24h,
                SUM(CASE WHEN action = 'error' THEN 1 ELSE 0 END) AS errors_24h,
                COALESCE(SUM(new_interactions), 0) AS interactions_24h,
                COALESCE(SUM(new_side_effects), 0) AS side_effects_24h,
                COALESCE(SUM(new_ingredients), 0) AS ingredients_24h
            FROM drug_events
            WHERE created_at >= ?
            """,
            (cutoff,),
        ).fetchone()
        return {
            "added_24h": int((row["added_24h"] or 0) if row else 0),
            "enriched_24h": int((row["enriched_24h"] or 0) if row else 0),
            "errors_24h": int((row["errors_24h"] or 0) if row else 0),
            "interactions_24h": int((row["interactions_24h"] or 0) if row else 0),
            "side_effects_24h": int((row["side_effects_24h"] or 0) if row else 0),
            "ingredients_24h": int((row["ingredients_24h"] or 0) if row else 0),
        }
    finally:
        conn.close()


def get_hourly_report(db_path: Path, hours: int = 24) -> list[dict[str, Any]]:
    init_db(db_path)
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    buckets: list[str] = [
        (now - timedelta(hours=offset)).strftime("%Y-%m-%dT%H")
        for offset in range(hours - 1, -1, -1)
    ]
    cutoff = (now - timedelta(hours=hours - 1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT
                substr(created_at, 1, 13) AS hour_key,
                SUM(CASE WHEN action = 'added' THEN 1 ELSE 0 END) AS added,
                SUM(CASE WHEN action = 'enriched' THEN 1 ELSE 0 END) AS enriched,
                SUM(CASE WHEN action = 'error' THEN 1 ELSE 0 END) AS errors
            FROM drug_events
            WHERE created_at >= ?
            GROUP BY hour_key
            """,
            (cutoff,),
        ).fetchall()
        by_hour = {str(r["hour_key"]): dict(r) for r in rows}
        out: list[dict[str, Any]] = []
        for hk in buckets:
            hit = by_hour.get(hk) or {}
            out.append(
                {
                    "hour": hk[11:13] + ":00",
                    "hour_iso": hk,
                    "added": int(hit.get("added") or 0),
                    "enriched": int(hit.get("enriched") or 0),
                    "errors": int(hit.get("errors") or 0),
                }
            )
        return out
    finally:
        conn.close()


def get_source_breakdown(db_path: Path) -> list[dict[str, Any]]:
    init_db(db_path)
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT
                source_type,
                SUM(CASE WHEN action = 'added' THEN 1 ELSE 0 END) AS added,
                SUM(CASE WHEN action = 'enriched' THEN 1 ELSE 0 END) AS enriched,
                SUM(CASE WHEN action = 'error' THEN 1 ELSE 0 END) AS errors,
                COALESCE(SUM(new_interactions), 0) AS new_interactions,
                COALESCE(SUM(new_side_effects), 0) AS new_side_effects,
                COALESCE(SUM(new_ingredients), 0) AS new_ingredients,
                MAX(created_at) AS last_event_at
            FROM drug_events
            GROUP BY source_type
            ORDER BY (added + enriched) DESC
            """
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_recent_events(db_path: Path, limit: int = 50) -> list[dict[str, Any]]:
    init_db(db_path)
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM drug_events ORDER BY id DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_publish_runs(db_path: Path, limit: int = 20) -> list[dict[str, Any]]:
    init_db(db_path)
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM publish_runs ORDER BY id DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def export_report_csv(db_path: Path, limit: int = 2000) -> str:
    events = get_recent_events(db_path, limit=limit)
    buf = io.StringIO()
    fieldnames = [
        "id",
        "created_at",
        "job_id",
        "source_type",
        "action",
        "drug_id",
        "generic_name",
        "new_interactions",
        "new_side_effects",
        "new_ingredients",
        "model_used",
        "latency_ms",
        "detail",
    ]
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    for ev in events:
        writer.writerow({k: ev.get(k, "") for k in fieldnames})
    return buf.getvalue()
