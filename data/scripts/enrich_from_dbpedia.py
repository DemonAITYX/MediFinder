from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import httpx

BASE_DIR = Path(__file__).resolve().parents[2]
JSON_PATH = BASE_DIR / "data" / "processed" / "drugs.json"
DBPEDIA_SPARQL_ENDPOINT = "https://dbpedia.org/sparql"

# Pemetaan nama obat lokal -> nama resource DBpedia & DrugBank ID terkurasi sebagai fallback
DRUG_EXTERNAL_MAP: dict[str, dict[str, Any]] = {
    "paracetamol-500mg": {
        "dbpedia_resource": "Paracetamol",
        "drugbank_id": "DB00316",
        "atc_code": "N02BE01",
        "cas_number": "103-90-2",
        "drug_category": "Obat Bebas",
        "dosage_form": "Tablet",
        "packaging": "Strip @ 10 Tablet",
        "het_price_idr": 4500,
        "requires_prescription": False,
    },
    "paracetamol-caffeine-500mg": {
        "dbpedia_resource": "Paracetamol",
        "drugbank_id": "DB00316",
        "atc_code": "N02BE51",
        "cas_number": "103-90-2",
        "drug_category": "Obat Bebas",
        "dosage_form": "Kaplet",
        "packaging": "Strip @ 10 Kaplet",
        "het_price_idr": 13500,
        "requires_prescription": False,
    },
    "ibuprofen-400mg": {
        "dbpedia_resource": "Ibuprofen",
        "drugbank_id": "DB01050",
        "atc_code": "M01AE01",
        "cas_number": "15687-27-1",
        "drug_category": "Obat Bebas Terbatas",
        "dosage_form": "Tablet Salut Selaput",
        "packaging": "Strip @ 10 Tablet",
        "het_price_idr": 8500,
        "requires_prescription": False,
    },
    "asam-mefenamat-500mg": {
        "dbpedia_resource": "Mefenamic_acid",
        "drugbank_id": "DB00784",
        "atc_code": "M01AG01",
        "cas_number": "61-68-7",
        "drug_category": "Obat Keras",
        "dosage_form": "Kaplet Salut Selaput",
        "packaging": "Strip @ 10 Kaplet",
        "het_price_idr": 6500,
        "requires_prescription": True,
    },
    "natrium-diklofenak-50mg": {
        "dbpedia_resource": "Diclofenac",
        "drugbank_id": "DB00586",
        "atc_code": "M01AB05",
        "cas_number": "15307-86-5",
        "drug_category": "Obat Keras",
        "dosage_form": "Tablet Salut Enterik",
        "packaging": "Strip @ 10 Tablet",
        "het_price_idr": 5500,
        "requires_prescription": True,
    },
    "amoxicillin-500mg": {
        "dbpedia_resource": "Amoxicillin",
        "drugbank_id": "DB01060",
        "atc_code": "J01CA04",
        "cas_number": "26787-78-0",
        "drug_category": "Obat Keras",
        "dosage_form": "Kaplet",
        "packaging": "Strip @ 10 Kaplet",
        "het_price_idr": 7500,
        "requires_prescription": True,
    },
    "amoxicillin-clavulanate-625mg": {
        "dbpedia_resource": "Amoxicillin/clavulanic_acid",
        "drugbank_id": "DB01060",
        "atc_code": "J01CR02",
        "cas_number": "74469-00-4",
        "drug_category": "Obat Keras",
        "dosage_form": "Kaplet Salut Selaput",
        "packaging": "Strip @ 6 Kaplet",
        "het_price_idr": 54000,
        "requires_prescription": True,
    },
    "ciprofloxacin-500mg": {
        "dbpedia_resource": "Ciprofloxacin",
        "drugbank_id": "DB00537",
        "atc_code": "J01MA02",
        "cas_number": "85721-33-1",
        "drug_category": "Obat Keras",
        "dosage_form": "Tablet Salut Selaput",
        "packaging": "Strip @ 10 Tablet",
        "het_price_idr": 9500,
        "requires_prescription": True,
    },
    "azithromycin-500mg": {
        "dbpedia_resource": "Azithromycin",
        "drugbank_id": "DB00207",
        "atc_code": "J01FA10",
        "cas_number": "83905-01-5",
        "drug_category": "Obat Keras",
        "dosage_form": "Tablet Salut Selaput",
        "packaging": "Strip @ 6 Tablet",
        "het_price_idr": 38000,
        "requires_prescription": True,
    },
    "cefadroxil-500mg": {
        "dbpedia_resource": "Cefadroxil",
        "drugbank_id": "DB01140",
        "atc_code": "J01DB05",
        "cas_number": "50370-12-2",
        "drug_category": "Obat Keras",
        "dosage_form": "Kapsul",
        "packaging": "Strip @ 10 Kapsul",
        "het_price_idr": 14500,
        "requires_prescription": True,
    },
    "amlodipine-5mg": {
        "dbpedia_resource": "Amlodipine",
        "drugbank_id": "DB00381",
        "atc_code": "C08CA01",
        "cas_number": "88150-42-9",
        "drug_category": "Obat Keras",
        "dosage_form": "Tablet",
        "packaging": "Strip @ 10 Tablet",
        "het_price_idr": 5000,
        "requires_prescription": True,
    },
    "captopril-25mg": {
        "dbpedia_resource": "Captopril",
        "drugbank_id": "DB01197",
        "atc_code": "C09AA01",
        "cas_number": "62571-86-2",
        "drug_category": "Obat Keras",
        "dosage_form": "Tablet",
        "packaging": "Strip @ 10 Tablet",
        "het_price_idr": 4000,
        "requires_prescription": True,
    },
    "valsartan-80mg": {
        "dbpedia_resource": "Valsartan",
        "drugbank_id": "DB00177",
        "atc_code": "C09CA03",
        "cas_number": "137862-53-4",
        "drug_category": "Obat Keras",
        "dosage_form": "Tablet Salut Selaput",
        "packaging": "Blister @ 10 Tablet",
        "het_price_idr": 24000,
        "requires_prescription": True,
    },
    "bisoprolol-5mg": {
        "dbpedia_resource": "Bisoprolol",
        "drugbank_id": "DB00612",
        "atc_code": "C07AB07",
        "cas_number": "66722-44-9",
        "drug_category": "Obat Keras",
        "dosage_form": "Tablet Salut Selaput",
        "packaging": "Strip @ 10 Tablet",
        "het_price_idr": 9000,
        "requires_prescription": True,
    },
    "furosemide-40mg": {
        "dbpedia_resource": "Furosemide",
        "drugbank_id": "DB00695",
        "atc_code": "C03CA01",
        "cas_number": "54-31-9",
        "drug_category": "Obat Keras",
        "dosage_form": "Tablet",
        "packaging": "Strip @ 10 Tablet",
        "het_price_idr": 4500,
        "requires_prescription": True,
    },
    "metformin-500mg": {
        "dbpedia_resource": "Metformin",
        "drugbank_id": "DB00331",
        "atc_code": "A10BA02",
        "cas_number": "657-24-9",
        "drug_category": "Obat Keras",
        "dosage_form": "Tablet",
        "packaging": "Strip @ 10 Tablet",
        "het_price_idr": 4500,
        "requires_prescription": True,
    },
    "glimepiride-2mg": {
        "dbpedia_resource": "Glimepiride",
        "drugbank_id": "DB00222",
        "atc_code": "A10BB12",
        "cas_number": "93479-97-1",
        "drug_category": "Obat Keras",
        "dosage_form": "Tablet",
        "packaging": "Strip @ 10 Tablet",
        "het_price_idr": 8500,
        "requires_prescription": True,
    },
    "glibenclamide-5mg": {
        "dbpedia_resource": "Glibenclamide",
        "drugbank_id": "DB01016",
        "atc_code": "A10BB01",
        "cas_number": "10238-21-8",
        "drug_category": "Obat Keras",
        "dosage_form": "Tablet",
        "packaging": "Strip @ 10 Tablet",
        "het_price_idr": 4000,
        "requires_prescription": True,
    },
    "sitagliptin-100mg": {
        "dbpedia_resource": "Sitagliptin",
        "drugbank_id": "DB01261",
        "atc_code": "A10BH01",
        "cas_number": "486460-32-6",
        "drug_category": "Obat Keras",
        "dosage_form": "Tablet Salut Selaput",
        "packaging": "Blister @ 14 Tablet",
        "het_price_idr": 165000,
        "requires_prescription": True,
    },
    "cetirizine-10mg": {
        "dbpedia_resource": "Cetirizine",
        "drugbank_id": "DB00341",
        "atc_code": "R06AE07",
        "cas_number": "83881-51-0",
        "drug_category": "Obat Bebas Terbatas",
        "dosage_form": "Tablet Salut Selaput",
        "packaging": "Strip @ 10 Tablet",
        "het_price_idr": 6500,
        "requires_prescription": False,
    },
    "loratadine-10mg": {
        "dbpedia_resource": "Loratadine",
        "drugbank_id": "DB00455",
        "atc_code": "R06AX13",
        "cas_number": "79794-75-5",
        "drug_category": "Obat Bebas Terbatas",
        "dosage_form": "Tablet",
        "packaging": "Strip @ 10 Tablet",
        "het_price_idr": 7000,
        "requires_prescription": False,
    },
    "chlorpheniramine-4mg": {
        "dbpedia_resource": "Chlorphenamine",
        "drugbank_id": "DB01114",
        "atc_code": "R06AB04",
        "cas_number": "132-22-9",
        "drug_category": "Obat Bebas Terbatas",
        "dosage_form": "Tablet",
        "packaging": "Strip @ 12 Tablet",
        "het_price_idr": 3500,
        "requires_prescription": False,
    },
    "omeprazole-20mg": {
        "dbpedia_resource": "Omeprazole",
        "drugbank_id": "DB00338",
        "atc_code": "A02BC01",
        "cas_number": "73590-58-6",
        "drug_category": "Obat Keras",
        "dosage_form": "Kapsul Lepas Tunda",
        "packaging": "Strip @ 10 Kapsul",
        "het_price_idr": 9000,
        "requires_prescription": True,
    },
    "lansoprazole-30mg": {
        "dbpedia_resource": "Lansoprazole",
        "drugbank_id": "DB00448",
        "atc_code": "A02BC03",
        "cas_number": "103577-45-3",
        "drug_category": "Obat Keras",
        "dosage_form": "Kapsul Lepas Tunda",
        "packaging": "Strip @ 10 Kapsul",
        "het_price_idr": 14000,
        "requires_prescription": True,
    },
    "antasida-doen": {
        "dbpedia_resource": "Aluminium_hydroxide",
        "drugbank_id": "DB06723",
        "atc_code": "A02AD01",
        "cas_number": "21645-51-2",
        "drug_category": "Obat Bebas",
        "dosage_form": "Tablet Kunyah",
        "packaging": "Strip @ 10 Tablet Kunyah",
        "het_price_idr": 3500,
        "requires_prescription": False,
    },
}


