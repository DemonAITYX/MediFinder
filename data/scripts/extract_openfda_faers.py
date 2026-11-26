from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterator

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from meddra_links import get_meddra_metadata

BASE_DIR = Path(__file__).resolve().parents[2]
DEFAULT_FAERS_INPUT = BASE_DIR.parent / "DATA" / "drug-event-0034-of-0036.json"
DEFAULT_CURATED_JSON = BASE_DIR / "data" / "processed" / "drugs.json"
DEFAULT_OPENFDA_OUT = BASE_DIR / "data" / "processed" / "openfda_catalog.json"

# Pemetaan nama generik/zat aktif Indonesia (INN) -> nama standar FDA (USAN / substance_name)
INDONESIA_TO_FDA_ALIASES: dict[str, list[str]] = {
    "paracetamol": ["ACETAMINOPHEN", "PARACETAMOL"],
    "kafein": ["CAFFEINE", "CAFFEINE ANHYDROUS"],
    "ibuprofen": ["IBUPROFEN"],
    "asam mefenamat": ["MEFENAMIC ACID"],
    "natrium diklofenak": ["DICLOFENAC SODIUM", "DICLOFENAC"],
    "amoxicillin": ["AMOXICILLIN", "AMOXICILLIN ANHYDROUS", "AMOXICILLIN TRIHYDRATE"],
    "amoxicillin trihydrate": ["AMOXICILLIN", "AMOXICILLIN ANHYDROUS"],
    "asam klavulanat": ["CLAVULANATE POTASSIUM", "CLAVULANIC ACID"],
    "ciprofloxacin": ["CIPROFLOXACIN", "CIPROFLOXACIN HYDROCHLORIDE"],
    "ciprofloxacin hydrochloride": ["CIPROFLOXACIN", "CIPROFLOXACIN HYDROCHLORIDE"],
    "azithromycin": ["AZITHROMYCIN", "AZITHROMYCIN DIHYDRATE", "AZITHROMYCIN ANHYDROUS"],
    "azithromycin dihydrate": ["AZITHROMYCIN", "AZITHROMYCIN ANHYDROUS"],
    "cefadroxil": ["CEFADROXIL", "CEFADROXIL MONOHYDRATE"],
    "cefadroxil monohydrate": ["CEFADROXIL"],
    "amlodipine": ["AMLODIPINE BESYLATE", "AMLODIPINE"],
    "amlodipine besylate": ["AMLODIPINE BESYLATE", "AMLODIPINE"],
    "captopril": ["CAPTOPRIL"],
    "valsartan": ["VALSARTAN"],
    "bisoprolol": ["BISOPROLOL FUMARATE", "BISOPROLOL"],
    "bisoprolol fumarate": ["BISOPROLOL FUMARATE", "BISOPROLOL"],
    "furosemide": ["FUROSEMIDE"],
    "metformin": ["METFORMIN HYDROCHLORIDE", "METFORMIN"],
    "metformin hydrochloride": ["METFORMIN HYDROCHLORIDE", "METFORMIN"],
    "glimepiride": ["GLIMEPIRIDE"],
    "glibenclamide": ["GLYBURIDE", "GLIBENCLAMIDE"],
    "sitagliptin": ["SITAGLIPTIN PHOSPHATE", "SITAGLIPTIN"],
    "sitagliptin phosphate": ["SITAGLIPTIN PHOSPHATE", "SITAGLIPTIN"],
    "cetirizine": ["CETIRIZINE HYDROCHLORIDE", "CETIRIZINE"],
    "cetirizine dihydrochloride": ["CETIRIZINE HYDROCHLORIDE", "CETIRIZINE"],
    "loratadine": ["LORATADINE"],
    "chlorpheniramine": ["CHLORPHENIRAMINE MALEATE", "CHLORPHENIRAMINE"],
    "chlorpheniramine maleate": ["CHLORPHENIRAMINE MALEATE", "CHLORPHENIRAMINE"],
    "omeprazole": ["OMEPRAZOLE", "OMEPRAZOLE MAGNESIUM"],
    "lansoprazole": ["LANSOPRAZOLE"],
    "aluminium hidroksida": ["ALUMINUM HYDROXIDE"],
    "magnesium hidroksida": ["MAGNESIUM HYDROXIDE"],
    "simvastatin": ["SIMVASTATIN"],
    "atorvastatin": ["ATORVASTATIN CALCIUM TRIHYDRATE", "ATORVASTATIN CALCIUM", "ATORVASTATIN"],
    "atorvastatin calcium": ["ATORVASTATIN CALCIUM TRIHYDRATE", "ATORVASTATIN CALCIUM", "ATORVASTATIN"],
    "aspirin": ["ASPIRIN"],
    "asam asetilsalisilat": ["ASPIRIN"],
    "clopidogrel": ["CLOPIDOGREL BISULFATE", "CLOPIDOGREL"],
    "clopidogrel bisulfate": ["CLOPIDOGREL BISULFATE", "CLOPIDOGREL"],
    "warfarin": ["WARFARIN SODIUM", "WARFARIN"],
    "warfarin sodium": ["WARFARIN SODIUM", "WARFARIN"],
    "spironolactone": ["SPIRONOLACTONE"],
    "salbutamol": ["ALBUTEROL SULFATE", "ALBUTEROL"],
    "salbutamol sulfate": ["ALBUTEROL SULFATE", "ALBUTEROL"],
    "acetylcysteine": ["ACETYLCYSTEINE"],
    "dexamethasone": ["DEXAMETHASONE"],
    "methylprednisolone": ["METHYLPREDNISOLONE"],
    "loperamide": ["LOPERAMIDE HYDROCHLORIDE", "LOPERAMIDE"],
    "loperamide hydrochloride": ["LOPERAMIDE HYDROCHLORIDE", "LOPERAMIDE"],
    "famotidine": ["FAMOTIDINE"],
    "metronidazole": ["METRONIDAZOLE"],
    "ketoconazole": ["KETOCONAZOLE"],
    "acyclovir": ["ACYCLOVIR"],
}

