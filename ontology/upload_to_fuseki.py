from __future__ import annotations

import os
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_TTL_PATH = BASE_DIR / "ontology" / "obat_inferred.ttl"


def upload_turtle_to_fuseki(ttl_path: Path) -> None:
    """Mengunggah file Turtle hasil reasoning ke dataset Apache Jena Fuseki."""
    load_dotenv(BASE_DIR / ".env")

    fuseki_url = os.getenv("FUSEKI_URL", "http://localhost:3030").rstrip("/")
    dataset = os.getenv("FUSEKI_DATASET", "obat")
    user = os.getenv("FUSEKI_USER", "admin")
    password = os.getenv("FUSEKI_PASSWORD", "admin")

    endpoint = f"{fuseki_url}/{dataset}/data?default"
    data_bytes = ttl_path.read_bytes()

    auth = httpx.BasicAuth(user, password) if user and password else None
    headers = {"Content-Type": "text/turtle; charset=utf-8"}

    with httpx.Client(timeout=180.0, auth=auth) as client:
        response = client.put(endpoint, content=data_bytes, headers=headers)
        response.raise_for_status()

    print(f"UPLOAD FUSEKI SUKSES: {ttl_path.name} -> {endpoint} (HTTP {response.status_code})")


def main() -> int:
    if not DEFAULT_TTL_PATH.exists():
        print(f"ERROR: File {DEFAULT_TTL_PATH} belum ditemukan. Jalankan build_knowledge_graph.py terlebih dahulu.", file=sys.stderr)
        return 1

    try:
        upload_turtle_to_fuseki(DEFAULT_TTL_PATH)
    except httpx.HTTPError as exc:
        print(f"ERROR: Gagal mengunggah ke Apache Jena Fuseki: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
