from __future__ import annotations

import argparse
import json
import time
import urllib.parse
from pathlib import Path
from typing import Any

import httpx

BASE_DIR = Path(__file__).resolve().parents[2]
DRUGS_JSON = BASE_DIR / "data" / "processed" / "drugs.json"
OPENFDA_JSON = BASE_DIR / "data" / "processed" / "openfda_catalog.json"
CACHE_PATH = BASE_DIR / "data" / "staging" / "wikidata_enrichment_cache.json"

WIKIDATA_SPARQL_URL = "https://query.wikidata.org/sparql"
USER_AGENT = "MediFinder-SemanticWeb-Academic/4.0 (https://github.com/DemonAITYX/MediFinder)"


def select_top_candidates(
    curated_drugs: list[dict[str, Any]],
    openfda_substances: list[dict[str, Any]],
    limit: int = 960,
) -> list[dict[str, Any]]:
    """Memilih kandidat zat aktif OpenFDA non-overlap terbaik berdasarkan kelengkapan SPL, ATC, & FAERS."""
    curated_uniis = {
        (d.get("external_links") or {}).get("unii", "").strip().upper()
        for d in curated_drugs
        if (d.get("external_links") or {}).get("unii")
    }
    curated_names = {d["generic_name"].strip().lower() for d in curated_drugs}

    scored: list[tuple[int, int, dict[str, Any]]] = []
    for sub in openfda_substances:
        unii = (sub.get("unii") or "").strip().upper()
        name = (sub.get("substance_name") or "").strip()
        if not unii or not name:
            continue
        if unii in curated_uniis or name.lower() in curated_names:
            continue
        lbl = sub.get("fda_label") or {}
        if not lbl.get("indications_and_usage") or not lbl.get("dosage_and_administration"):
            continue
        score = 0
        if lbl.get("mechanism_of_action"):
            score += 3
        elif lbl.get("clinical_pharmacology"):
            score += 2
        if sub.get("atc_classes") or sub.get("atc_code"):
            score += 2
        if sub.get("drugbank_id"):
            score += 2
        if sub.get("cas_number"):
            score += 1
        if sub.get("faers_safety_profile"):
            score += 1
        if (sub.get("pharmacologic_classes") or {}).get("epc"):
            score += 1
        faers_cnt = int((sub.get("faers_safety_profile") or {}).get("primary_suspect_reports", 0))
        scored.append((score, faers_cnt, sub))

    scored.sort(key=lambda x: (-x[0], -x[1], x[2]["substance_name"]))
    return [item[2] for item in scored[:limit]]


