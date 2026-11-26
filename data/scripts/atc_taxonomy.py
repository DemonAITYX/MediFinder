from __future__ import annotations

import re

ATC_CODE_REGEX = re.compile(r"^[A-Z][0-9]{2}[A-Z]{2}[0-9]{2}$")

# Referensi label standar WHO ATC Level 1-4 (digunakan oleh XSD DrugBank & SKOS Ontology v2)
ATC_LABELS: dict[str, str] = {
    # Level 1 (Anatomical Main Group)
    "A": "Alimentary tract and metabolism",
    "B": "Blood and blood forming organs",
    "C": "Cardiovascular system",
    "D": "Dermatologicals",
    "G": "Genito-urinary system and sex hormones",
    "H": "Systemic hormonal preparations, excl. sex hormones and insulins",
    "J": "Antiinfectives for systemic use",
    "L": "Antineoplastic and immunomodulating agents",
    "M": "Musculo-skeletal system",
    "N": "Nervous system",
    "P": "Antiparasitic products, insecticides and repellents",
    "R": "Respiratory system",
    "S": "Sensory organs",
    "V": "Various",
    # Level 2 (Therapeutic Subgroup)
    "A02": "Drugs for acid related disorders",
    "A03": "Drugs for functional gastrointestinal disorders",
    "A04": "Antiemetics and antinauseants",
    "A07": "Antidiarrheals, intestinal antiinflammatory/antiinfective agents",
    "A10": "Drugs used in diabetes",
    "B01": "Antithrombotic agents",
    "C01": "Cardiac therapy",
    "C02": "Antihypertensives",
    "C03": "Diuretics",
    "C07": "Beta blocking agents",
    "C08": "Calcium channel blockers",
    "C09": "Agents acting on the renin-angiotensin system",
    "C10": "Lipid modifying agents",
    "D07": "Corticosteroids, dermatological preparations",
    "H02": "Corticosteroids for systemic use",
    "J01": "Antibacterials for systemic use",
    "J02": "Antimycotics for systemic use",
    "J05": "Antivirals for systemic use",
    "L01": "Antineoplastic agents",
    "L04": "Immunosuppressants",
    "M01": "Antiinflammatory and antirheumatic products",
    "M04": "Antigout preparations",
    "N02": "Analgesics",
    "N03": "Antiepileptics",
    "N05": "Psycholeptics",
    "N06": "Psychoanaleptics",
    "P01": "Antiprotozoals",
    "R03": "Drugs for obstructive airway diseases",
    "R05": "Cough and cold preparations",
    "R06": "Antihistamines for systemic use",
    # Level 3 (Pharmacological Subgroup)
    "A02A": "Antacids",
    "A02B": "Drugs for peptic ulcer and gastro-oesophageal reflux disease (GORD)",
    "A04A": "Antiemetics and antinauseants",
    "A07D": "Antipropulsives",
    "A10B": "Blood glucose lowering drugs, excl. insulins",
    "B01A": "Antithrombotic agents",
    "C03C": "High-ceiling diuretics",
    "C03D": "Aldosterone antagonists and other potassium-sparing agents",
    "C07A": "Beta blocking agents",
    "C08C": "Selective calcium channel blockers with mainly vascular effects",
    "C09A": "ACE inhibitors, plain",
    "C09C": "Angiotensin II receptor blockers (ARBs), plain",
    "C10A": "Lipid modifying agents, plain",
    "H02A": "Corticosteroids for systemic use, plain",
    "J01C": "Beta-lactam antibacterials, penicillins",
    "J01D": "Other beta-lactam antibacterials",
    "J01F": "Macrolides, lincosamides and streptogramins",
    "J01M": "Quinolone antibacterials",
    "J01X": "Other antibacterials",
    "J02A": "Antimycotics for systemic use",
    "J05A": "Direct acting antivirals",
    "M01A": "Antiinflammatory and antirheumatic products, non-steroids",
    "M04A": "Antigout preparations",
    "N02B": "Other analgesics and antipyretics",
    "N03A": "Antiepileptics",
    "P01A": "Agents against amoebiasis and other protozoal diseases",
    "R03A": "Adrenergics, inhalants",
    "R03C": "Adrenergics for systemic use",
    "R05C": "Expectorants, excl. combinations with cough suppressants",
    "R06A": "Antihistamines for systemic use",
    # Level 4 (Chemical Subgroup)
    "A02AD": "Combinations and complexes of aluminium, calcium and magnesium compounds",
    "A02BA": "H2-receptor antagonists",
    "A02BC": "Proton pump inhibitors",
    "A04AA": "Serotonin (5HT3) antagonists",
    "A07DA": "Antipropulsives",
    "A10BA": "Biguanides",
    "A10BB": "Sulfonylureas",
    "A10BH": "Dipeptidyl peptidase 4 (DPP-4) inhibitors",
    "B01AA": "Vitamin K antagonists",
    "B01AC": "Platelet aggregation inhibitors excl. heparin",
    "C03CA": "Sulfonamides, plain",
    "C03DA": "Aldosterone antagonists",
    "C07AB": "Beta blocking agents, selective",
    "C08CA": "Dihydropyridine derivatives",
    "C09AA": "ACE inhibitors, plain",
    "C09CA": "Angiotensin II receptor blockers (ARBs), plain",
    "C10AA": "HMG CoA reductase inhibitors",
    "H02AB": "Glucocorticoids",
    "J01CA": "Penicillins with extended spectrum",
    "J01CR": "Combinations of penicillins, incl. beta-lactamase inhibitors",
    "J01DB": "First-generation cephalosporins",
    "J01FA": "Macrolides",
    "J01MA": "Fluoroquinolones",
    "J01XD": "Imidazole derivatives",
    "J02AB": "Imidazole derivatives",
    "J02AC": "Triazole and tetrazole derivatives",
    "J05AB": "Nucleosides and nucleotides excl. reverse transcriptase inhibitors",
    "M01AB": "Acetic acid derivatives and related substances",
    "M01AE": "Propionic acid derivatives",
    "M01AG": "Fenamates",
    "M04AA": "Preparations inhibiting uric acid production",
    "N02BE": "Anilides",
    "N03AX": "Other antiepileptics",
    "P01AB": "Nitroimidazole derivatives",
    "R03AC": "Selective beta-2-adrenoreceptor agonists",
    "R03CC": "Selective beta-2-adrenoreceptor agonists",
    "R05CB": "Mucolytics",
    "R06AB": "Substituted alkylamines",
    "R06AE": "Piperazine derivatives",
    "R06AX": "Other antihistamines for systemic use",
}