IGNORED_INDICATIONS = {
    "",
    "PRODUCT USED FOR UNKNOWN INDICATION",
    "DRUG USE FOR UNKNOWN INDICATION",
    "UNKNOWN",
    "UNKNOWN INDICATION",
    "UNSPECIFIED",
    "OFF LABEL USE",
}

ADMINISTRATIVE_MEDDRA_TERMS = {
    "DRUG INEFFECTIVE",
    "OFF LABEL USE",
    "PRODUCT USE IN UNAPPROVED INDICATION",
    "PRODUCT USE ISSUE",
    "NO ADVERSE EVENT",
    "MEDICATION ERROR",
    "INCORRECT DOSE ADMINISTERED",
    "DRUG ADMINISTRATION ERROR",
    "INAPPROPRIATE SCHEDULE OF PRODUCT ADMINISTRATION",
    "WRONG TECHNIQUE IN PRODUCT USAGE PROCESS",
    "INTENTIONAL PRODUCT USE ISSUE",
    "UNDERDOSE",
    "PRODUCT DOSE OMISSION ISSUE",
    "PRODUCT STORAGE ERROR",
    "CIRCUMSTANCE OR INFORMATION CAPABLE OF LEADING TO MEDICATION ERROR",
    "CONDITION AGGRAVATED",
    "THERAPY NON-RESPONDER",
    "TREATMENT FAILURE",
    "THERAPEUTIC RESPONSE UNEXPECTED",
}

# Konversi kode unit usia ICH E2B OpenFDA -> tahun
AGE_UNIT_TO_YEARS: dict[str, float] = {
    "800": 10.0,           # Decade
    "801": 1.0,            # Year
    "802": 1.0 / 12.0,     # Month
    "803": 1.0 / 52.0,     # Week
    "804": 1.0 / 365.25,   # Day
    "805": 1.0 / 8766.0,   # Hour
}


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "item"


