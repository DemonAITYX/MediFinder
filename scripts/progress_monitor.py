from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parents[1]
DRUGS_JSON = BASE_DIR / "data" / "processed" / "drugs.json"
CONTRIB_DIR = BASE_DIR / "data" / "contributions"
ENV_PATH = BASE_DIR / ".env"

_BASELINE_CACHE: dict[str, Any] = {"mtime": -1.0, "count": 0}


def read_env_model() -> tuple[str, str]:
    if not ENV_PATH.exists():
        return "-", "-"
    vals: dict[str, str] = {}
    for raw in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        vals[k.strip()] = v.strip().strip('"').strip("'")
    return vals.get("LLM_MODEL", "-"), vals.get("LLM_BASE_URL", "-")


def get_baseline_count() -> int:
    if not DRUGS_JSON.exists():
        return 0
    mtime = DRUGS_JSON.stat().st_mtime
    if _BASELINE_CACHE["mtime"] != mtime:
        try:
            data = json.loads(DRUGS_JSON.read_text(encoding="utf-8"))
            _BASELINE_CACHE["count"] = len(data) if isinstance(data, list) else 0
            _BASELINE_CACHE["mtime"] = mtime
        except (OSError, json.JSONDecodeError):
            pass
    return int(_BASELINE_CACHE["count"])


KNOWN_FILE_TARGETS: dict[str, int] = {
    "yopal_extra_part10.jsonl": 56,
    "yopal_extra_part11.jsonl": 100,
    "yopal_extra_part04.jsonl": 54,
    "yopal_extra_part14.jsonl": 38,
}


def extract_dynamic_targets(log_lines: list[str]) -> dict[str, int]:
    targets = dict(KNOWN_FILE_TARGETS)
    for ln in log_lines:
        m = re.search(r"Progres:\s*\+?\d+/(\d+)\s+obat tersimpan ke\s+(\S+\.jsonl)", ln)
        if m:
            targets[m.group(2)] = int(m.group(1))
    return targets


def summarize_contributions(target_per_file: int, dynamic_targets: dict[str, int] | None = None) -> dict[str, Any]:
    files = sorted(CONTRIB_DIR.glob("*.jsonl")) if CONTRIB_DIR.exists() else []
    items: list[dict[str, Any]] = []
    total_added = 0
    latest_all: list[dict[str, Any]] = []
    target_map = dynamic_targets or KNOWN_FILE_TARGETS

    for fp in files:
        lines = [ln for ln in fp.read_text(encoding="utf-8").splitlines() if ln.strip()]
        count = len(lines)
        total_added += count
        st = fp.stat()
        tail_records: list[dict[str, Any]] = []
        for raw in lines[-8:]:
            try:
                obj = json.loads(raw)
                meta = obj.get("_contribution_meta") or {}
                rec = {
                    "file": fp.name,
                    "drug_id": obj.get("drug_id", "-"),
                    "generic_name": obj.get("generic_name", "-"),
                    "therapeutic_class": obj.get("therapeutic_class", "-"),
                    "model": str(meta.get("localization_mode", "-")).replace("llm:", ""),
                }
                tail_records.append(rec)
            except json.JSONDecodeError:
                continue

        latest_all.extend(tail_records[-5:])
        file_target = max(count, target_map.get(fp.name, target_per_file))
        pct = min(100.0, round((count / file_target) * 100.0, 1)) if file_target > 0 else 0.0
        owner_tag = ""
        stem = fp.stem.lower()
        if stem == "yopal_extra_faers":
            owner_tag = "Gelombang 2: FAERS"
        elif stem.startswith("yopal_extra_combo"):
            owner_tag = "Gelombang 3: Kombinasi Rx/OTC"
        elif stem.startswith("yopal_extra_part"):
            owner_tag = "Gelombang 1: Ekspansi Sisa"
        elif stem.startswith("yopal_part0") and stem[-2:] in ("04", "05", "06"):
            owner_tag = "Ambil Alih @vshndrr"
        elif stem.startswith("yopal_part") and stem[-2:] in ("10", "11"):
            owner_tag = "Tugas Utama @yopalll"
        elif stem.startswith("bayu_"):
            owner_tag = "@byuubub"
        items.append(
            {
                "name": fp.name,
                "count": count,
                "target": file_target,
                "percent": pct,
                "updated_at": datetime.fromtimestamp(st.st_mtime).strftime("%H:%M:%S"),
                "idle_seconds": round(max(0.0, time.time() - st.st_mtime), 1),
                "size_kb": round(st.st_size / 1024.0, 1),
                "last_drug": tail_records[-1]["generic_name"] if tail_records else "-",
                "last_model": tail_records[-1]["model"] if tail_records else "-",
                "badge": owner_tag,
            }
        )

    return {
        "files": items,
        "total_added": total_added,
        "latest_drugs": list(reversed(latest_all[-10:])),
    }


