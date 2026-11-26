from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any

from openai import AsyncOpenAI

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from enrich_wikidata_ids import CACHE_PATH as WIKIDATA_CACHE_PATH
from enrich_wikidata_ids import select_top_candidates

BASE_DIR = Path(__file__).resolve().parents[2]
ENV_PATH = BASE_DIR / ".env"
DRUGS_JSON = BASE_DIR / "data" / "processed" / "drugs.json"
OPENFDA_JSON = BASE_DIR / "data" / "processed" / "openfda_catalog.json"
CHECKPOINT_PATH = BASE_DIR / "data" / "staging" / "localized_1000_checkpoint.jsonl"
SKOS_SYNC_META_PATH = BASE_DIR / "data" / "staging" / "localized_skos_metadata.json"

DRUGBANK_ID_RE = re.compile(r"^(DB|APRD|BIOD|BTD|EXPT|NUTR)[0-9]{5}$|^DBSALT[0-9]{6}$")
ATC_RELAXED_RE = re.compile(r"^[A-Z][0-9]{2}[A-Z]{1,2}([0-9]{2})?$")
VALID_SEVERITIES = {"Ringan", "Sedang", "Berat", "Kontraindikasi"}

SKOS_TOP_GROUPS = {
    "kelas_top_analgesik-antiinflamasi": "Analgesik, Antipiretik & Antiinflamasi",
    "kelas_top_antibiotik": "Antibiotik / Antimikroba",
    "kelas_top_antijamur-antivirus": "Antijamur, Antivirus & Antiparasit",
    "kelas_top_kardiovaskular": "Kardiovaskular & Antihipertensi",
    "kelas_top_hematologi-antitrombotik": "Hematologi & Antitrombotik",
    "kelas_top_endokrin-metabolik": "Endokrin & Metabolik",
    "kelas_top_alergi-imunologi": "Alergi & Antihistamin",
    "kelas_top_kortikosteroid-imunomodulator": "Kortikosteroid & Imunomodulator",
    "kelas_top_saluran-napas": "Saluran Pernapasan",
    "kelas_top_saluran-cerna": "Saluran Pencernaan",
    "kelas_top_saraf-psikiatri": "Saraf, Psikiatri & Neurologi",
    "kelas_top_vitamin-nutrisi": "Vitamin, Mineral & Elektrolit",
    "kelas_top_onkologi-antineoplastik": "Onkologi & Antineoplastik",
    "kelas_top_dermatologi": "Dermatologi & Kulit",
    "kelas_top_genitourinari-reproduksi": "Genitourinari & Kesehatan Reproduksi",
    "kelas_top_organ-sensorik": "Mata, Telinga & Organ Sensorik",
    "kelas_top_antidot-diagnostik": "Antidot, Diagnostik & Lainnya",
}

GROUPS_LIST_STR = "\n".join(f"- {k}: {v}" for k, v in SKOS_TOP_GROUPS.items())

SYSTEM_PROMPT = f"""Anda adalah apoteker klinis & kurator DrugBank Indonesia (MediFinder).
Tugas: lokalisasi daftar obat OpenFDA Drug Label (SPL) ke dalam satu JSON Object keyed by UNII berbahasa Indonesia baku.

ATURAN KETAT (ANTI-HALUSINASI):
1. HANYA gunakan fakta medis dari teks OpenFDA SPL, EPC/MoA, dan FAERS yang diberikan.
2. JANGAN mengarang dosis angka baru, harga Rupiah, atau DrugBank ID. Jika dosis anak/maksimal tidak tertulis di SPL, isi jujur: "Lihat monograf klinis / atas anjuran dokter".
3. Seluruh teks narasi WAJIB berbahasa Indonesia baku dan jelas. DILARANG mengisi "-" atau string kosong.
4. Field `indications` WAJIB berupa nama penyakit/kondisi RINGKAS 2-5 kata saja (contoh: "Dermatitis Atopik", "Diabetes Melitus Tipe 2", "Hipertensi", "Kanker Payudara"), BUKAN kalimat panjang!
5. Field `therapeutic_class` WAJIB nama golongan ringkas 2-5 kata Bahasa Indonesia (contoh: "Penghambat Tirosin Kinase", "Agonis Reseptor GLP-1", "Antibodi Monoklonal Onkologi").
6. Field `skos_top_group` WAJIB dipilih persis dari 17 ID ini:
{GROUPS_LIST_STR}
7. Field `severity` pada interaksi WAJIB salah satu dari: "Ringan", "Sedang", "Berat", "Kontraindikasi".
8. Kembalikan HANYA 1 JSON Object murni `{{"<UNII>": {{...}}, ...}}` dalam format KOMPAK (1 baris atau minimal spasi, ringkas & padat) tanpa markdown fence atau penjelasan tambahan.
"""