def fetch_dbpedia_batch(resource_names: list[str]) -> dict[str, dict[str, str]]:
    """Mengambil properti farmakologi dan ID DrugBank secara langsung dari DBpedia SPARQL."""
    values_clause = " ".join(f"<http://dbpedia.org/resource/{name}>" for name in sorted(set(resource_names)))
    query = f"""
PREFIX dbo: <http://dbpedia.org/ontology/>
PREFIX dbp: <http://dbpedia.org/property/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

SELECT DISTINCT ?drug ?drugbank ?atcPrefix ?atcSuffix ?casNumber ?bioavailability ?halfLife ?pubchem
WHERE {{
  VALUES ?drug {{ {values_clause} }}
  OPTIONAL {{ ?drug dbo:drugbank ?drugbank . }}
  OPTIONAL {{ ?drug dbp:atcPrefix ?atcPrefix . }}
  OPTIONAL {{ ?drug dbp:atcSuffix ?atcSuffix . }}
  OPTIONAL {{
    {{ ?drug dbo:casNumber ?casNumber . }}
    UNION
    {{ ?drug dbp:casNumber ?casNumber . }}
  }}
  OPTIONAL {{
    {{ ?drug dbo:bioavailability ?bioavailability . }}
    UNION
    {{ ?drug dbp:bioavailability ?bioavailability . }}
  }}
  OPTIONAL {{
    {{ ?drug dbp:eliminationHalfLife ?halfLife . }}
    UNION
    {{ ?drug dbo:eliminationHalfLife ?halfLife . }}
  }}
  OPTIONAL {{ ?drug dbo:pubchem ?pubchem . }}
}}
"""
    headers = {
        "Accept": "application/sparql-results+json",
        "User-Agent": "MediFinder-Semantic-Drug-Catalog/1.0",
    }
    results: dict[str, dict[str, str]] = {}
    try:
        with httpx.Client(timeout=30.0) as client:
            resp = client.get(
                DBPEDIA_SPARQL_ENDPOINT,
                params={"query": query, "format": "json"},
                headers=headers,
            )
            resp.raise_for_status()
            bindings = resp.json().get("results", {}).get("bindings", [])
    except Exception as exc:
        print(f"PERINGATAN: Gagal menghubungi DBpedia SPARQL ({exc}), menggunakan nilai fallback terkurasi.", file=sys.stderr)
        return results

    for row in bindings:
        uri = row.get("drug", {}).get("value", "")
        if not uri:
            continue
        entry = results.setdefault(uri, {})
        for key in ("drugbank", "atcPrefix", "atcSuffix", "casNumber", "bioavailability", "halfLife", "pubchem"):
            val = row.get(key, {}).get("value", "").strip()
            if val and key not in entry:
                entry[key] = val
    return results