def read_latest_log(log_file: Path | None, log_dir: Path | None) -> dict[str, Any]:
    target: Path | None = None
    if log_file and log_file.exists():
        target = log_file
    elif log_dir and log_dir.exists():
        candidates = []
        for p in sorted(log_dir.glob("*.log"), key=lambda x: x.stat().st_mtime, reverse=True):
            try:
                txt = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if "ingest_fda_partition.py" in txt or "ingest_extra_sources.py" in txt or "yopal_" in txt or "OpenFDA Manifest" in txt:
                candidates.append((p, txt))
                break
        if candidates:
            target, content = candidates[0]
            lines = [ln for ln in content.splitlines() if ln.strip()]
            fail_count = sum(1 for ln in lines if "[FAIL BATCH]" in ln)
            return {
                "source": target.name,
                "updated_at": datetime.fromtimestamp(target.stat().st_mtime).strftime("%H:%M:%S"),
                "idle_seconds": round(max(0.0, time.time() - target.stat().st_mtime), 1),
                "fail_batches_seen": fail_count,
                "tail": lines[-20:],
            }
        return {"source": "-", "updated_at": "-", "idle_seconds": 0, "fail_batches_seen": 0, "tail": []}

    if not target:
        return {"source": "-", "updated_at": "-", "idle_seconds": 0, "fail_batches_seen": 0, "tail": []}

    content = target.read_text(encoding="utf-8", errors="replace")
    lines = [ln for ln in content.splitlines() if ln.strip()]
    return {
        "source": target.name,
        "updated_at": datetime.fromtimestamp(target.stat().st_mtime).strftime("%H:%M:%S"),
        "idle_seconds": round(max(0.0, time.time() - target.stat().st_mtime), 1),
        "fail_batches_seen": sum(1 for ln in lines if "[FAIL BATCH]" in ln),
        "tail": lines[-20:],
    }