def load_env_file(env_path: Path) -> dict[str, str]:
    vals: dict[str, str] = {}
    if not env_path.exists():
        return vals
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        vals[k.strip()] = v.strip().strip('"').strip("'")
    return vals


def infer_skos_top_group_from_atc(atc_code: str, epc_list: list[str]) -> str:
    """Pemetaan deterministik fallback dari kode WHO ATC ke 17 SKOS Top Concepts."""
    code = (atc_code or "").strip().upper()
    if code.startswith(("A10",)):
        return "kelas_top_endokrin-metabolik"
    if code.startswith(("A11", "A12")):
        return "kelas_top_vitamin-nutrisi"
    if code.startswith("A"):
        return "kelas_top_saluran-cerna"
    if code.startswith("B"):
        return "kelas_top_hematologi-antitrombotik"
    if code.startswith("C"):
        return "kelas_top_kardiovaskular"
    if code.startswith("D"):
        return "kelas_top_dermatologi"
    if code.startswith("G"):
        return "kelas_top_genitourinari-reproduksi"
    if code.startswith("H02"):
        return "kelas_top_kortikosteroid-imunomodulator"
    if code.startswith("H"):
        return "kelas_top_endokrin-metabolik"
    if code.startswith(("J02", "J05")):
        return "kelas_top_antijamur-antivirus"
    if code.startswith("J"):
        return "kelas_top_antibiotik"
    if code.startswith("L04"):
        return "kelas_top_kortikosteroid-imunomodulator"
    if code.startswith("L"):
        return "kelas_top_onkologi-antineoplastik"
    if code.startswith("M"):
        return "kelas_top_analgesik-antiinflamasi"
    if code.startswith("N02B"):
        return "kelas_top_analgesik-antiinflamasi"
    if code.startswith("N"):
        return "kelas_top_saraf-psikiatri"
    if code.startswith("P"):
        return "kelas_top_antijamur-antivirus"
    if code.startswith("R06"):
        return "kelas_top_alergi-imunologi"
    if code.startswith("R"):
        return "kelas_top_saluran-napas"
    if code.startswith("S"):
        return "kelas_top_organ-sensorik"
    if code.startswith("V"):
        return "kelas_top_antidot-diagnostik"

    epc_joined = " ".join(epc_list).lower()
    if any(k in epc_joined for k in ("kinase", "antineoplastic", "oncolog", "monoclonal", "tumor", "chemother")):
        return "kelas_top_onkologi-antineoplastik"
    if any(k in epc_joined for k in ("antibacterial", "antibiotic", "cephalosporin", "penicillin", "macrolide")):
        return "kelas_top_antibiotik"
    if any(k in epc_joined for k in ("antiviral", "antifungal", "antiretroviral", "antimalarial")):
        return "kelas_top_antijamur-antivirus"
    if any(k in epc_joined for k in ("antihypertensive", "beta-adrenergic", "calcium channel", "diuretic", "statin")):
        return "kelas_top_kardiovaskular"
    if any(k in epc_joined for k in ("anticoagulant", "antiplatelet", "thrombolytic", "hematopoietic")):
        return "kelas_top_hematologi-antitrombotik"
    if any(k in epc_joined for k in ("insulin", "antidiabetic", "thyroid", "hormone")):
        return "kelas_top_endokrin-metabolik"
    if any(k in epc_joined for k in ("corticosteroid", "immunosuppressant", "interleukin")):
        return "kelas_top_kortikosteroid-imunomodulator"
    if any(k in epc_joined for k in ("antihistamine",)):
        return "kelas_top_alergi-imunologi"
    if any(k in epc_joined for k in ("bronchodilator", "asthma", "pulmonary")):
        return "kelas_top_saluran-napas"
    if any(k in epc_joined for k in ("antidepressant", "antipsychotic", "antiepileptic", "benzodiazepine", "opioid", "anesthetic")):
        return "kelas_top_saraf-psikiatri"
    return "kelas_top_antidot-diagnostik"


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "obat"


def _clip(text: str | None, max_len: int) -> str:
    if not text:
        return ""
    cleaned = re.sub(r"\s+", " ", str(text)).strip()
    return cleaned[:max_len]


def _get_best_atc(sub: dict[str, Any], wd: dict[str, str]) -> str:
    atc_code = (
        wd.get("atc_code")
        or str(sub.get("atc_code") or "")
        or ((sub.get("atc_classes") or [{}])[0].get("code") if sub.get("atc_classes") else "")
    ).strip().upper()
    return atc_code if atc_code and ATC_RELAXED_RE.match(atc_code) else ""