def main() -> int:
    with JSON_PATH.open("r", encoding="utf-8") as f:
        drugs: list[dict[str, Any]] = json.load(f)

    resource_names = [
        DRUG_EXTERNAL_MAP[d["drug_id"]]["dbpedia_resource"]
        for d in drugs
        if d["drug_id"] in DRUG_EXTERNAL_MAP
    ]
    dbpedia_data = fetch_dbpedia_batch(resource_names)
    matched_count = 0

    for item in drugs:
        drug_id = item["drug_id"]
        meta = DRUG_EXTERNAL_MAP.get(drug_id)
        if not meta:
            continue

        dbpedia_uri = f"http://dbpedia.org/resource/{meta['dbpedia_resource']}"
        live = dbpedia_data.get(dbpedia_uri, {})
        if live:
            matched_count += 1

        drugbank_id = live.get("drugbank") or meta["drugbank_id"]
        if not drugbank_id.startswith("DB"):
            drugbank_id = meta["drugbank_id"]

        live_atc = ""
        if live.get("atcPrefix") and live.get("atcSuffix"):
            live_atc = f"{live['atcPrefix']}{live['atcSuffix']}"
        atc_code = live_atc or meta["atc_code"]
        cas_number = live.get("casNumber") or meta["cas_number"]
        bioavailability = live.get("bioavailability") or "Data farmakokinetik tersedia pada referensi DrugBank"
        half_life = live.get("halfLife") or "Lihat profil farmakokinetik DrugBank"

        # Field referensi Farmaplus Kemenkes
        item["farmaplus_profile"] = {
            "drug_category": meta["drug_category"],
            "dosage_form": meta["dosage_form"],
            "packaging": meta["packaging"],
            "het_price_idr": meta["het_price_idr"],
            "requires_prescription": meta["requires_prescription"],
        }

        # Field Linked Open Data (DBpedia & DrugBank)
        item["external_links"] = {
            "dbpedia_uri": dbpedia_uri,
            "drugbank_id": drugbank_id,
            "drugbank_url": f"https://go.drugbank.com/drugs/{drugbank_id}",
            "atc_code": atc_code,
            "cas_number": cas_number,
            "bioavailability": bioavailability,
            "elimination_half_life": half_life,
        }

    with JSON_PATH.open("w", encoding="utf-8") as f:
        json.dump(drugs, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print(f"ENRICHMENT SELESAI: {len(drugs)} obat diperkaya ({matched_count} terhubung live ke DBpedia SPARQL).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