HTML_PAGE = """<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>MediFinder Live Progress</title>
  <style>
    :root {
      --bg: #0b1117;
      --card: #121a24;
      --border: #223042;
      --text: #e6edf3;
      --muted: #8b9bb4;
      --accent: #14b8a6;
      --accent2: #38bdf8;
      --warn: #f59e0b;
      --ok: #22c55e;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      padding: 20px;
      font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.45;
    }
    .wrap { max-width: 1080px; margin: 0 auto; display: grid; gap: 16px; }
    .header {
      display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px;
      padding-bottom: 12px; border-bottom: 1px solid var(--border);
    }
    .title { font-size: 20px; font-weight: 700; display: flex; align-items: center; gap: 10px; }
    .dot { width: 10px; height: 10px; border-radius: 999px; background: var(--ok); box-shadow: 0 0 10px var(--ok); animation: pulse 1.6s infinite; }
    @keyframes pulse { 0%,100%{opacity:1} 50%{opacity:.35} }
    .meta { color: var(--muted); font-size: 13px; display: flex; gap: 12px; align-items: center; }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; }
    .card {
      background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px;
    }
    .label { font-size: 12px; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; }
    .val { font-size: 24px; font-weight: 700; margin-top: 4px; font-variant-numeric: tabular-nums; }
    .sub { font-size: 12px; color: var(--muted); margin-top: 2px; }
    .bar-bg { width: 100%; height: 12px; background: #1c2735; border-radius: 999px; overflow: hidden; margin-top: 10px; }
    .bar-fill { height: 100%; background: linear-gradient(90deg, var(--accent), var(--accent2)); transition: width .4s ease; }
    .part-row { display: grid; gap: 6px; padding: 10px 0; border-top: 1px solid var(--border); }
    .part-row:first-of-type { border-top: 0; padding-top: 4px; }
    .row-top { display: flex; justify-content: space-between; font-size: 14px; font-weight: 600; }
    .pill { font-size: 11px; padding: 2px 8px; border-radius: 999px; background: #1a2c38; color: var(--accent2); border: 1px solid #264152; }
    table { width: 100%; border-collapse: collapse; font-size: 13px; margin-top: 8px; }
    th, td { text-align: left; padding: 7px 8px; border-bottom: 1px solid var(--border); }
    th { color: var(--muted); font-weight: 600; font-size: 12px; }
    pre {
      margin: 8px 0 0; padding: 12px; background: #070b10; border: 1px solid var(--border);
      border-radius: 8px; font-size: 12px; color: #cbd5e1; max-height: 280px; overflow: auto;
      white-space: pre-wrap; word-break: break-word;
    }
    button {
      background: #1b2836; color: var(--text); border: 1px solid var(--border);
      border-radius: 8px; padding: 5px 10px; cursor: pointer; font-size: 12px;
    }
    button:hover { border-color: var(--accent); }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="header">
      <div class="title"><span class="dot" id="liveDot"></span> MediFinder OpenFDA Live Monitor</div>
      <div class="meta">
        <span>Update: <strong id="ts">-</strong></span>
        <span>Refresh: 2 dtk</span>
        <button id="toggleBtn" onclick="togglePoll()">Jeda</button>
      </div>
    </div>

    <div class="grid">
      <div class="card">
        <div class="label">Total Kontribusi Baru</div>
        <div class="val" id="addedVal">0 / 300</div>
        <div class="sub" id="catalogVal">Katalog total: -</div>
        <div class="bar-bg"><div class="bar-fill" id="totalBar" style="width:0%"></div></div>
      </div>
      <div class="card">
        <div class="label">Model Aktif (.env)</div>
        <div class="val" id="modelVal" style="font-size:18px;word-break:break-all;">-</div>
        <div class="sub" id="endpointVal">-</div>
      </div>
      <div class="card">
        <div class="label">Status Log Worker</div>
        <div class="val" id="logState" style="font-size:18px;">-</div>
        <div class="sub" id="logSub">-</div>
      </div>
    </div>

    <div class="card">
      <div class="label">Progres per Partisi (data/contributions/*.jsonl)</div>
      <div id="partsContainer" style="margin-top:8px;">Memuat...</div>
    </div>

    <div class="card">
      <div class="label">Obat Terbaru yang Berhasil Masuk</div>
      <table>
        <thead><tr><th>File</th><th>Nama Obat</th><th>Golongan Terapi</th><th>Model LLM</th></tr></thead>
        <tbody id="recentBody"></tbody>
      </table>
    </div>

    <div class="card">
      <div class="label">Log Live Worker (<span id="logName">-</span>)</div>
      <pre id="logTail">Menunggu data...</pre>
    </div>
  </div>

  <script>
    let paused = false;
    function esc(s) {
      return String(s ?? "").replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    }
    function togglePoll() {
      paused = !paused;
      document.getElementById('toggleBtn').textContent = paused ? 'Lanjutkan' : 'Jeda';
      document.getElementById('liveDot').style.background = paused ? 'var(--warn)' : 'var(--ok)';
    }
    async function refresh() {
      if (paused) return;
      try {
        const res = await fetch('/api/status?t=' + Date.now());
        const d = await res.json();
        const goal = d.total_goal || 300;
        const pct = Math.min(100, ((d.total_added / goal) * 100)).toFixed(1);
        document.title = `[${d.total_added}/${goal} | ${pct}%] MediFinder Live`;
        document.getElementById('ts').textContent = d.timestamp;
        document.getElementById('addedVal').textContent = `${d.total_added} / ${goal} (${pct}%)`;
        document.getElementById('catalogVal').textContent = `Baseline: ${d.baseline_count} + Baru: ${d.total_added} = ${d.baseline_count + d.total_added} obat`;
        document.getElementById('totalBar').style.width = `${pct}%`;
        document.getElementById('modelVal').textContent = d.env_model;
        document.getElementById('endpointVal').textContent = d.env_base_url;

        const lg = d.log || {};
        document.getElementById('logState').textContent = lg.source && lg.source !== '-' ? `Aktif (${lg.updated_at})` : 'Standby';
        document.getElementById('logSub').textContent = `Idle: ${lg.idle_seconds ?? 0}s | FAIL BATCH: ${lg.fail_batches_seen ?? 0}`;
        document.getElementById('logName').textContent = lg.source || '-';
        const logEl = document.getElementById('logTail');
        logEl.textContent = (lg.tail && lg.tail.length) ? lg.tail.join('\\n') : 'Belum ada log worker.';
        logEl.scrollTop = logEl.scrollHeight;

        const parts = d.files || [];
        document.getElementById('partsContainer').innerHTML = parts.length
          ? parts.map(p => `
              <div class="part-row">
                <div class="row-top">
                  <span>${esc(p.name)} <span class="pill">${esc(p.last_model)}</span> ${p.badge ? `<span class="pill" style="border-color:var(--warn);color:var(--warn);">${esc(p.badge)}</span>` : ''}</span>
                  <span>${p.count} / ${p.target} (${p.percent}%)</span>
                </div>
                <div class="bar-bg"><div class="bar-fill" style="width:${p.percent}%"></div></div>
                <div class="sub">Terakhir masuk: <strong>${esc(p.last_drug)}</strong> | Update: ${esc(p.updated_at)} (${p.idle_seconds}s lalu) | ${p.size_kb} KB</div>
              </div>`).join('')
          : '<div class="sub">Belum ada file *.jsonl di data/contributions/</div>';

        const recent = d.latest_drugs || [];
        document.getElementById('recentBody').innerHTML = recent.length
          ? recent.map(r => `<tr><td>${esc(r.file)}</td><td><strong>${esc(r.generic_name)}</strong></td><td>${esc(r.therapeutic_class)}</td><td><span class="pill">${esc(r.model)}</span></td></tr>`).join('')
          : '<tr><td colspan="4">Belum ada obat tersimpan.</td></tr>';
      } catch (e) {
        document.getElementById('logState').textContent = 'Terputus';
      }
    }
    refresh();
    setInterval(refresh, 2000);
  </script>
</body>
</html>
"""