def build_batch_prompt(items: list[tuple[dict[str, Any], dict[str, str]]]) -> str:
    blocks: list[str] = []
    for sub, wd in items:
        unii = sub["unii"].strip().upper()
        atc = _get_best_atc(sub, wd)
        lbl = sub.get("fda_label") or {}
        pc = sub.get("pharmacologic_classes") or {}
        fa = sub.get("faers_safety_profile") or {}
        top_rxns = [
            f"{r.get('effect')} ({r.get('report_count', 0)})"
            for r in (fa.get("top_reactions") or [])[:4]
        ]
        spl_inters = [
            f"{li.get('interacting_substance')}[{li.get('severity', 'Sedang')}]"
            for li in (lbl.get("label_interactions") or [])[:4]
        ]
        blocks.append(
            f"[UNII: {unii}] Nama: {sub['substance_name']} | ATC: {atc or '-'} | "
            f"Rute: {', '.join((sub.get('routes') or [])[:2]) or 'Oral'} | "
            f"EPC: {', '.join((pc.get('epc') or [])[:2]) or '-'} | "
            f"MoA: {', '.join((pc.get('moa') or [])[:2]) or '-'}\n"
            f"  Indikasi SPL: {_clip(lbl.get('indications_and_usage'), 520)}\n"
            f"  Dosis SPL: {_clip(lbl.get('dosage_and_administration'), 520)}\n"
            f"  Pediatri SPL: {_clip(lbl.get('pediatric_use'), 200)}\n"
            f"  MoA/Farmakologi SPL: {_clip(lbl.get('mechanism_of_action') or lbl.get('clinical_pharmacology'), 420)}\n"
            f"  Interaksi SPL: {_clip(lbl.get('drug_interactions_summary'), 260)} | Pairs: {', '.join(spl_inters) or '-'}\n"
            f"  FAERS Top: {', '.join(top_rxns) or '-'}"
        )

    schema_example = (
        '{\n'
        '  "<UNII>": {\n'
        '    "therapeutic_class": "Nama golongan 2-5 kata ID",\n'
        '    "skos_top_group": "kelas_top_...",\n'
        '    "description": "Ringkasan klinis 1-2 kalimat ID.",\n'
        '    "mechanism_of_action_id": "Mekanisme kerja 1-2 kalimat ID berdasarkan SPL.",\n'
        '    "indications": ["Nama Penyakit 1 (2-5 kata)", "Nama Penyakit 2 (2-5 kata)"],\n'
        '    "indication_synonyms": {"Nama Penyakit 1 (2-5 kata)": ["sinonim awam ID", "English term"]},\n'
        '    "dosage": {\n'
        '      "adult": "Ringkasan dosis dewasa ID sesuai SPL (maks 200 karakter)",\n'
        '      "pediatric": "Dosis anak sesuai SPL atau Lihat monograf klinis / atas anjuran dokter",\n'
        '      "max_daily_dose": "Dosis maksimal harian sesuai SPL atau Sesuai anjuran dokter / batas toleransi klinis",\n'
        '      "administration_route": "Oral / Intravena / Subkutan / Topikal / Inhalasi"\n'
        '    },\n'
        '    "dosage_form": "Tablet / Kapsul / Injeksi / Krim / Inhaler",\n'
        '    "side_effects": [{"effect": "Efek samping ID", "frequency": "Umum (>10%)"}, {"effect": "Efek samping 2 ID", "frequency": "Sering (1-10%)"}],\n'
        '    "interactions": [{"interacting_drug_or_ingredient": "Nama obat/golongan", "severity": "Ringan|Sedang|Berat|Kontraindikasi", "description": "Penjelasan ringkas ID"}],\n'
        '    "food_interactions": ["Catatan konsumsi makanan/alkohol ID"]\n'
        '  }\n'
        '}'
    )
    return (
        f"Lokalisasi {len(items)} obat berikut ke dalam SATU JSON object dengan key tepat sesuai kode UNII:\n\n"
        + "\n\n".join(blocks)
        + f"\n\nFORMAT JSON WAJIB:\n{schema_example}"
    )


def parse_llm_json(raw: str, expected_uniis: set[str] | None = None) -> dict[str, Any]:
    cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL | re.IGNORECASE).strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        candidate_str = cleaned[start : end + 1]
        try:
            data = json.loads(candidate_str)
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError:
            pass

    # Recovery deterministik: jika JSON terpotong di akhir, ekstrak tiap objek UNII yang utuh
    recovered: dict[str, Any] = {}
    decoder = json.JSONDecoder()
    search_keys = expected_uniis or set()
    for u in search_keys:
        m = re.search(rf'"{re.escape(u)}"\s*:\s*\{{', cleaned)
        if not m:
            continue
        obj_start = m.end() - 1
        try:
            obj, _ = decoder.raw_decode(cleaned[obj_start:])
            if isinstance(obj, dict):
                recovered[u] = obj
        except json.JSONDecodeError:
            continue
    if recovered:
        return recovered
    raise ValueError(f"Gagal parse JSON LLM (len={len(cleaned)})")


