from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import httpx

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from atc_taxonomy import is_valid_atc_code

BASE_DIR = Path(__file__).resolve().parents[2]
JSON_PATH = BASE_DIR / "data" / "processed" / "drugs.json"
DBPEDIA_SPARQL_ENDPOINT = "https://dbpedia.org/sparql"

# Nilai waktu paruh (half-life) & interaksi makanan terkurasi (referensi DrugBank / IONI BPOM)
CURATED_PHARM_METADATA: dict[str, dict[str, Any]] = {
    "paracetamol-500mg": {
        "half_life": "1-4 jam",
        "bioavailability": "63-89%",
        "food_interactions": ["Hindari konsumsi alkohol karena meningkatkan risiko hepatotoksisitas (kerusakan hati)."],
    },
    "paracetamol-caffeine-500mg": {
        "half_life": "1-4 jam (Paracetamol); 3-7 jam (Kafein)",
        "bioavailability": "63-89%",
        "food_interactions": [
            "Hindari alkohol untuk mencegah kerusakan hati.",
            "Batasi kopi, teh, atau minuman berkafein lain untuk mencegah jantung berdebar dan insomnia.",
        ],
    },
    "ibuprofen-400mg": {
        "half_life": "1.8-2 jam",
        "bioavailability": "80-100%",
        "food_interactions": ["Minum sesudah makan atau bersama susu untuk mengurangi risiko iritasi lambung."],
    },
    "asam-mefenamat-500mg": {
        "half_life": "2 jam",
        "bioavailability": "90%",
        "food_interactions": ["Minum bersama makanan untuk mengurangi nyeri ulu hati dan iritasi saluran cerna."],
    },
    "natrium-diklofenak-50mg": {
        "half_life": "1.5-2 jam",
        "bioavailability": "50-60%",
        "food_interactions": ["Minum sesudah makan untuk meminimalkan iritasi lambung; hindari alkohol."],
    },
    "amoxicillin-500mg": {
        "half_life": "1-1.5 jam",
        "bioavailability": "74-92%",
        "food_interactions": ["Dapat diminum sebelum atau sesudah makan; minum bersama makanan membantu mengurangi mual."],
    },
    "amoxicillin-clavulanate-625mg": {
        "half_life": "1-1.3 jam",
        "bioavailability": "74-92% (Amoxicillin)",
        "food_interactions": ["Minum pada awal waktu makan untuk meningkatkan penyerapan asam klavulanat dan mengurangi diare."],
    },
    "ciprofloxacin-500mg": {
        "half_life": "3.5-4 jam",
        "bioavailability": "70%",
        "food_interactions": [
            "Hindari konsumsi bersamaan dengan susu, yogurt, atau jus yang diperkaya kalsium (beri jeda minimal 2 jam).",
            "Batasi konsumsi kafein karena ciprofloxacin memperlambat eliminasi kafein.",
        ],
    },
    "azithromycin-500mg": {
        "half_life": "68 jam",
        "bioavailability": "38%",
        "food_interactions": ["Dapat diminum dengan atau tanpa makanan; hindari konsumsi bersamaan dengan antasida berbasis aluminium/magnesium."],
    },
    "cefadroxil-500mg": {
        "half_life": "1.5 jam",
        "bioavailability": "90%",
        "food_interactions": ["Dapat diminum bersama makanan untuk mengurangi rasa tidak nyaman pada lambung."],
    },
    "amlodipine-5mg": {
        "half_life": "30-50 jam",
        "bioavailability": "64-90%",
        "food_interactions": ["Hindari konsumsi grapefruit (jeruk bali merah) dalam jumlah besar karena dapat meningkatkan kadar obat."],
    },
    "captopril-25mg": {
        "half_life": "1.9 jam",
        "bioavailability": "70-75%",
        "food_interactions": ["Minum 1 jam sebelum makan karena makanan mengurangi penyerapan captopril sekitar 30-40%."],
    },
    "valsartan-80mg": {
        "half_life": "6 jam",
        "bioavailability": "25%",
        "food_interactions": ["Hindari suplemen kalium atau pengganti garam tinggi kalium tanpa pengawasan dokter."],
    },
    "bisoprolol-5mg": {
        "half_life": "9-12 jam",
        "bioavailability": ">90%",
        "food_interactions": ["Dapat diminum sebelum atau sesudah makan secara konsisten setiap pagi."],
    },
    "furosemide-40mg": {
        "half_life": "1.5-2 jam",
        "bioavailability": "43-69%",
        "food_interactions": ["Dapat diminum bersama makanan jika terjadi iritasi lambung; perhatikan kecukupan kalium sesuai anjuran dokter."],
    },
    "metformin-500mg": {
        "half_life": "4-8.7 jam",
        "bioavailability": "50-60%",
        "food_interactions": [
            "Wajib diminum bersama atau sesudah makan untuk mengurangi efek samping mual dan diare.",
            "Hindari konsumsi alkohol berlebihan karena meningkatkan risiko asidosis laktat.",
        ],
    },
    "glimepiride-2mg": {
        "half_life": "5-9 jam",
        "bioavailability": "100%",
        "food_interactions": ["Minum segera sebelum atau saat sarapan pagi untuk mencegah hipoglikemia."],
    },
    "glibenclamide-5mg": {
        "half_life": "10 jam",
        "bioavailability": "80-90%",
        "food_interactions": ["Minum segera sebelum makan pagi; hindari melewatkan jadwal makan untuk mencegah hipoglikemia."],
    },
    "sitagliptin-100mg": {
        "half_life": "12.4 jam",
        "bioavailability": "87%",
        "food_interactions": ["Dapat diminum sebelum atau sesudah makan."],
    },
    "cetirizine-10mg": {
        "half_life": "8.3 jam",
        "bioavailability": "70% (diserap baik)",
        "food_interactions": ["Hindari konsumsi alkohol karena dapat memperberat efek kantuk."],
    },
    "loratadine-10mg": {
        "half_life": "8.4 jam (metabolit aktif 28 jam)",
        "bioavailability": "Hampir 100%",
        "food_interactions": ["Dapat diminum sebelum atau sesudah makan."],
    },
    "chlorpheniramine-4mg": {
        "half_life": "14-25 jam",
        "bioavailability": "25-50%",
        "food_interactions": ["Hindari alkohol karena meningkatkan efek sedasi dan kantuk berat."],
    },
    "omeprazole-20mg": {
        "half_life": "0.5-1 jam (efek antisekresi 24 jam)",
        "bioavailability": "35-60%",
        "food_interactions": ["Minum 30-60 menit sebelum makan (sebaiknya sebelum sarapan) agar aktivasi penghambatan asam optimal."],
    },
    "lansoprazole-30mg": {
        "half_life": "1.5 jam",
        "bioavailability": "80-85%",
        "food_interactions": ["Minum 30 menit sebelum makan; telan kapsul utuh tanpa dikunyah."],
    },
    "antasida-doen": {
        "half_life": "Bekerja lokal di saluran cerna (absorpsi sistemik minimal)",
        "bioavailability": "Minimal (<1%)",
        "food_interactions": ["Kunyah 1 jam sesudah makan atau saat nyeri ulu hati; beri jeda minimal 2 jam dari obat oral lain."],
    },
}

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