def clean_title(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", text.strip())
    if cleaned.isupper() and len(cleaned) > 4:
        return cleaned.title()
    return cleaned


def clean_pharm_class(label: str) -> str:
    return re.sub(r"\s*\[(EPC|MoA|PE|CS)\]\s*$", "", label.strip())


def parse_age_group(patient: dict[str, Any]) -> str | None:
    """Mengelompokkan usia pasien FAERS menjadi 'anak' (<18), 'dewasa' (18-59), atau 'lansia' (>=60)."""
    raw_age = patient.get("patientonsetage")
    raw_unit = str(patient.get("patientonsetageunit", "")).strip()
    if raw_age is not None and str(raw_age).strip():
        try:
            age_val = float(str(raw_age).strip())
            factor = AGE_UNIT_TO_YEARS.get(raw_unit, 1.0)
            age_years = age_val * factor
            if 0 <= age_years <= 120:
                if age_years < 18:
                    return "anak"
                if age_years >= 60:
                    return "lansia"
                return "dewasa"
        except ValueError:
            pass

    age_grp = str(patient.get("patientagegroup", "")).strip()
    if age_grp in ("1", "2", "3", "4"):
        return "anak"
    if age_grp == "5":
        return "dewasa"
    if age_grp == "6":
        return "lansia"
    return None


def parse_sex(patient: dict[str, Any]) -> str | None:
    sex = str(patient.get("patientsex", "")).strip()
    if sex == "1":
        return "laki-laki"
    if sex == "2":
        return "perempuan"
    return None


def compute_empirical_safety_score(
    total_reports: int,
    serious_reports: int,
    death_reports: int,
    life_threatening_reports: int,
    hospitalization_reports: int,
) -> float:
    """Menghitung Skor Keamanan Empiris (0-100; makin tinggi = makin minim laporan fatal/serius).

    Menggunakan Laplace smoothing (+10) agar obat dengan sedikit laporan tidak langsung ekstrem 0 atau 100.
    """
    if total_reports <= 0:
        return 85.0
    weighted_severity = (
        death_reports * 3.0
        + life_threatening_reports * 2.0
        + hospitalization_reports * 1.0
        + max(0, serious_reports - death_reports - life_threatening_reports - hospitalization_reports) * 0.35
    )
    risk_index = min(1.0, weighted_severity / (total_reports + 10.0))
    return round(max(0.0, min(100.0, 100.0 * (1.0 - risk_index))), 1)


def iter_openfda_results(json_path: Path) -> Iterator[dict[str, Any]]:
    """Streaming parser hemat memori untuk bulk JSON OpenFDA (mendukung file >1 GB)."""
    is_pretty = False
    with json_path.open("r", encoding="utf-8") as probe:
        for _ in range(40):
            line = probe.readline()
            if not line:
                break
            if line == "    {\n":
                is_pretty = True
                break

    if is_pretty:
        in_results = False
        buf: list[str] = []
        with json_path.open("r", encoding="utf-8") as f:
            for line in f:
                if not in_results:
                    if '"results": [' in line:
                        in_results = True
                    continue
                if line == "    {\n":
                    buf = [line]
                elif buf:
                    if line == "    },\n":
                        buf.append("    }\n")
                        try:
                            yield json.loads("".join(buf))
                        except json.JSONDecodeError:
                            pass
                        buf = []
                    elif line == "    }\n":
                        buf.append(line)
                        try:
                            yield json.loads("".join(buf))
                        except json.JSONDecodeError:
                            pass
                        buf = []
                    else:
                        buf.append(line)
        return

    decoder = json.JSONDecoder()
    chunk_size = 4 * 1024 * 1024
    with json_path.open("r", encoding="utf-8") as f:
        buf_str = ""
        in_array = False
        while True:
            chunk = f.read(chunk_size)
            if not chunk and not buf_str:
                break
            buf_str += chunk
            if not in_array:
                idx = buf_str.find('"results"')
                if idx == -1:
                    buf_str = buf_str[-64:]
                    if not chunk:
                        break
                    continue
                bracket = buf_str.find("[", idx)
                if bracket == -1:
                    continue
                buf_str = buf_str[bracket + 1 :]
                in_array = True

            pos = 0
            length = len(buf_str)
            while pos < length:
                while pos < length and buf_str[pos] in " \r\n\t,":
                    pos += 1
                if pos >= length:
                    break
                if buf_str[pos] == "]":
                    return
                try:
                    obj, end_pos = decoder.raw_decode(buf_str, pos)
                    if isinstance(obj, dict):
                        yield obj
                    pos = end_pos
                except json.JSONDecodeError:
                    break
            buf_str = buf_str[pos:]
            if not chunk:
                break


def extract_substance_key(drug_obj: dict[str, Any]) -> tuple[str | None, str | None, str]:
    openfda = drug_obj.get("openfda") or {}
    uniis = openfda.get("unii") or []
    substances = openfda.get("substance_name") or []
    generics = openfda.get("generic_name") or []

    if len(uniis) == 1:
        unii = uniis[0].strip().upper()
        name = (
            substances[0].strip().upper()
            if substances
            else (generics[0].strip().upper() if generics else "")
        )
        if not name:
            act = (drug_obj.get("activesubstance") or {}).get("activesubstancename", "")
            name = act.strip().upper() or drug_obj.get("medicinalproduct", "").strip().upper()
        return f"UNII:{unii}", unii, name

    act = (drug_obj.get("activesubstance") or {}).get("activesubstancename", "").strip().upper()
    if act and "\\" not in act and "/" not in act:
        return f"NAME:{act}", None, act

    if len(substances) == 1:
        sname = substances[0].strip().upper()
        return f"NAME:{sname}", None, sname

    return None, None, ""


def _new_demo_bucket() -> dict[str, Any]:
    return {
        "total_reports": 0,
        "serious_reports": 0,
        "death_reports": 0,
        "hospitalization_reports": 0,
        "reactions": Counter(),
        "serious_reactions": Counter(),
    }


def aggregate_faers(
    input_paths: list[Path],
) -> tuple[dict[str, dict[str, Any]], dict[tuple[str, str], dict[str, Any]], str, int]:
    """Mengagregasi profil farmakovigilans, demografi pasien, skor keamanan, MedDRA, dan polifarmasi."""
    substances: dict[str, dict[str, Any]] = {}
    name_to_key: dict[str, str] = {}
    polypharmacy_pairs: dict[tuple[str, str], dict[str, Any]] = {}
    meddra_versions: Counter[str] = Counter()
    total_reports_processed = 0

    for path in input_paths:
        for report in iter_openfda_results(path):
            total_reports_processed += 1
            is_serious = str(report.get("serious", "")) == "1"
            is_death = str(report.get("seriousnessdeath", "")) == "1"
            is_hosp = str(report.get("seriousnesshospitalization", "")) == "1"
            is_lt = str(report.get("seriousnesslifethreatening", "")) == "1"
            is_severe_outcome = is_death or is_hosp or is_lt

            patient = report.get("patient") or {}
            age_group = parse_age_group(patient)
            sex = parse_sex(patient)

            reactions_raw = patient.get("reaction") or []
            clinical_pts: list[str] = []
            for r in reactions_raw:
                if not isinstance(r, dict):
                    continue
                ver = str(r.get("reactionmeddraversionpt", "")).strip()
                if ver:
                    meddra_versions[ver] += 1
                pt = str(r.get("reactionmeddrapt", "")).strip()
                if pt and pt.upper() not in ADMINISTRATIVE_MEDDRA_TERMS:
                    clinical_pts.append(pt)
            unique_pts = set(clinical_pts)

            drugs_raw = patient.get("drug") or []
            seen_primary: set[str] = set()
            seen_any: set[str] = set()
            roles_in_report: dict[str, set[str]] = defaultdict(set)

            for dr in drugs_raw:
                if not isinstance(dr, dict):
                    continue
                key, unii, canonical_name = extract_substance_key(dr)
                if not key or not canonical_name:
                    continue

                char_code = str(dr.get("drugcharacterization", ""))
                openfda = dr.get("openfda") or {}

                if key.startswith("UNII:"):
                    name_to_key[canonical_name] = key
                elif canonical_name in name_to_key:
                    key = name_to_key[canonical_name]

                entry = substances.get(key)
                if entry is None:
                    entry = {
                        "key": key,
                        "unii": unii,
                        "canonical_name": canonical_name,
                        "rxcui": set(),
                        "nui": set(),
                        "generic_names": Counter(),
                        "brand_names": Counter(),
                        "routes": Counter(),
                        "product_types": Counter(),
                        "epc": Counter(),
                        "moa": Counter(),
                        "pe": Counter(),
                        "cs": Counter(),
                        "indications": Counter(),
                        "primary_reports": 0,
                        "serious_primary_reports": 0,
                        "death_reports": 0,
                        "hospitalization_reports": 0,
                        "life_threatening_reports": 0,
                        "any_role_reports": 0,
                        "reactions": Counter(),
                        "serious_reactions": Counter(),
                        "death_reactions": Counter(),
                        "hosp_reactions": Counter(),
                        "by_age_group": defaultdict(_new_demo_bucket),
                        "by_sex": defaultdict(_new_demo_bucket),
                    }
                    substances[key] = entry
                elif unii and not entry["unii"]:
                    entry["unii"] = unii

                openfda_uniis = openfda.get("unii") or []
                openfda_subs = openfda.get("substance_name") or []
                openfda_gens = openfda.get("generic_name") or []
                is_clean_single = (
                    len(openfda_uniis) == 1
                    and len(openfda_subs) == 1
                    and all(
                        " AND " not in g.upper() and "," not in g and "/" not in g
                        for g in openfda_gens[:2]
                    )
                )

                for rxc in (openfda.get("rxcui") or [])[:8]:
                    if len(entry["rxcui"]) < 15:
                        entry["rxcui"].add(str(rxc).strip())
                for nui in (openfda.get("nui") or [])[:8]:
                    if len(entry["nui"]) < 15:
                        entry["nui"].add(str(nui).strip())
                for gn in openfda_gens[:4]:
                    entry["generic_names"][gn.strip().upper()] += 1
                for bn in (openfda.get("brand_name") or [])[:6]:
                    bn_clean = bn.strip()
                    if bn_clean and len(bn_clean) <= 60:
                        entry["brand_names"][bn_clean] += 1
                for rt in (openfda.get("route") or [])[:4]:
                    entry["routes"][rt.strip().upper()] += 1
                for pt in (openfda.get("product_type") or [])[:2]:
                    entry["product_types"][pt.strip().upper()] += 1
                if is_clean_single:
                    for val in openfda.get("pharm_class_epc") or []:
                        entry["epc"][clean_pharm_class(val)] += 1
                    for val in openfda.get("pharm_class_moa") or []:
                        entry["moa"][clean_pharm_class(val)] += 1
                    for val in openfda.get("pharm_class_pe") or []:
                        entry["pe"][clean_pharm_class(val)] += 1
                    for val in openfda.get("pharm_class_cs") or []:
                        entry["cs"][clean_pharm_class(val)] += 1

                ind = str(dr.get("drugindication", "")).strip()
                if ind.upper() not in IGNORED_INDICATIONS:
                    entry["indications"][clean_title(ind)] += 1

                if key not in seen_any:
                    entry["any_role_reports"] += 1
                    seen_any.add(key)
                if char_code in ("1", "2", "3"):
                    roles_in_report[key].add(char_code)

                if char_code == "1" and key not in seen_primary:
                    seen_primary.add(key)
                    entry["primary_reports"] += 1
                    if is_serious:
                        entry["serious_primary_reports"] += 1
                    if is_death:
                        entry["death_reports"] += 1
                    if is_hosp:
                        entry["hospitalization_reports"] += 1
                    if is_lt:
                        entry["life_threatening_reports"] += 1

                    for pt_name in unique_pts:
                        entry["reactions"][pt_name] += 1
                        if is_serious:
                            entry["serious_reactions"][pt_name] += 1
                        if is_death:
                            entry["death_reactions"][pt_name] += 1
                        if is_hosp:
                            entry["hosp_reactions"][pt_name] += 1

                    # Profil Demografis: Kelompok Usia & Jenis Kelamin
                    if age_group:
                        b = entry["by_age_group"][age_group]
                        b["total_reports"] += 1
                        if is_serious:
                            b["serious_reports"] += 1
                        if is_death:
                            b["death_reports"] += 1
                        if is_hosp:
                            b["hospitalization_reports"] += 1
                        for pt_name in unique_pts:
                            b["reactions"][pt_name] += 1
                            if is_serious:
                                b["serious_reactions"][pt_name] += 1

                    if sex:
                        b = entry["by_sex"][sex]
                        b["total_reports"] += 1
                        if is_serious:
                            b["serious_reports"] += 1
                        if is_death:
                            b["death_reports"] += 1
                        if is_hosp:
                            b["hospitalization_reports"] += 1
                        for pt_name in unique_pts:
                            b["reactions"][pt_name] += 1
                            if is_serious:
                                b["serious_reactions"][pt_name] += 1

            # Deteksi Pola Polifarmasi:
            # 1) Laporan dengan drugcharacterization == "3" (Interacting)
            # 2) Laporan kasus serius (kematian / rawat inap / mengancam jiwa) dengan >= 2 obat (Suspect + Concomitant / Dual-Suspect)
            has_interacting = any("3" in rset for rset in roles_in_report.values())
            if len(roles_in_report) >= 2 and (has_interacting or is_severe_outcome):
                # Batasi maksimum 12 obat per laporan agar polifarmasi ekstrem tidak meledakkan kombinasi O(N^2)
                report_keys = sorted(
                    k for k, rset in roles_in_report.items() if k.startswith("UNII:")
                )[:12]
                for i in range(len(report_keys)):
                    for j in range(i + 1, len(report_keys)):
                        k1, k2 = report_keys[i], report_keys[j]
                        r1, r2 = roles_in_report[k1], roles_in_report[k2]
                        # Hanya rekam pasangan yang minimal salah satunya Suspect ("1") atau Interacting ("3")
                        if not (("1" in r1 or "3" in r1) or ("1" in r2 or "3" in r2)):
                            continue
                        if "3" in r1 or "3" in r2:
                            pattern = "Interacting"
                        elif "1" in r1 and "1" in r2:
                            pattern = "Dual-Suspect"
                        else:
                            pattern = "Suspect+Concomitant"

                        pair = (k1, k2)
                        p_entry = polypharmacy_pairs.get(pair)
                        if p_entry is None:
                            p_entry = {
                                "count": 0,
                                "serious_count": 0,
                                "death_count": 0,
                                "hospitalization_count": 0,
                                "life_threatening_count": 0,
                                "patterns": Counter(),
                                "reactions": Counter(),
                            }
                            polypharmacy_pairs[pair] = p_entry
                        p_entry["count"] += 1
                        if is_serious:
                            p_entry["serious_count"] += 1
                        if is_death:
                            p_entry["death_count"] += 1
                        if is_hosp:
                            p_entry["hospitalization_count"] += 1
                        if is_lt:
                            p_entry["life_threatening_count"] += 1
                        p_entry["patterns"][pattern] += 1
                        for pt_name in unique_pts:
                            p_entry["reactions"][pt_name] += 1

    meddra_version = meddra_versions.most_common(1)[0][0] if meddra_versions else "29.0"
    return substances, polypharmacy_pairs, meddra_version, total_reports_processed


def _top_clean_classes(counter: Counter[str], max_items: int = 4) -> list[str]:
    if not counter:
        return []
    top_count = counter.most_common(1)[0][1]
    threshold = max(1, int(top_count * 0.25))
    return sorted(cls for cls, cnt in counter.most_common(max_items) if cnt >= threshold)


def _serialize_demo_map(demo_map: dict[str, dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for stratum, bucket in sorted(demo_map.items()):
        if bucket["total_reports"] <= 0:
            continue
        out[stratum] = {
            "total_reports": bucket["total_reports"],
            "serious_reports": bucket["serious_reports"],
            "death_reports": bucket["death_reports"],
            "hospitalization_reports": bucket["hospitalization_reports"],
            "top_reactions": [
                {
                    "effect": pt_name,
                    "report_count": cnt,
                    "serious_count": bucket["serious_reactions"].get(pt_name, 0),
                }
                for pt_name, cnt in bucket["reactions"].most_common(5)
            ],
        }
    return out


def build_polypharmacy_index(
    substances: dict[str, dict[str, Any]],
    polypharmacy_pairs: dict[tuple[str, str], dict[str, Any]],
    min_pair_count: int = 3,
) -> dict[str, list[dict[str, Any]]]:
    pairs_by_key: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for (k1, k2), stats in polypharmacy_pairs.items():
        # Simpan jika merupakan pola Interacting (>=2) atau polifarmasi serius (>= min_pair_count)
        is_explicit_interacting = stats["patterns"].get("Interacting", 0) >= 2
        if not is_explicit_interacting and stats["count"] < min_pair_count:
            continue
        s1 = substances.get(k1)
        s2 = substances.get(k2)
        if not s1 or not s2:
            continue
        dominant_pattern = stats["patterns"].most_common(1)[0][0]
        top_rxns = [r for r, _ in stats["reactions"].most_common(3)]
        for src_key, dst_sub in ((k1, s2), (k2, s1)):
            pairs_by_key[src_key].append(
                {
                    "interacting_substance": clean_title(dst_sub["canonical_name"]),
                    "interacting_unii": dst_sub["unii"],
                    "role_pattern": dominant_pattern,
                    "co_report_count": stats["count"],
                    "serious_count": stats["serious_count"],
                    "death_count": stats["death_count"],
                    "hospitalization_count": stats["hospitalization_count"],
                    "life_threatening_count": stats["life_threatening_count"],
                    "top_reactions": top_rxns,
                }
            )

    for key in pairs_by_key:
        pairs_by_key[key].sort(
            key=lambda x: (
                -1 if x["role_pattern"] == "Interacting" else 0,
                -(x["death_count"] * 3 + x["hospitalization_count"] + x["co_report_count"]),
                x["interacting_substance"],
            )
        )
    return pairs_by_key


def serialize_substance(
    entry: dict[str, Any],
    pairs_by_key: dict[str, list[dict[str, Any]]],
    meddra_version: str,
) -> dict[str, Any]:
    name_display = clean_title(entry["canonical_name"])
    drug_id = f"fda-{slugify(entry['canonical_name'])}"
    product_types = list(entry["product_types"].keys())
    is_otc_only = bool(product_types) and all("OTC" in pt for pt in product_types)

    safety_score = compute_empirical_safety_score(
        total_reports=entry["primary_reports"],
        serious_reports=entry["serious_primary_reports"],
        death_reports=entry["death_reports"],
        life_threatening_reports=entry["life_threatening_reports"],
        hospitalization_reports=entry["hospitalization_reports"],
    )

    top_reactions = []
    for pt_name, count in entry["reactions"].most_common(10):
        meta = get_meddra_metadata(pt_name)
        top_reactions.append(
            {
                "effect": pt_name,
                "id_label": meta["id_label"] or None,
                "meddra_code": meta["meddra_code"] or None,
                "meddra_uri": meta["meddra_uri"],
                "wikidata_uri": meta["wikidata_uri"] or None,
                "report_count": count,
                "serious_count": entry["serious_reactions"].get(pt_name, 0),
                "death_count": entry["death_reactions"].get(pt_name, 0),
                "hospitalization_count": entry["hosp_reactions"].get(pt_name, 0),
            }
        )

    return {
        "drug_id": drug_id,
        "unii": entry["unii"],
        "rxcui": sorted(entry["rxcui"])[:8],
        "nui": sorted(entry["nui"])[:8],
        "substance_name": name_display,
        "generic_names": [clean_title(g) for g, _ in entry["generic_names"].most_common(5)],
        "brand_names": [clean_title(b) for b, _ in entry["brand_names"].most_common(8)],
        "routes": [clean_title(r) for r, _ in entry["routes"].most_common(4)],
        "requires_prescription": not is_otc_only,
        "indications": [ind for ind, _ in entry["indications"].most_common(8)],
        "pharmacologic_classes": {
            "epc": _top_clean_classes(entry["epc"]),
            "moa": _top_clean_classes(entry["moa"]),
            "pe": _top_clean_classes(entry["pe"]),
            "cs": _top_clean_classes(entry["cs"]),
        },
        "faers_safety_profile": {
            "source": "OpenFDA FAERS (Post-Marketing Patient Safety Reports)",
            "meddra_version": meddra_version,
            "primary_suspect_reports": entry["primary_reports"],
            "serious_reports": entry["serious_primary_reports"],
            "death_reports": entry["death_reports"],
            "hospitalization_reports": entry["hospitalization_reports"],
            "life_threatening_reports": entry["life_threatening_reports"],
            "any_role_reports": entry["any_role_reports"],
            "empirical_safety_score": safety_score,
            "top_reactions": top_reactions,
            "demographics": {
                "by_age_group": _serialize_demo_map(entry["by_age_group"]),
                "by_sex": _serialize_demo_map(entry["by_sex"]),
            },
            "polypharmacy_risk_pairs": pairs_by_key.get(entry["key"], [])[:10],
        },
    }


def enrich_curated_drugs(
    curated_path: Path,
    substances: dict[str, dict[str, Any]],
    pairs_by_key: dict[str, list[dict[str, Any]]],
    meddra_version: str,
) -> int:
    with curated_path.open("r", encoding="utf-8") as f:
        drugs: list[dict[str, Any]] = json.load(f)

    by_name: dict[str, dict[str, Any]] = {}
    for entry in substances.values():
        cname = entry["canonical_name"].upper()
        prev = by_name.get(cname)
        if prev is None or (entry["unii"] and not prev["unii"]) or entry["any_role_reports"] > prev["any_role_reports"]:
            by_name[cname] = entry
        for gn in entry["generic_names"]:
            prev_g = by_name.get(gn)
            if prev_g is None or (entry["unii"] and not prev_g["unii"]):
                by_name[gn] = entry

    matched_count = 0
    for drug in drugs:
        candidate_names: list[str] = []
        for ing in drug.get("active_ingredients", []):
            ing_low = ing["name"].strip().lower()
            candidate_names.extend(INDONESIA_TO_FDA_ALIASES.get(ing_low, [ing_low.upper()]))
        gen_low = drug.get("generic_name", "").strip().lower()
        candidate_names.extend(INDONESIA_TO_FDA_ALIASES.get(gen_low, [gen_low.upper()]))

        matched_entries: list[dict[str, Any]] = []
        seen_keys: set[str] = set()
        for cname in candidate_names:
            found = by_name.get(cname.upper())
            if found and found["key"] not in seen_keys:
                matched_entries.append(found)
                seen_keys.add(found["key"])

        if not matched_entries:
            continue

        matched_count += 1
        primary = matched_entries[0]

        ext = drug.setdefault("external_links", {})
        if primary["unii"]:
            ext["unii"] = primary["unii"]
        if primary["rxcui"]:
            ext["rxcui"] = sorted(primary["rxcui"])[0]

        epc_set: set[str] = set()
        moa_set: set[str] = set()
        pe_set: set[str] = set()
        cs_set: set[str] = set()
        for me in matched_entries:
            epc_set.update(_top_clean_classes(me["epc"]))
            moa_set.update(_top_clean_classes(me["moa"]))
            pe_set.update(_top_clean_classes(me["pe"]))
            cs_set.update(_top_clean_classes(me["cs"]))

        if any((epc_set, moa_set, pe_set, cs_set)):
            drug["pharmacologic_classes"] = {
                "epc": sorted(epc_set),
                "moa": sorted(moa_set),
                "pe": sorted(pe_set),
                "cs": sorted(cs_set),
            }
        else:
            drug.pop("pharmacologic_classes", None)

        if primary["primary_reports"] > 0 or primary["any_role_reports"] > 0:
            serialized = serialize_substance(primary, pairs_by_key, meddra_version)
            drug["faers_safety_profile"] = serialized["faers_safety_profile"]

    with curated_path.open("w", encoding="utf-8") as f:
        json.dump(drugs, f, ensure_ascii=False, indent=2)
        f.write("\n")

    return matched_count


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Ekstraksi streaming OpenFDA FAERS (MedDRA, Polifarmasi Serius, Demografi, Skor Keamanan Empiris)"
    )
    parser.add_argument("--input", type=Path, default=DEFAULT_FAERS_INPUT)
    parser.add_argument("--curated", type=Path, default=DEFAULT_CURATED_JSON)
    parser.add_argument("--output", type=Path, default=DEFAULT_OPENFDA_OUT)
    parser.add_argument("--max-drugs", type=int, default=250)
    parser.add_argument("--min-reports", type=int, default=3)
    parser.add_argument("--min-pair-count", type=int, default=3)
    parser.add_argument("--skip-curated-enrich", action="store_true")
    args = parser.parse_args()

    if not args.input.exists():
        print(f"ERROR: Input OpenFDA FAERS tidak ditemukan: {args.input}", file=sys.stderr)
        return 1

    input_paths = (
        sorted(args.input.glob("drug-event-*.json"))
        if args.input.is_dir()
        else [args.input]
    )
    if not input_paths:
        print(f"ERROR: Tidak ada file drug-event-*.json di {args.input}", file=sys.stderr)
        return 1

    t0 = time.time()
    substances, polypharmacy_pairs, meddra_version, total_reports = aggregate_faers(input_paths)
    pairs_by_key = build_polypharmacy_index(
        substances, polypharmacy_pairs, min_pair_count=args.min_pair_count
    )

    curated_matched = 0
    if not args.skip_curated_enrich and args.curated.exists():
        curated_matched = enrich_curated_drugs(
            args.curated, substances, pairs_by_key, meddra_version
        )

    qualified = [
        entry
        for entry in substances.values()
        if entry["unii"]
        and (entry["primary_reports"] >= args.min_reports or entry["any_role_reports"] >= args.min_reports * 2)
        and (entry["epc"] or entry["moa"] or entry["indications"] or entry["reactions"])
    ]
    qualified.sort(
        key=lambda e: (
            -e["primary_reports"],
            -len(e["epc"]) - len(e["moa"]),
            e["canonical_name"],
        )
    )
    if args.max_drugs > 0:
        qualified = qualified[: args.max_drugs]

    exported = [serialize_substance(e, pairs_by_key, meddra_version) for e in qualified]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as f:
        json.dump(
            {
                "meta": {
                    "source": "OpenFDA FAERS Drug Adverse Event Reports",
                    "meddra_version": meddra_version,
                    "source_files": [p.name for p in input_paths],
                    "total_reports_scanned": total_reports,
                    "total_unique_substances_seen": len(substances),
                    "exported_substances": len(exported),
                    "polypharmacy_risk_pairs_exported": sum(len(v) for v in pairs_by_key.values()) // 2,
                },
                "substances": exported,
            },
            f,
            ensure_ascii=False,
            indent=2,
        )
        f.write("\n")

    elapsed = time.time() - t0
    print(f"OPENFDA FAERS EXTRACTION v2 SUKSES ({elapsed:.2f}s):")
    print(f"  - Total laporan dipindai     : {total_reports} (MedDRA v{meddra_version})")
    print(f"  - Zat unik ditemukan         : {len(substances)}")
    print(f"  - Obat Indonesia diperkaya   : {curated_matched}")
    print(f"  - Zat diekspor ke katalog    : {len(exported)} -> {args.output}")
    print(f"  - Pasangan polifarmasi risiko: {sum(len(v) for v in pairs_by_key.values()) // 2}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