def sanitize_localized_payload(
    parsed: dict[str, Any],
    sub: dict[str, Any],
    atc_code: str,
) -> dict[str, Any]:
    """Memvalidasi & menormalisasi hasil JSON LLM agar 100% bebas field kosong dan valid XSD."""
    pc = sub.get("pharmacologic_classes") or {}
    fa = sub.get("faers_safety_profile") or {}
    lbl = sub.get("fda_label") or {}

    def clean_str(val: Any, fallback: str) -> str:
        s = re.sub(r"\s+", " ", str(val or "")).strip()
        if not s or s.lower() in ("-", "n/a", "null", "none", "tidak ada"):
            return fallback
        return s

    tclass = clean_str(
        parsed.get("therapeutic_class"),
        (pc.get("epc") or ["Agen Farmakologis Terstandar"])[0],
    )[:90].rstrip(".,;")
    top_group = str(parsed.get("skos_top_group") or "").strip()
    if top_group not in SKOS_TOP_GROUPS:
        top_group = infer_skos_top_group_from_atc(atc_code, pc.get("epc") or [])

    desc = clean_str(
        parsed.get("description"),
        f"{sub['substance_name']} merupakan obat golongan {tclass} yang terdaftar pada monograf resmi OpenFDA SPL.",
    )[:550]
    moa_id = clean_str(
        parsed.get("mechanism_of_action_id"),
        f"Bekerja sebagai {tclass} sesuai profil farmakologi klinis pada label resmi OpenFDA.",
    )[:550]

    raw_inds = parsed.get("indications") or []
    inds: list[str] = []
    if isinstance(raw_inds, list):
        for item in raw_inds:
            s = clean_str(item, "").rstrip(".,;")
            if len(s) > 75:
                s = " ".join(s.split()[:7]).rstrip(".,;")
            if s and s not in inds:
                inds.append(s)
    if not inds:
        for fallback_ind in (sub.get("indications") or [])[:3]:
            s = clean_str(fallback_ind, "").rstrip(".,;")[:75]
            if s and s not in inds:
                inds.append(s)
    if not inds:
        inds = [f"Terapi {tclass}"[:75]]
    inds = inds[:4]

    raw_syns = parsed.get("indication_synonyms") or {}
    ind_syns: dict[str, list[str]] = {}
    if isinstance(raw_syns, dict):
        for k, v in raw_syns.items():
            if isinstance(v, list):
                cleaned_list = [clean_str(x, "").rstrip(".,;")[:75] for x in v if clean_str(x, "")]
                if cleaned_list:
                    ind_syns[str(k).strip().rstrip(".,;")] = cleaned_list[:5]

    raw_dose = parsed.get("dosage") if isinstance(parsed.get("dosage"), dict) else {}
    routes_fallback = ", ".join((sub.get("routes") or [])[:2]) or "Oral"
    dosage = {
        "adult": clean_str(raw_dose.get("adult"), "Sesuai monograf klinis OpenFDA SPL dan anjuran dokter.")[:300],
        "pediatric": clean_str(raw_dose.get("pediatric"), "Lihat monograf klinis / atas anjuran dokter.")[:240],
        "max_daily_dose": clean_str(raw_dose.get("max_daily_dose"), "Sesuai anjuran dokter dan batas toleransi klinis.")[:200],
        "administration_route": clean_str(raw_dose.get("administration_route"), routes_fallback)[:90],
    }

    dosage_form = clean_str(parsed.get("dosage_form"), "Sediaan Farmasi Standar")[:75]

    raw_se = parsed.get("side_effects") or []
    side_effects: list[dict[str, str]] = []
    seen_se: set[str] = set()
    if isinstance(raw_se, list):
        for se in raw_se:
            if not isinstance(se, dict):
                continue
            eff = clean_str(se.get("effect"), "").rstrip(".,;")
            freq = clean_str(se.get("frequency"), "Dilaporkan pada uji klinis / FAERS")
            if eff and eff.lower() not in seen_se:
                seen_se.add(eff.lower())
                side_effects.append({"effect": eff[:120], "frequency": freq[:75]})
    if len(side_effects) < 2:
        for rxn in (fa.get("top_reactions") or [])[:4]:
            eff = clean_str(rxn.get("id_label") or rxn.get("effect"), "")
            if eff and eff.lower() not in seen_se:
                seen_se.add(eff.lower())
                side_effects.append(
                    {"effect": eff[:120], "frequency": f"Tercatat di FAERS ({rxn.get('report_count', 0)} laporan)"}
                )
    if not side_effects:
        side_effects = [{"effect": "Reaksi hipersensitivitas atau gangguan ringan sesuai label FDA", "frequency": "Frekuensi tidak diketahui"}]
    side_effects = side_effects[:4]

    raw_inter = parsed.get("interactions") or []
    interactions: list[dict[str, str]] = []
    seen_inter: set[str] = set()
    if isinstance(raw_inter, list):
        for inter in raw_inter:
            if not isinstance(inter, dict):
                continue
            tgt = clean_str(inter.get("interacting_drug_or_ingredient"), "").rstrip(".,;")
            sev = clean_str(inter.get("severity"), "Sedang")
            if sev not in VALID_SEVERITIES:
                sev_low = sev.lower()
                if "kontra" in sev_low:
                    sev = "Kontraindikasi"
                elif "berat" in sev_low or "major" in sev_low:
                    sev = "Berat"
                elif "ringan" in sev_low or "minor" in sev_low:
                    sev = "Ringan"
                else:
                    sev = "Sedang"
            idesc = clean_str(inter.get("description"), "Berpotensi menimbulkan interaksi klinis; pantau terapi.")
            if tgt and tgt.lower() not in seen_inter and tgt.lower() != sub["substance_name"].lower():
                seen_inter.add(tgt.lower())
                interactions.append(
                    {
                        "interacting_drug_or_ingredient": tgt[:110],
                        "severity": sev,
                        "description": idesc[:260],
                    }
                )
    if not interactions:
        for li in (lbl.get("label_interactions") or [])[:4]:
            tgt = clean_str(li.get("interacting_substance"), "")
            sev = li.get("severity", "Sedang")
            if sev not in VALID_SEVERITIES:
                sev = "Sedang"
            idesc = clean_str(li.get("description"), "Tercatat interaksi pada label resmi OpenFDA SPL.")
            if tgt and tgt.lower() not in seen_inter:
                seen_inter.add(tgt.lower())
                interactions.append(
                    {
                        "interacting_drug_or_ingredient": tgt[:110],
                        "severity": sev,
                        "description": idesc[:260],
                    }
                )
    interactions = interactions[:4]

    raw_fi = parsed.get("food_interactions") or []
    food_interactions: list[str] = []
    if isinstance(raw_fi, list):
        for fi in raw_fi:
            s = clean_str(fi, "")
            if s and s not in food_interactions:
                food_interactions.append(s[:200])
    if not food_interactions:
        food_interactions = ["Ikuti petunjuk konsumsi terhadap makanan pada label resmi atau anjuran apoteker."]
    food_interactions = food_interactions[:2]

    return {
        "therapeutic_class": tclass,
        "skos_top_group": top_group,
        "description": desc,
        "mechanism_of_action_id": moa_id,
        "indications": inds,
        "indication_synonyms": ind_syns,
        "dosage": dosage,
        "dosage_form": dosage_form,
        "side_effects": side_effects,
        "interactions": interactions,
        "food_interactions": food_interactions,
    }