def build_status_payload(
    target_per_file: int,
    total_goal: int,
    log_file: Path | None,
    log_dir: Path | None,
) -> dict[str, Any]:
    log_info = read_latest_log(log_file, log_dir)
    dyn_targets = extract_dynamic_targets(log_info.get("tail") or [])
    summary = summarize_contributions(target_per_file, dynamic_targets=dyn_targets)
    model, base_url = read_env_model()
    effective_goal = max(total_goal, sum(int(f["target"]) for f in summary["files"]))
    return {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "baseline_count": get_baseline_count(),
        "total_added": summary["total_added"],
        "total_goal": effective_goal,
        "env_model": model,
        "env_base_url": base_url,
        "files": summary["files"],
        "latest_drugs": summary["latest_drugs"],
        "log": log_info,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Dashboard Web Live Monitor progres ingest OpenFDA MediFinder")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--target-per-file", type=int, default=150)
    parser.add_argument("--total-goal", type=int, default=300)
    parser.add_argument("--log-file", type=Path, default=None)
    parser.add_argument("--log-dir", type=Path, default=None)
    args = parser.parse_args()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *msg_args: Any) -> None:
            return

        def do_GET(self) -> None:
            if self.path.startswith("/api/status"):
                payload = build_status_payload(
                    args.target_per_file,
                    args.total_goal,
                    args.log_file,
                    args.log_dir,
                )
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return

            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"MediFinder Live Monitor berjalan di http://{args.host}:{args.port} (Ctrl+C untuk berhenti)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