def is_valid_atc_code(code: str | None) -> bool:
    if not code:
        return False
    return bool(ATC_CODE_REGEX.match(code.strip().upper()))


def decompose_atc_hierarchy(atc_code: str) -> list[dict[str, str | int]]:
    """Memecah kode ATC 7-karakter menjadi 5 level hierarki WHO (Level 1..5).

    Mengembalikan urutan dari Level 1 (terluas) hingga Level 5 (zat kimia spesifik).
    """
    code = atc_code.strip().upper()
    if not is_valid_atc_code(code):
        return []

    prefixes = [
        (1, code[:1]),
        (2, code[:3]),
        (3, code[:4]),
        (4, code[:5]),
        (5, code),
    ]
    levels: list[dict[str, str | int]] = []
    for level_num, prefix in prefixes:
        label = ATC_LABELS.get(prefix, f"ATC Level {level_num} ({prefix})")
        levels.append({"level": level_num, "code": prefix, "label": label})
    return levels


def drugbank_atc_parent_levels(atc_code: str) -> list[dict[str, str]]:
    """Mengembalikan tepat 4 parent level ATC (Level 4 -> 1) sesuai format drugbank.xsd."""
    levels = decompose_atc_hierarchy(atc_code)
    if len(levels) != 5:
        return []
    # Di DrugBank XML, <atc-code code="N02BE01"> berisi 4 elemen <level> dari spesifik (L4) ke luas (L1)
    parents = [lvl for lvl in levels if int(lvl["level"]) < 5]
    parents.sort(key=lambda x: -int(x["level"]))
    return [{"code": str(p["code"]), "label": str(p["label"])} for p in parents]