async def localize_batch(
    sem: asyncio.Semaphore,
    client: AsyncOpenAI,
    model_name: str,
    batch_items: list[tuple[dict[str, Any], dict[str, str]]],
) -> tuple[dict[str, dict[str, Any]], str | None]:
    """Melokalisasi 1 batch obat dengan streaming otomatis untuk combo/reasoning & max_tokens lega (anti terpotong)."""
    prompt = build_batch_prompt(batch_items)
    by_unii = {sub["unii"].strip().upper(): (sub, wd) for sub, wd in batch_items}
    expected_keys = set(by_unii.keys())

    m_low = model_name.lower()
    use_stream = m_low.startswith("combo:") or "sol" in m_low
    if "deepseek" in m_low:
        extra: dict[str, Any] | None = {"thinking": {"type": "disabled"}}
        max_tok = min(4096, max(1800, len(batch_items) * 1150))
    elif use_stream:
        extra = {"reasoning_effort": "low"}
        max_tok = min(12288, max(8192, len(batch_items) * 3200))
    else:
        extra = None
        max_tok = min(4096, max(1800, len(batch_items) * 1150))

    last_err = ""
    for attempt in range(4):
        try:
            async with sem:
                kwargs: dict[str, Any] = {
                    "model": model_name,
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": prompt},
                    ],
                    "temperature": 0.15,
                    "max_tokens": max_tok,
                }
                if extra:
                    kwargs["extra_body"] = extra
                if use_stream:
                    kwargs["stream"] = True
                    stream = await client.chat.completions.create(**kwargs)
                    parts: list[str] = []
                    async for chunk in stream:
                        if not getattr(chunk, "choices", None):
                            continue
                        delta = chunk.choices[0].delta
                        text_piece = getattr(delta, "content", None)
                        if text_piece:
                            parts.append(text_piece)
                    raw = "".join(parts)
                else:
                    resp = await client.chat.completions.create(**kwargs)
                    raw = resp.choices[0].message.content or ""
            parsed_map = parse_llm_json(raw, expected_uniis=expected_keys)
            out: dict[str, dict[str, Any]] = {}
            for k, v in parsed_map.items():
                u = str(k).strip().upper()
                if u in by_unii and isinstance(v, dict):
                    sub, wd = by_unii[u]
                    out[u] = sanitize_localized_payload(v, sub, _get_best_atc(sub, wd))
            if out:
                return out, None
            last_err = "JSON valid namun tidak ada key UNII yang cocok"
        except Exception as exc:
            last_err = str(exc)
            if (
                "saldo tidak mencukupi" in last_err.lower()
                or "insufficient" in last_err.lower()
                or "kuota api key sudah habis" in last_err.lower()
            ):
                return {}, f"INSUFFICIENT_BALANCE: {last_err}"
            if attempt >= 1:
                print(
                    f"  [RETRY {attempt + 1}/4] {len(batch_items)} obat: {last_err[:120]}",
                    flush=True,
                )
            wait_sec = 5.0 * (attempt + 1) if "429" in last_err else 2.5 * (attempt + 1)
            await asyncio.sleep(wait_sec)
    return {}, last_err


