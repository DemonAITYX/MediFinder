from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]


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
    args = parser.parse_args()

    py = detect_python()
    env = dict(os.environ)
    if args.fuseki_url:
        env["FUSEKI_URL"] = args.fuseki_url

    t_start = time.time()
    print(f"MediFinder Auto-Publish Pipeline | Python: {py}")

    try:
        if not args.skip_merge:
            run_step(
                "1/5 Merge Kontribusi Shard (data/contributions/*.jsonl)",
                [py, "data/scripts/merge_contributions.py"],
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

    print(f"\nSEMUA LANGKAH PUBLISH SELESAI DALAM {time.time() - t_start:.1f}s!")
    if not args.skip_upload:
        print("Web MediFinder kini otomatis menampilkan dataset obat & graf pengetahuan terbaru.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
