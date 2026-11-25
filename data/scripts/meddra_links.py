from __future__ import annotations

from urllib.parse import quote

# Pemetaan istilah MedDRA Preferred Term (PT) populer -> kode MedDRA, Wikidata URI, & sinonim Bahasa Indonesia
MEDDRA_LINK_MAP: dict[str, dict[str, str]] = {
    "nausea": {
        "meddra_code": "10028813",
        "wikidata_uri": "http://www.wikidata.org/entity/Q186889",
        "id_label": "Mual",
    },
    "vomiting": {
        "meddra_code": "10047700",
        "wikidata_uri": "http://www.wikidata.org/entity/Q127076",
        "id_label": "Muntah",
    },
    "headache": {
        "meddra_code": "10019211",
        "wikidata_uri": "http://www.wikidata.org/entity/Q86",
        "id_label": "Sakit Kepala",
    },
    "dizziness": {
        "meddra_code": "10013573",
        "wikidata_uri": "http://www.wikidata.org/entity/Q135907",
        "id_label": "Pusing",
    },
    "insomnia": {
        "meddra_code": "10022437",
        "wikidata_uri": "http://www.wikidata.org/entity/Q176741",
        "id_label": "Susah Tidur (Insomnia)",
    },
    "somnolence": {
        "meddra_code": "10041349",
        "wikidata_uri": "http://www.wikidata.org/entity/Q1137326",
        "id_label": "Mengantuk (Somnolen)",
    },
    "fatigue": {
        "meddra_code": "10016256",
        "wikidata_uri": "http://www.wikidata.org/entity/Q9690",
        "id_label": "Kelelahan",
    },
    "asthenia": {
        "meddra_code": "10003549",
        "wikidata_uri": "http://www.wikidata.org/entity/Q649598",
        "id_label": "Lemas (Astenia)",
    },
    "diarrhoea": {
        "meddra_code": "10012735",
        "wikidata_uri": "http://www.wikidata.org/entity/Q40878",
        "id_label": "Diare",
    },
    "constipation": {
        "meddra_code": "10010774",
        "wikidata_uri": "http://www.wikidata.org/entity/Q178436",
        "id_label": "Sembelit (Konstipasi)",
    },
    "abdominal pain": {
        "meddra_code": "10000081",
        "wikidata_uri": "http://www.wikidata.org/entity/Q183425",
        "id_label": "Nyeri Perut",
    },
    "abdominal pain upper": {
        "meddra_code": "10000087",
        "wikidata_uri": "http://www.wikidata.org/entity/Q183425",
        "id_label": "Nyeri Ulu Hati",
    },
    "dyspepsia": {
        "meddra_code": "10013946",
        "wikidata_uri": "http://www.wikidata.org/entity/Q191529",
        "id_label": "Sakit Maag (Dispepsia)",
    },
    "rash": {
        "meddra_code": "10037844",
        "wikidata_uri": "http://www.wikidata.org/entity/Q653197",
        "id_label": "Ruam Kulit",
    },
    "pruritus": {
        "meddra_code": "10037087",
        "wikidata_uri": "http://www.wikidata.org/entity/Q199602",
        "id_label": "Gatal (Pruritus)",
    },
    "urticaria": {
        "meddra_code": "10046735",
        "wikidata_uri": "http://www.wikidata.org/entity/Q187440",
        "id_label": "Biduran (Urtikaria)",
    },
    "dyspnoea": {
        "meddra_code": "10013968",
        "wikidata_uri": "http://www.wikidata.org/entity/Q188008",
        "id_label": "Sesak Napas (Dispnea)",
    },
    "cough": {
        "meddra_code": "10011224",
        "wikidata_uri": "http://www.wikidata.org/entity/Q35805",
        "id_label": "Batuk",
    },
    "pyrexia": {
        "meddra_code": "10037660",
        "wikidata_uri": "http://www.wikidata.org/entity/Q38933",
        "id_label": "Demam (Pireksia)",
    },
    "hypertension": {
        "meddra_code": "10020772",
        "wikidata_uri": "http://www.wikidata.org/entity/Q41861",
        "id_label": "Tekanan Darah Tinggi (Hipertensi)",
    },
    "hypotension": {
        "meddra_code": "10021097",
        "wikidata_uri": "http://www.wikidata.org/entity/Q205545",
        "id_label": "Tekanan Darah Rendah (Hipotensi)",
    },
    "bradycardia": {
        "meddra_code": "10006093",
        "wikidata_uri": "http://www.wikidata.org/entity/Q201725",
        "id_label": "Denyut Jantung Lambat (Bradikardia)",
    },
    "tachycardia": {
        "meddra_code": "10043071",
        "wikidata_uri": "http://www.wikidata.org/entity/Q192900",
        "id_label": "Jantung Berdebar Cepat (Takikardia)",
    },
    "hypoglycaemia": {
        "meddra_code": "10020993",
        "wikidata_uri": "http://www.wikidata.org/entity/Q202758",
        "id_label": "Gula Darah Rendah (Hipoglikemia)",
    },
    "hyperkalaemia": {
        "meddra_code": "10020646",
        "wikidata_uri": "http://www.wikidata.org/entity/Q851162",
        "id_label": "Kalium Tinggi (Hiperkalemia)",
    },
    "hypokalaemia": {
        "meddra_code": "10021015",
        "wikidata_uri": "http://www.wikidata.org/entity/Q851153",
        "id_label": "Kalium Rendah (Hipokalemia)",
    },
    "acute kidney injury": {
        "meddra_code": "10069339",
        "wikidata_uri": "http://www.wikidata.org/entity/Q424197",
        "id_label": "Gangguan Ginjal Akut",
    },
    "renal failure": {
        "meddra_code": "10038435",
        "wikidata_uri": "http://www.wikidata.org/entity/Q476921",
        "id_label": "Gagal Ginjal",
    },
    "hepatotoxicity": {
        "meddra_code": "10019851",
        "wikidata_uri": "http://www.wikidata.org/entity/Q1410467",
        "id_label": "Kerusakan Hati (Hepatotoksisitas)",
    },
    "drug-induced liver injury": {
        "meddra_code": "10072268",
        "wikidata_uri": "http://www.wikidata.org/entity/Q1410467",
        "id_label": "Cedera Hati Akibat Obat",
    },
    "lactic acidosis": {
        "meddra_code": "10023676",
        "wikidata_uri": "http://www.wikidata.org/entity/Q1800150",
        "id_label": "Asidosis Laktat",
    },
    "gastrointestinal haemorrhage": {
        "meddra_code": "10017955",
        "wikidata_uri": "http://www.wikidata.org/entity/Q1495661",
        "id_label": "Perdarahan Saluran Cerna",
    },
    "anaphylactic reaction": {
        "meddra_code": "10002198",
        "wikidata_uri": "http://www.wikidata.org/entity/Q168800",
        "id_label": "Reaksi Alergi Berat (Anafilaksis)",
    },
    "hypersensitivity": {
        "meddra_code": "10020751",
        "wikidata_uri": "http://www.wikidata.org/entity/Q688164",
        "id_label": "Reaksi Alergi (Hipersensitivitas)",
    },
    "arthralgia": {
        "meddra_code": "10003239",
        "wikidata_uri": "http://www.wikidata.org/entity/Q683498",
        "id_label": "Nyeri Sendi (Artralgia)",
    },
    "myalgia": {
        "meddra_code": "10028411",
        "wikidata_uri": "http://www.wikidata.org/entity/Q474959",
        "id_label": "Nyeri Otot (Mialgia)",
    },
    "pain": {
        "meddra_code": "10033371",
        "wikidata_uri": "http://www.wikidata.org/entity/Q81938",
        "id_label": "Nyeri",
    },
    "oedema peripheral": {
        "meddra_code": "10030124",
        "wikidata_uri": "http://www.wikidata.org/entity/Q152234",
        "id_label": "Bengkak Kaki/Tangan (Edema Perifer)",
    },
    "anxiety": {
        "meddra_code": "10002855",
        "wikidata_uri": "http://www.wikidata.org/entity/Q154430",
        "id_label": "Kecemasan",
    },
    "depression": {
        "meddra_code": "10012378",
        "wikidata_uri": "http://www.wikidata.org/entity/Q42844",
        "id_label": "Depresi",
    },
    "confusional state": {
        "meddra_code": "10010305",
        "wikidata_uri": "http://www.wikidata.org/entity/Q1132993",
        "id_label": "Kebingungan",
    },
    "tremor": {
        "meddra_code": "10044565",
        "wikidata_uri": "http://www.wikidata.org/entity/Q191846",
        "id_label": "Gemetar (Tremor)",
    },
    "seizure": {
        "meddra_code": "10039906",
        "wikidata_uri": "http://www.wikidata.org/entity/Q852376",
        "id_label": "Kejang",
    },
    "syncope": {
        "meddra_code": "10042772",
        "wikidata_uri": "http://www.wikidata.org/entity/Q180007",
        "id_label": "Pingsan (Sinkop)",
    },
    "fall": {
        "meddra_code": "10016173",
        "wikidata_uri": "http://www.wikidata.org/entity/Q111352",
        "id_label": "Risiko Jatuh",
    },
    "pneumonia": {
        "meddra_code": "10035664",
        "wikidata_uri": "http://www.wikidata.org/entity/Q12192",
        "id_label": "Infeksi Paru (Pneumonia)",
    },
    "anaemia": {
        "meddra_code": "10002034",
        "wikidata_uri": "http://www.wikidata.org/entity/Q5445",
        "id_label": "Kurang Darah (Anemia)",
    },
    "thrombocytopenia": {
        "meddra_code": "10043554",
        "wikidata_uri": "http://www.wikidata.org/entity/Q585285",
        "id_label": "Trombosit Rendah (Trombositopenia)",
    },
    "neutropenia": {
        "meddra_code": "10029354",
        "wikidata_uri": "http://www.wikidata.org/entity/Q1435822",
        "id_label": "Neutrofil Rendah (Neutropenia)",
    },
    "alopecia": {
        "meddra_code": "10001760",
        "wikidata_uri": "http://www.wikidata.org/entity/Q2697787",
        "id_label": "Rambut Rontok (Alopesia)",
    },
    "malaise": {
        "meddra_code": "10025482",
        "wikidata_uri": "http://www.wikidata.org/entity/Q1458247",
        "id_label": "Badan Tidak Enak (Malaise)",
    },
    "overdose": {
        "meddra_code": "10033295",
        "wikidata_uri": "http://www.wikidata.org/entity/Q597489",
        "id_label": "Overdosis",
    },
}


def get_meddra_metadata(pt_term: str) -> dict[str, str]:
    """Mengembalikan tautan ontologi standar (BioPortal MedDRA / Wikidata) dan label ID untuk MedDRA PT."""
    clean = pt_term.strip()
    entry = MEDDRA_LINK_MAP.get(clean.lower())
    if entry:
        return {
            "meddra_code": entry["meddra_code"],
            "meddra_uri": f"http://purl.bioontology.org/ontology/MEDDRA/{entry['meddra_code']}",
            "wikidata_uri": entry["wikidata_uri"],
            "id_label": entry["id_label"],
        }
    return {
        "meddra_code": "",
        "meddra_uri": f"https://bioportal.bioontology.org/search?q={quote(clean)}&ontologies=MEDDRA",
        "wikidata_uri": "",
        "id_label": "",
    }