def assemble_drug_record(
    sub: dict[str, Any],
    wd: dict[str, str],
    loc: dict[str, Any],
    used_ids: set[str],
) -> dict[str, Any]:
    """Menggabungkan fakta deterministik OpenFDA + Wikidata dengan lokalisasi Bahasa Indonesia ke skema drugs.json."""
    unii = sub["unii"].strip().upper()
    generic_name = sub["substance_name"].strip()

    base_id = slugify(sub.get("drug_id") or generic_name)
    if base_id.startswith("fda-"):
        base_id = base_id[4:] or slugify(generic_name)
    drug_id = base_id
    if drug_id in used_ids:
        drug_id = f"{base_id}-{unii[:4].lower()}"
    used_ids.add(drug_id)

    brands = [b.strip() for b in (sub.get("brand_names") or [])[:5] if b and b.strip()]
    if not brands:
        brands = [f"{generic_name} Generik"]

    req_rx = bool(sub.get("requires_prescription", True))
    drug_category = "Obat Keras" if req_rx else "Obat Bebas"

    atc_code = _get_best_atc(sub, wd)
    db_id = str(sub.get("drugbank_id") or wd.get("drugbank_id") or "").strip()
    if db_id and not DRUGBANK_ID_RE.match(db_id):
        db_id = ""
    db_url = (
        str(sub.get("drugbank_url") or f"https://go.drugbank.com/drugs/{db_id}")
        if db_id
        else ""
    )
    dbpedia_uri = str(sub.get("dbpedia_uri") or wd.get("dbpedia_uri") or "").strip()
    cas_number = str(sub.get("cas_number") or wd.get("cas_number") or "").strip()
    rxcui = str((sub.get("rxcui") or [""])[0] if isinstance(sub.get("rxcui"), list) else (sub.get("rxcui") or "")).strip()
    lbl = sub.get("fda_label") or {}
    bioavail = str(sub.get("bioavailability") or lbl.get("bioavailability") or "").strip()
    half_life = str(sub.get("elimination_half_life") or lbl.get("elimination_half_life") or "").strip()

    ext: dict[str, str] = {"unii": unii}
    if dbpedia_uri:
        ext["dbpedia_uri"] = dbpedia_uri
    if db_id:
        ext["drugbank_id"] = db_id
        ext["drugbank_url"] = db_url
    if atc_code:
        ext["atc_code"] = atc_code
    if cas_number:
        ext["cas_number"] = cas_number
    if rxcui:
        ext["rxcui"] = rxcui
    if bioavail:
        ext["bioavailability"] = bioavail
    if half_life:
        ext["elimination_half_life"] = half_life

    today_iso = date.today().isoformat()
    record: dict[str, Any] = {
        "drug_id": drug_id,
        "generic_name": generic_name,
        "catalog_source": "FDA-SPL-ID",
        "brand_names": brands,
        "active_ingredients": [
            {"name": generic_name, "strength": "Sesuai kekuatan sediaan pada label resmi"}
        ],
        "therapeutic_class": loc["therapeutic_class"],
        "description": loc["description"],
        "mechanism_of_action_id": loc["mechanism_of_action_id"],
        "indications": loc["indications"],
        "dosage": loc["dosage"],
        "side_effects": loc["side_effects"],
        "interactions": loc["interactions"],
        "food_interactions": loc["food_interactions"],
        "dublin_core": {
            "dc_title": f"Monograf Obat {generic_name} (Lokalisasi OpenFDA SPL)",
            "dc_creator": "US FDA (OpenFDA SPL) & Tim Kurasi MediFinder",
            "dc_subject": f"{loc['therapeutic_class']}; {', '.join(loc['indications'][:3])}",
            "dc_description": loc["description"],
            "dc_source": "OpenFDA Drug Label (SPL) & FAERS (Lokalisasi Bahasa Indonesia)",
            "dc_publisher": "MediFinder Semantic Health Data",
            "dc_date": today_iso,
            "dc_type": "Dataset",
            "dc_format": "application/ld+json",
            "dc_identifier": f"urn:medifinder:drug:{drug_id}",
            "dc_language": "id",
            "dc_rights": "Public Domain (OpenFDA) / CC BY-SA 4.0 (Lokalisasi MediFinder)",
        },
        "farmaplus_profile": {
            "drug_category": drug_category,
            "dosage_form": loc["dosage_form"],
            "packaging": "Sesuai kemasan resmi produsen (non-HET Farmaplus)",
            "requires_prescription": req_rx,
        },
        "external_links": ext,
    }
    if sub.get("pharmacologic_classes"):
        record["pharmacologic_classes"] = sub["pharmacologic_classes"]
    if lbl:
        record["fda_label"] = lbl
    if sub.get("faers_safety_profile"):
        record["faers_safety_profile"] = sub["faers_safety_profile"]
    return record