def _sanitize_bioavailability(raw: str | None, fallback: str) -> str:
    if not raw:
        return fallback
    val = raw.strip()
    if re.fullmatch(r"\d+(\.\d+)?", val):
        num = float(val)
        if 0 < num <= 100:
            return f"{int(num) if num.is_integer() else round(num, 1)}%"
        return fallback
    if any(tok in val.lower() for tok in ("referensi drugbank", "lihat profil")):
        return fallback
    return val


def _sanitize_half_life(raw: str | None, fallback: str) -> str:
    if not raw:
        return fallback
    val = raw.strip()
    # Tolak angka negatif (bug parsing rentang DBpedia seperti "-9000.0")
    if re.fullmatch(r"-?\d+(\.\d+)?", val):
        num = float(val)
        if num <= 0:
            return fallback
        # DBpedia menyimpan eliminationHalfLife dalam detik (mis. 7200.0 = 2 jam)
        hours = num / 3600.0
        if 0.1 <= hours <= 240:
            return f"{round(hours, 1)} jam"
        return fallback
    if any(tok in val.lower() for tok in ("referensi drugbank", "lihat profil")):
        return fallback
    return val


def main() -> int:
    parser = argparse.ArgumentParser(description="Pengayaan & pembersihan metadata DBpedia/DrugBank/Farmaplus")
    parser.add_argument("--offline", action="store_true", help="Gunakan nilai terkurasi tanpa memanggil endpoint DBpedia")
    args = parser.parse_args()

    with JSON_PATH.open("r", encoding="utf-8") as f:
        drugs: list[dict[str, Any]] = json.load(f)

    resource_names = [
        DRUG_EXTERNAL_MAP[d["drug_id"]]["dbpedia_resource"]
        for d in drugs
        if d["drug_id"] in DRUG_EXTERNAL_MAP
    ]
    dbpedia_data = {} if args.offline else fetch_dbpedia_batch(resource_names)
    matched_count = 0

    for item in drugs:
        drug_id = item["drug_id"]
        meta = DRUG_EXTERNAL_MAP.get(drug_id)
        if not meta:
            continue

        curated = CURATED_PHARM_METADATA.get(drug_id, {})
        dbpedia_uri = f"http://dbpedia.org/resource/{meta['dbpedia_resource']}"
        live = dbpedia_data.get(dbpedia_uri, {})
        if live:
            matched_count += 1

        drugbank_id = live.get("drugbank") or meta["drugbank_id"]
        if not re.fullmatch(r"DB[0-9]{5}", drugbank_id):
            drugbank_id = meta["drugbank_id"]

        # Prioritaskan kode ATC terkurasi yang sesuai rute oral/formulasi, validasi pola WHO 7-karakter
        live_atc = ""
        if live.get("atcPrefix") and live.get("atcSuffix"):
            candidate_atc = f"{live['atcPrefix']}{live['atcSuffix']}".strip().upper()
            if is_valid_atc_code(candidate_atc):
                live_atc = candidate_atc
        atc_code = meta["atc_code"] if is_valid_atc_code(meta["atc_code"]) else (live_atc or meta["atc_code"])

        cas_number = live.get("casNumber") or meta["cas_number"]
        bioavailability = _sanitize_bioavailability(
            live.get("bioavailability"),
            curated.get("bioavailability", "Data farmakokinetik tersedia pada referensi DrugBank"),
        )
        half_life = _sanitize_half_life(
            live.get("halfLife"),
            curated.get("half_life", "Lihat profil farmakokinetik DrugBank"),
        )

        # Field referensi Farmaplus Kemenkes
        item["farmaplus_profile"] = {
            "drug_category": meta["drug_category"],
            "dosage_form": meta["dosage_form"],
            "packaging": meta["packaging"],
            "het_price_idr": meta["het_price_idr"],
            "requires_prescription": meta["requires_prescription"],
        }

        # Pertahankan UNII / RxCUI yang sudah diekstrak dari OpenFDA
        existing_ext = item.get("external_links") or {}
        new_ext: dict[str, Any] = {
            "dbpedia_uri": dbpedia_uri,
            "drugbank_id": drugbank_id,
            "drugbank_url": f"https://go.drugbank.com/drugs/{drugbank_id}",
            "atc_code": atc_code,
            "cas_number": cas_number,
        }
        if existing_ext.get("unii"):
            new_ext["unii"] = existing_ext["unii"]
        if existing_ext.get("rxcui"):
            new_ext["rxcui"] = existing_ext["rxcui"]
        new_ext["bioavailability"] = bioavailability
        new_ext["elimination_half_life"] = half_life
        item["external_links"] = new_ext

        if curated.get("food_interactions"):
            item["food_interactions"] = curated["food_interactions"]

    with JSON_PATH.open("w", encoding="utf-8") as f:
        json.dump(drugs, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print(f"ENRICHMENT SELESAI: {len(drugs)} obat diperkaya & dibersihkan ({matched_count} terhubung live ke DBpedia SPARQL).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