def query_wikidata_batch(
    client: httpx.Client,
    uniis: list[str],
) -> dict[str, dict[str, str]]:
    """Menjalankan query SPARQL batch ke Wikidata (CC0) berdasarkan FDA UNII (wdt:P652)."""
    values_str = " ".join(f'"{u}"' for u in uniis)
    sparql = f"""
SELECT ?unii ?item ?drugbank ?atc ?cas ?enWikiTitle ?idLabel WHERE {{
  VALUES ?unii {{ {values_str} }}
  ?item wdt:P652 ?unii .
  OPTIONAL {{ ?item wdt:P715 ?drugbank . }}
  OPTIONAL {{ ?item wdt:P267 ?atc . }}
  OPTIONAL {{ ?item wdt:P231 ?cas . }}
  OPTIONAL {{
    ?enArticle schema:about ?item ;
               schema:isPartOf <https://en.wikipedia.org/> ;
               schema:name ?enWikiTitle .
  }}
  OPTIONAL {{
    ?item rdfs:label ?idLabel .
    FILTER(LANG(?idLabel) = "id")
  }}
}}
"""
    results: dict[str, dict[str, str]] = {}
    for attempt in range(3):
        try:
            resp = client.post(
                WIKIDATA_SPARQL_URL,
                data={"query": sparql},
                headers={
                    "Accept": "application/sparql-results+json",
                    "User-Agent": USER_AGENT,
                },
                timeout=45.0,
            )
            if resp.status_code == 429:
                time.sleep(3.0 * (attempt + 1))
                continue
            resp.raise_for_status()
            bindings = resp.json().get("results", {}).get("bindings", [])
            for b in bindings:
                u = (b.get("unii", {}).get("value") or "").strip().upper()
                if not u:
                    continue
                entry = results.setdefault(u, {})
                if b.get("item", {}).get("value") and not entry.get("wikidata_uri"):
                    entry["wikidata_uri"] = b["item"]["value"]
                if b.get("drugbank", {}).get("value") and not entry.get("drugbank_id"):
                    entry["drugbank_id"] = b["drugbank"]["value"].strip()
                atc_val = (b.get("atc", {}).get("value") or "").strip().upper()
                if atc_val and (not entry.get("atc_code") or len(atc_val) > len(entry["atc_code"])):
                    entry["atc_code"] = atc_val
                if b.get("cas", {}).get("value") and not entry.get("cas_number"):
                    entry["cas_number"] = b["cas"]["value"].strip()
                if b.get("enWikiTitle", {}).get("value") and not entry.get("dbpedia_uri"):
                    title_slug = urllib.parse.quote(
                        b["enWikiTitle"]["value"].strip().replace(" ", "_"),
                        safe="()_,-.'",
                    )
                    entry["dbpedia_uri"] = f"http://dbpedia.org/resource/{title_slug}"
                if b.get("idLabel", {}).get("value") and not entry.get("id_label"):
                    entry["id_label"] = b["idLabel"]["value"].strip()
            return results
        except Exception as exc:
            if attempt == 2:
                print(f"  [WARN] Batch Wikidata gagal setelah 3 percobaan: {exc}")
            else:
                time.sleep(2.0 * (attempt + 1))
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Enrich identifier obat kandidat OpenFDA via Wikidata SPARQL (CC0)")
    parser.add_argument("--limit", type=int, default=960, help="Jumlah kandidat OpenFDA yang dienrich")
    parser.add_argument("--batch-size", type=int, default=45, help="Ukuran batch VALUES SPARQL")
    parser.add_argument("--refresh", action="store_true", help="Abaikan cache lama dan query ulang semua")
    args = parser.parse_args()

    curated = json.loads(DRUGS_JSON.read_text(encoding="utf-8"))
    # Hanya jaga Tier-1 IONI-ID sebagai baseline dedup
    tier1 = [d for d in curated if d.get("catalog_source", "IONI-ID") == "IONI-ID"]
    openfda = json.loads(OPENFDA_JSON.read_text(encoding="utf-8")).get("substances", [])

    candidates = select_top_candidates(tier1, openfda, limit=args.limit)
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    cache: dict[str, dict[str, str]] = {}
    if CACHE_PATH.exists() and not args.refresh:
        cache = json.loads(CACHE_PATH.read_text(encoding="utf-8"))

    missing_uniis = [
        sub["unii"].strip().upper()
        for sub in candidates
        if sub["unii"].strip().upper() not in cache
    ]
    print(f"Kandidat dipilih: {len(candidates)} | Cache lama: {len(cache)} | Perlu query Wikidata: {len(missing_uniis)}")

    if missing_uniis:
        with httpx.Client() as client:
            for i in range(0, len(missing_uniis), args.batch_size):
                chunk = missing_uniis[i : i + args.batch_size]
                batch_res = query_wikidata_batch(client, chunk)
                for u in chunk:
                    cache[u] = batch_res.get(u, {})
                CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
                done = min(i + args.batch_size, len(missing_uniis))
                hits = sum(1 for u in chunk if batch_res.get(u))
                print(f"  Batch {done}/{len(missing_uniis)}: {hits}/{len(chunk)} UNII ditemukan di Wikidata")
                time.sleep(0.8)

    with_db = sum(1 for s in candidates if s.get("drugbank_id") or cache.get(s["unii"].upper(), {}).get("drugbank_id"))
    with_atc7 = sum(
        1
        for s in candidates
        if len(cache.get(s["unii"].upper(), {}).get("atc_code", "")) == 7
        or len(str(s.get("atc_code") or "")) == 7
    )
    with_dbpedia = sum(
        1
        for s in candidates
        if s.get("dbpedia_uri") or cache.get(s["unii"].upper(), {}).get("dbpedia_uri")
    )
    print(f"\nENRICHMENT WIKIDATA SELESAI ({CACHE_PATH}):")
    print(f"  - Kandidat dengan DrugBank ID : {with_db}/{len(candidates)}")
    print(f"  - Kandidat dengan ATC 7-char  : {with_atc7}/{len(candidates)}")
    print(f"  - Kandidat dengan DBpedia URI : {with_dbpedia}/{len(candidates)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
