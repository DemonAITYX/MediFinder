from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
RUNTIME_CONTRIB_DIR = BASE_DIR / "runtime" / "contributions"
PUBLISH_LOCK_PATH = BASE_DIR / "runtime" / "publish.lock"
DRUGS_JSON_PATH = BASE_DIR / "data" / "processed" / "drugs.json"


class PublishLock:
    """File lock lintas proses agar auto-publish 24/7 dan vps-sync.sh tidak bertabrakan."""

    def __init__(self, lock_path: Path, timeout_sec: float = 300.0, stale_sec: float = 1800.0) -> None:
        self.lock_path = lock_path
        self.timeout_sec = timeout_sec
        self.stale_sec = stale_sec
        self.fd: int | None = None

    def __enter__(self) -> "PublishLock":
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.time() + self.timeout_sec
        while True:
            try:
                self.fd = os.open(str(self.lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(self.fd, f"{os.getpid()}:{time.time():.0f}\n".encode("utf-8"))
                return self
            except FileExistsError:
                try:
                    age = time.time() - self.lock_path.stat().st_mtime
                    if age > self.stale_sec:
                        self.lock_path.unlink(missing_ok=True)
                        continue
                except OSError:
                    pass
                if time.time() >= deadline:
                    raise RuntimeError(f"Timeout menunggu publish lock: {self.lock_path}")
                time.sleep(1.5)

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None
        try:
            self.lock_path.unlink(missing_ok=True)
        except OSError:
            pass


def detect_python() -> str:
    """Memilih interpreter Python dari backend/.venv jika tersedia agar dependensi lengkap otomatis aktif."""
    candidates = [
        BASE_DIR / "backend" / ".venv" / "Scripts" / "python.exe",
        BASE_DIR / "backend" / ".venv" / "bin" / "python",
        BASE_DIR / ".venv" / "Scripts" / "python.exe",
        BASE_DIR / ".venv" / "bin" / "python",
    ]
    for cand in candidates:
        if cand.exists():
            return str(cand)
    return sys.executable


def run_step(title: str, cmd: list[str], env: dict[str, str]) -> None:
    print(f"\n=== [{title}] ===")
    print("  $", " ".join(cmd), flush=True)
    t0 = time.time()
    result = subprocess.run(cmd, cwd=str(BASE_DIR), env=env)
    if result.returncode != 0:
        raise RuntimeError(f"Langkah '{title}' gagal dengan exit code {result.returncode}.")
    print(f"  -> OK ({time.time() - t0:.1f}s)", flush=True)


def _read_catalog_summary() -> dict[str, int]:
    if not DRUGS_JSON_PATH.exists():
        return {
            "drugs_count": 0,
            "interactions_count": 0,
            "side_effects_count": 0,
            "ingredients_count": 0,
        }
    drugs = json.loads(DRUGS_JSON_PATH.read_text(encoding="utf-8"))
    return {
        "drugs_count": len(drugs),
        "interactions_count": sum(len(d.get("interactions") or []) for d in drugs),
        "side_effects_count": sum(len(d.get("side_effects") or []) for d in drugs),
        "ingredients_count": sum(len(d.get("active_ingredients") or []) for d in drugs),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Pipeline 1-perintah: Merge kontribusi FDA -> Validasi XML/XSD -> Sync SKOS -> Build KG -> Upload ke Fuseki"
    )
    parser.add_argument(
        "--reasoning",
        choices=["fast", "owlrl"],
        default="fast",
        help="Mode reasoning RDF/OWL (default: fast; gunakan owlrl untuk closure penuh)",
    )
    parser.add_argument("--skip-merge", action="store_true", help="Lewati merge data/contributions/*.jsonl")
    parser.add_argument("--skip-upload", action="store_true", help="Lewati upload ke Apache Jena Fuseki (mode offline/CI)")
    parser.add_argument(
        "--skip-named-graphs",
        action="store_true",
        help="Lewati pembuatan ulang obat_asserted.ttl & obat_dataset.trig agar build lebih cepat",
    )
    parser.add_argument(
        "--fuseki-url",
        type=str,
        default="",
        help="Override FUSEKI_URL saat upload (mis. http://127.0.0.1:3030)",
    )
    parser.add_argument(
        "--extra-contributions-dir",
        type=Path,
        action="append",
        default=[],
        help="Folder kontribusi tambahan untuk digabung (otomatis mendeteksi runtime/contributions jika ada)",
    )
    parser.add_argument(
        "--json-summary",
        action="store_true",
        help="Cetak ringkasan metrik JSON terstruktur di baris akhir (PUBLISH_SUMMARY_JSON:{...})",
    )
    args = parser.parse_args()

    py = detect_python()
    env = dict(os.environ)
    if args.fuseki_url:
        env["FUSEKI_URL"] = args.fuseki_url

    t_start = time.time()
    print(f"MediFinder Auto-Publish Pipeline | Python: {py}")

    extra_dirs = [str(p) for p in (args.extra_contributions_dir or [])]
    if not extra_dirs and RUNTIME_CONTRIB_DIR.exists():
        extra_dirs.append(str(RUNTIME_CONTRIB_DIR))

    try:
        with PublishLock(PUBLISH_LOCK_PATH):
            if not args.skip_merge:
                merge_cmd = [py, "data/scripts/merge_contributions.py"]
                for ed in extra_dirs:
                    merge_cmd.extend(["--extra-contributions-dir", ed])
                run_step(
                    "1/5 Merge Kontribusi Shard (data/contributions + runtime/contributions)",
                    merge_cmd,
                    env,
                )

            run_step(
                "2/5 Validasi JSON & Generate CSV / XML / DrugBank XML (+XSD)",
                [py, "data/scripts/validate_and_convert.py"],
                env,
            )

            run_step(
                "3/5 Sinkronisasi Taksonomi SKOS & Sinonim Penyakit",
                [py, "ontology/sync_skos_schema.py"],
                env,
            )

            kg_cmd = [py, "ontology/build_knowledge_graph.py", "--reasoning", args.reasoning]
            if args.skip_named_graphs:
                kg_cmd.append("--skip-named-graphs")
            run_step(
                f"4/5 Build Knowledge Graph RDF/OWL (mode={args.reasoning})",
                kg_cmd,
                env,
            )

            if not args.skip_upload:
                run_step(
                    "5/5 Upload Knowledge Graph Live ke Apache Jena Fuseki",
                    [py, "ontology/upload_to_fuseki.py"],
                    env,
                )
    except RuntimeError as exc:
        print(f"\nERROR PIPELINE: {exc}", file=sys.stderr)
        return 1

    duration_sec = round(time.time() - t_start, 2)
    print(f"\nSEMUA LANGKAH PUBLISH SELESAI DALAM {duration_sec:.1f}s!")
    if not args.skip_upload:
        print("Web MediFinder kini otomatis menampilkan dataset obat & graf pengetahuan terbaru.")
    if args.json_summary:
        summary = _read_catalog_summary()
        summary["duration_sec"] = duration_sec
        print(f"PUBLISH_SUMMARY_JSON:{json.dumps(summary, ensure_ascii=False)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