async def run_pipeline(args: argparse.Namespace) -> int:
    env_vals = load_env_file(ENV_PATH)
    base_url = os.environ.get("LLM_BASE_URL") or env_vals.get("LLM_BASE_URL") or ""
    api_key = os.environ.get("LLM_API_KEY") or env_vals.get("LLM_API_KEY") or "local-router"
    model_name = os.environ.get("LLM_MODEL") or env_vals.get("LLM_MODEL") or "deepseek-chat"
    if not base_url:
        print("ERROR: LLM_BASE_URL tidak ditemukan pada .env atau environment.", file=sys.stderr)
        return 1
    if "host.docker.internal" in base_url and not Path("/.dockerenv").exists():
        base_url = base_url.replace("host.docker.internal", "127.0.0.1")

    curated_all = json.loads(DRUGS_JSON.read_text(encoding="utf-8"))
    tier1 = [d for d in curated_all if d.get("catalog_source", "IONI-ID") == "IONI-ID"]
    for d in tier1:
        d["catalog_source"] = "IONI-ID"

    openfda = json.loads(OPENFDA_JSON.read_text(encoding="utf-8")).get("substances", [])
    wd_cache: dict[str, dict[str, str]] = (
        json.loads(WIKIDATA_CACHE_PATH.read_text(encoding="utf-8"))
        if WIKIDATA_CACHE_PATH.exists()
        else {}
    )

    candidates = select_top_candidates(tier1, openfda, limit=max(args.target_new + 60, args.limit or 0))

    CHECKPOINT_PATH.parent.mkdir(parents=True, exist_ok=True)
    completed: dict[str, dict[str, Any]] = {}
    if CHECKPOINT_PATH.exists():
        for line in CHECKPOINT_PATH.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                if obj.get("unii") and obj.get("localized"):
                    completed[obj["unii"].upper()] = obj["localized"]
            except json.JSONDecodeError:
                continue

    goal = args.limit if args.limit else args.target_new
    pending = [s for s in candidates if s["unii"].strip().upper() not in completed]
    already_matched = sum(1 for s in candidates if s["unii"].strip().upper() in completed)
    remaining_needed = max(0, goal - already_matched)

    print(
        f"Tier-1 IONI-ID: {len(tier1)} | Target baru: {goal} | "
        f"Sudah di checkpoint: {already_matched} | Sisa dibutuhkan: {remaining_needed}"
    )
    print(
        f"Endpoint LLM: {base_url} | Model: {model_name} | "
        f"Batch: {args.batch_size} obat/call | Concurrency: {args.concurrency} (thinking=disabled)"
    )

    if remaining_needed > 0 and not args.merge_only:
        client = AsyncOpenAI(api_key=api_key, base_url=base_url, timeout=90.0)
        sem = asyncio.Semaphore(args.concurrency)
        t0 = time.time()
        ok_cnt = 0
        fail_batches = 0

        # Buat daftar batch dari seluruh kandidat pending hingga target tercapai
        need_pool = pending
        batches: list[list[tuple[dict[str, Any], dict[str, str]]]] = []
        for i in range(0, len(need_pool), args.batch_size):
            chunk = need_pool[i : i + args.batch_size]
            batches.append([(sub, wd_cache.get(sub["unii"].strip().upper(), {})) for sub in chunk])

        wave_batches = max(args.concurrency, 3)
        with CHECKPOINT_PATH.open("a", encoding="utf-8") as ckpt_f:
            for b_start in range(0, len(batches), wave_batches):
                total_done = sum(1 for s in candidates if s["unii"].strip().upper() in completed)
                if total_done >= goal:
                    break
                cur_wave = batches[b_start : b_start + wave_batches]
                results = await asyncio.gather(
                    *(localize_batch(sem, client, model_name, bp) for bp in cur_wave)
                )
                stop_balance = False
                for bp, (out_map, err) in zip(cur_wave, results):
                    if err and err.startswith("INSUFFICIENT_BALANCE:"):
                        print(f"  [STOP] Saldo API tidak mencukupi: {err[:180]}", file=sys.stderr)
                        stop_balance = True
                        break
                    if out_map:
                        for u, loc_data in out_map.items():
                            if u not in completed:
                                completed[u] = loc_data
                                ckpt_f.write(
                                    json.dumps({"unii": u, "localized": loc_data}, ensure_ascii=False) + "\n"
                                )
                                ok_cnt += 1
                    else:
                        fail_batches += 1
                        print(f"  [FAIL BATCH] {len(bp)} obat gagal: {(err or '')[:140]}", flush=True)
                ckpt_f.flush()
                if stop_balance:
                    break

                elapsed = time.time() - t0
                total_done = sum(1 for s in candidates if s["unii"].strip().upper() in completed)
                rate = ok_cnt / elapsed if elapsed > 0 else 0
                eta_min = ((max(0, goal - total_done)) / rate / 60.0) if rate > 0 else 0.0
                print(
                    f"  Progres: {total_done}/{goal} obat lokal selesai "
                    f"(sesi ini +{ok_cnt}, gagal-batch {fail_batches}, {elapsed:.0f}s, ETA ~{eta_min:.1f} mnt)",
                    flush=True,
                )
                if args.delay > 0:
                    await asyncio.sleep(args.delay)

    if args.pilot:
        sample_uniis = [s["unii"].strip().upper() for s in candidates[:12] if s["unii"].strip().upper() in completed]
        print(f"\n[PILOT OK] {len(sample_uniis)} sampel ada di checkpoint (belum menulis drugs.json):")
        for u in sample_uniis[-2:]:
            print(f"--- {u} ---")
            print(json.dumps(completed[u], ensure_ascii=False, indent=2)[:850])
        return 0

    used_ids = {d["drug_id"] for d in tier1}
    tier2_records: list[dict[str, Any]] = []
    class_to_top: dict[str, str] = {}
    indication_synonyms_all: dict[str, list[str]] = {}

    for sub in candidates:
        u = sub["unii"].strip().upper()
        if u not in completed:
            continue
        loc = completed[u]
        wd = wd_cache.get(u, {})
        rec = assemble_drug_record(sub, wd, loc, used_ids)
        tier2_records.append(rec)
        class_to_top.setdefault(loc["therapeutic_class"], loc["skos_top_group"])
        for ind_k, syn_v in (loc.get("indication_synonyms") or {}).items():
            cur = indication_synonyms_all.setdefault(ind_k, [])
            for sv in syn_v:
                if sv not in cur:
                    cur.append(sv)
        if len(tier2_records) >= args.target_new:
            break

    merged = tier1 + tier2_records
    DRUGS_JSON.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    SKOS_SYNC_META_PATH.write_text(
        json.dumps(
            {
                "class_to_top": class_to_top,
                "indication_synonyms": indication_synonyms_all,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\nMERGE SUKSES: {len(merged)} total obat Indonesia ({len(tier1)} IONI-ID + {len(tier2_records)} FDA-SPL-ID)")
    print(f"  - Output drugs.json : {DRUGS_JSON}")
    print(f"  - Metadata SKOS     : {SKOS_SYNC_META_PATH} ({len(class_to_top)} kelas terapi, {len(indication_synonyms_all)} peta sinonim)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Batch lokalisasi OpenFDA SPL ke Bahasa Indonesia via router LLM lokal")
    parser.add_argument("--target-new", type=int, default=900, help="Jumlah obat baru FDA-SPL-ID (default 900 -> total 1000)")
    parser.add_argument("--limit", type=int, default=0, help="Batas uji coba (mis. 12 untuk pilot 1 batch)")
    parser.add_argument("--batch-size", type=int, default=3, help="Jumlah obat per panggilan LLM (default 3)")
    parser.add_argument("--concurrency", type=int, default=3, help="Jumlah batch paralel (default 3)")
    parser.add_argument("--delay", type=float, default=0.2, help="Jeda antar gelombang batch (detik)")
    parser.add_argument("--pilot", action="store_true", help="Mode pilot: hanya simpan checkpoint, jangan ubah drugs.json")
    parser.add_argument("--merge-only", action="store_true", help="Hanya gabungkan checkpoint ke drugs.json tanpa panggil LLM")
    args = parser.parse_args()
    return asyncio.run(run_pipeline(args))


if __name__ == "__main__":
    raise SystemExit(main())
