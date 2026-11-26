from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path
from typing import Any

try:
    import pandas as pd
except ImportError:  # pragma: no cover - fallback ke stdlib csv
    pd = None  # type: ignore[assignment]
import xmlschema
from lxml import etree

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from atc_taxonomy import drugbank_atc_parent_levels, is_valid_atc_code

BASE_DIR = Path(__file__).resolve().parents[2]
JSON_PATH = BASE_DIR / "data" / "processed" / "drugs.json"
CSV_PATH = BASE_DIR / "data" / "processed" / "drugs.csv"
XML_PATH = BASE_DIR / "data" / "processed" / "drugs.xml"
DRUGBANK_XML_PATH = BASE_DIR / "data" / "processed" / "drugs_drugbank.xml"
XSD_PATH = BASE_DIR / "data" / "schema" / "drug_catalog.xsd"
DRUGBANK_XSD_PATH = BASE_DIR / "data" / "schema" / "drugbank.xsd"

DRUGBANK_NS = "http://www.drugbank.ca"
DRUGBANK_ID_RE = re.compile(r"^(DB|APRD|BIOD|BTD|EXPT|NUTR)[0-9]{5}$|^DBSALT[0-9]{6}$")
ATC_RELAXED_RE = re.compile(r"^[A-Z][0-9]{2}[A-Z]{1,2}([0-9]{2})?$")
VALID_SEVERITIES = {"Ringan", "Sedang", "Berat", "Kontraindikasi"}

REQUIRED_TOP_FIELDS = {
    "drug_id",
    "generic_name",
    "brand_names",
    "active_ingredients",
    "therapeutic_class",
    "description",
    "indications",
    "dosage",
    "side_effects",
    "interactions",
    "dublin_core",
}

REQUIRED_DOSAGE_FIELDS = {"adult", "pediatric", "max_daily_dose", "administration_route"}
REQUIRED_DC_FIELDS = {"dc_title", "dc_source", "dc_publisher", "dc_date", "dc_language"}


def validate_json_structure(drugs: Any) -> list[dict[str, Any]]:
    """Memvalidasi struktur list obat dan seluruh field wajib pada drugs.json."""
    if not isinstance(drugs, list) or len(drugs) == 0:
        raise ValueError("drugs.json harus berupa array JSON yang tidak kosong.")

    seen_ids: set[str] = set()
    for idx, item in enumerate(drugs):
        if not isinstance(item, dict):
            raise ValueError(f"Elemen indeks {idx} harus berupa objek JSON.")

        missing = REQUIRED_TOP_FIELDS - set(item.keys())
        if missing:
            raise ValueError(f"Obat indeks {idx} kehilangan field wajib: {sorted(missing)}")

        drug_id = str(item["drug_id"]).strip()
        if not drug_id:
            raise ValueError(f"Obat indeks {idx} memiliki drug_id kosong.")
        if drug_id in seen_ids:
            raise ValueError(f"Duplikasi drug_id ditemukan: {drug_id}")
        seen_ids.add(drug_id)

        if not isinstance(item["brand_names"], list) or not item["brand_names"]:
            raise ValueError(f"{drug_id}: brand_names harus berupa list tidak kosong.")

        if not isinstance(item["active_ingredients"], list) or not item["active_ingredients"]:
            raise ValueError(f"{drug_id}: active_ingredients harus berupa list tidak kosong.")
        for ing in item["active_ingredients"]:
            if not isinstance(ing, dict) or not ing.get("name") or not ing.get("strength"):
                raise ValueError(f"{drug_id}: setiap active_ingredient wajib memiliki name dan strength.")

        if not isinstance(item["indications"], list) or not item["indications"]:
            raise ValueError(f"{drug_id}: indications harus berupa list tidak kosong.")

        dosage = item["dosage"]
        if not isinstance(dosage, dict) or (REQUIRED_DOSAGE_FIELDS - set(dosage.keys())):
            raise ValueError(f"{drug_id}: dosage wajib memiliki {sorted(REQUIRED_DOSAGE_FIELDS)}")

        if not isinstance(item["side_effects"], list) or not item["side_effects"]:
            raise ValueError(f"{drug_id}: side_effects harus berupa list tidak kosong.")
        for se in item["side_effects"]:
            if not isinstance(se, dict) or not se.get("effect") or not se.get("frequency"):
                raise ValueError(f"{drug_id}: setiap side_effect wajib memiliki effect dan frequency.")

        if not isinstance(item["interactions"], list):
            raise ValueError(f"{drug_id}: interactions harus berupa list.")
        for inter in item["interactions"]:
            if (
                not isinstance(inter, dict)
                or not inter.get("interacting_drug_or_ingredient")
                or not inter.get("severity")
                or not inter.get("description")
            ):
                raise ValueError(
                    f"{drug_id}: setiap interaction wajib memiliki interacting_drug_or_ingredient, severity, dan description."
                )
            if inter["severity"] not in VALID_SEVERITIES:
                raise ValueError(
                    f"{drug_id}: severity interaksi tidak valid: {inter['severity']!r} (harus {sorted(VALID_SEVERITIES)})"
                )

        dc = item["dublin_core"]
        if not isinstance(dc, dict) or (REQUIRED_DC_FIELDS - set(dc.keys())):
            raise ValueError(f"{drug_id}: dublin_core wajib memiliki {sorted(REQUIRED_DC_FIELDS)}")

        ext = item.get("external_links")
        if ext:
            if ext.get("atc_code") and not ATC_RELAXED_RE.match(str(ext["atc_code"]).strip().upper()):
                raise ValueError(f"{drug_id}: kode ATC tidak valid: {ext.get('atc_code')!r}")
            if ext.get("drugbank_id") and not DRUGBANK_ID_RE.match(str(ext["drugbank_id"]).strip()):
                raise ValueError(f"{drug_id}: DrugBank ID tidak valid: {ext.get('drugbank_id')!r}")

    return drugs


def export_to_csv(drugs: list[dict[str, Any]], csv_path: Path) -> None:
    """Mengonversi dataset obat terkurasi ke format CSV UTF-8 menggunakan pandas."""
    rows = []
    for item in drugs:
        ingredients_str = "; ".join(
            f"{ing['name']} ({ing['strength']})" for ing in item["active_ingredients"]
        )
        side_effects_str = "; ".join(
            f"{se['effect']} [{se['frequency']}]" for se in item["side_effects"]
        )
        interactions_str = "; ".join(
            f"{inter['interacting_drug_or_ingredient']} [{inter['severity']}]"
            for inter in item["interactions"]
        )
        pc = item.get("pharmacologic_classes") or {}
        fa = item.get("faers_safety_profile") or {}
        rows.append(
            {
                "drug_id": item["drug_id"],
                "generic_name": item["generic_name"],
                "catalog_source": item.get("catalog_source", "IONI-ID"),
                "brand_names": "; ".join(item["brand_names"]),
                "active_ingredients": ingredients_str,
                "therapeutic_class": item["therapeutic_class"],
                "description": item["description"],
                "mechanism_of_action_id": item.get("mechanism_of_action_id", ""),
                "indications": "; ".join(item["indications"]),
                "dosage_adult": item["dosage"]["adult"],
                "dosage_pediatric": item["dosage"]["pediatric"],
                "dosage_max_daily": item["dosage"]["max_daily_dose"],
                "administration_route": item["dosage"]["administration_route"],
                "side_effects": side_effects_str,
                "interactions": interactions_str,
                "food_interactions": "; ".join(item.get("food_interactions", [])),
                "dc_title": item["dublin_core"]["dc_title"],
                "dc_source": item["dublin_core"]["dc_source"],
                "dc_publisher": item["dublin_core"]["dc_publisher"],
                "dc_date": item["dublin_core"]["dc_date"],
                "dc_language": item["dublin_core"]["dc_language"],
                "drug_category": item.get("farmaplus_profile", {}).get("drug_category", ""),
                "dosage_form": item.get("farmaplus_profile", {}).get("dosage_form", ""),
                "packaging": item.get("farmaplus_profile", {}).get("packaging", ""),
                "het_price_idr": item.get("farmaplus_profile", {}).get("het_price_idr", ""),
                "requires_prescription": item.get("farmaplus_profile", {}).get("requires_prescription", ""),
                "dbpedia_uri": item.get("external_links", {}).get("dbpedia_uri", ""),
                "drugbank_id": item.get("external_links", {}).get("drugbank_id", ""),
                "atc_code": item.get("external_links", {}).get("atc_code", ""),
                "cas_number": item.get("external_links", {}).get("cas_number", ""),
                "unii": item.get("external_links", {}).get("unii", ""),
                "rxcui": item.get("external_links", {}).get("rxcui", ""),
                "fda_epc": "; ".join(pc.get("epc", [])),
                "fda_moa": "; ".join(pc.get("moa", [])),
                "faers_primary_reports": fa.get("primary_suspect_reports", ""),
                "empirical_safety_score": fa.get("empirical_safety_score", ""),
            }
        )

    csv_path.parent.mkdir(parents=True, exist_ok=True)
    if pd is not None:
        df = pd.DataFrame(rows)
        df.to_csv(csv_path, index=False, encoding="utf-8")
    else:
        fieldnames = list(rows[0].keys()) if rows else []
        with csv_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)


def export_to_xml(drugs: list[dict[str, Any]], xml_path: Path) -> None:
    """Mengonversi dataset obat terkurasi ke XML MediFinder v2 (selaras XSD DrugBank & OpenFDA)."""
    root = etree.Element("drug_catalog", total=str(len(drugs)), schema_version="2.0")

    for item in drugs:
        drug_el = etree.SubElement(root, "drug")
        etree.SubElement(drug_el, "drug_id").text = item["drug_id"]
        etree.SubElement(drug_el, "generic_name").text = item["generic_name"]
        if item.get("catalog_source"):
            etree.SubElement(drug_el, "catalog_source").text = str(item["catalog_source"])

        brands_el = etree.SubElement(drug_el, "brand_names")
        for brand in item["brand_names"]:
            etree.SubElement(brands_el, "brand_name").text = brand

        ings_el = etree.SubElement(drug_el, "active_ingredients")
        for ing in item["active_ingredients"]:
            ing_el = etree.SubElement(ings_el, "ingredient")
            etree.SubElement(ing_el, "name").text = ing["name"]
            etree.SubElement(ing_el, "strength").text = ing["strength"]

        etree.SubElement(drug_el, "therapeutic_class").text = item["therapeutic_class"]
        etree.SubElement(drug_el, "description").text = item["description"]
        if item.get("mechanism_of_action_id"):
            etree.SubElement(drug_el, "mechanism_of_action_id").text = item["mechanism_of_action_id"]

        inds_el = etree.SubElement(drug_el, "indications")
        for ind in item["indications"]:
            etree.SubElement(inds_el, "indication").text = ind

        dosage_el = etree.SubElement(drug_el, "dosage")
        etree.SubElement(dosage_el, "adult").text = item["dosage"]["adult"]
        etree.SubElement(dosage_el, "pediatric").text = item["dosage"]["pediatric"]
        etree.SubElement(dosage_el, "max_daily_dose").text = item["dosage"]["max_daily_dose"]
        etree.SubElement(dosage_el, "administration_route").text = item["dosage"]["administration_route"]

        ses_el = etree.SubElement(drug_el, "side_effects")
        for se in item["side_effects"]:
            se_el = etree.SubElement(ses_el, "side_effect")
            etree.SubElement(se_el, "effect").text = se["effect"]
            etree.SubElement(se_el, "frequency").text = se["frequency"]

        inters_el = etree.SubElement(drug_el, "interactions")
        for inter in item["interactions"]:
            inter_el = etree.SubElement(inters_el, "interaction")
            etree.SubElement(inter_el, "interacting_drug_or_ingredient").text = inter[
                "interacting_drug_or_ingredient"
            ]
            etree.SubElement(inter_el, "severity").text = inter["severity"]
            etree.SubElement(inter_el, "description").text = inter["description"]

        food_inters = item.get("food_interactions") or []
        if food_inters:
            fi_el = etree.SubElement(drug_el, "food_interactions")
            for fi in food_inters:
                etree.SubElement(fi_el, "food_interaction").text = fi

        dc_el = etree.SubElement(drug_el, "dublin_core")
        dc_meta = item["dublin_core"]
        etree.SubElement(dc_el, "dc_title").text = dc_meta["dc_title"]
        if dc_meta.get("dc_creator"):
            etree.SubElement(dc_el, "dc_creator").text = dc_meta["dc_creator"]
        if dc_meta.get("dc_subject"):
            etree.SubElement(dc_el, "dc_subject").text = dc_meta["dc_subject"]
        if dc_meta.get("dc_description"):
            etree.SubElement(dc_el, "dc_description").text = dc_meta["dc_description"]
        etree.SubElement(dc_el, "dc_source").text = dc_meta["dc_source"]
        etree.SubElement(dc_el, "dc_publisher").text = dc_meta["dc_publisher"]
        etree.SubElement(dc_el, "dc_date").text = dc_meta["dc_date"]
        if dc_meta.get("dc_type"):
            etree.SubElement(dc_el, "dc_type").text = dc_meta["dc_type"]
        if dc_meta.get("dc_format"):
            etree.SubElement(dc_el, "dc_format").text = dc_meta["dc_format"]
        if dc_meta.get("dc_identifier"):
            etree.SubElement(dc_el, "dc_identifier").text = dc_meta["dc_identifier"]
        etree.SubElement(dc_el, "dc_language").text = dc_meta["dc_language"]
        if dc_meta.get("dc_rights"):
            etree.SubElement(dc_el, "dc_rights").text = dc_meta["dc_rights"]

        fp = item.get("farmaplus_profile")
        if fp:
            fp_el = etree.SubElement(drug_el, "farmaplus_profile")
            etree.SubElement(fp_el, "drug_category").text = str(fp["drug_category"])
            etree.SubElement(fp_el, "dosage_form").text = str(fp["dosage_form"])
            etree.SubElement(fp_el, "packaging").text = str(fp["packaging"])
            if fp.get("het_price_idr") is not None:
                etree.SubElement(fp_el, "het_price_idr").text = str(int(fp["het_price_idr"]))
            etree.SubElement(fp_el, "requires_prescription").text = (
                "true" if fp["requires_prescription"] else "false"
            )

        ext = item.get("external_links")
        if ext and any(ext.values()):
            ext_el = etree.SubElement(drug_el, "external_links")
            for ext_key in (
                "dbpedia_uri",
                "drugbank_id",
                "drugbank_url",
                "atc_code",
                "cas_number",
                "unii",
                "rxcui",
                "bioavailability",
                "elimination_half_life",
            ):
                val = ext.get(ext_key)
                if val is not None and str(val).strip():
                    etree.SubElement(ext_el, ext_key).text = str(val).strip()

            atc_code_val = str(ext.get("atc_code") or "").strip().upper()
            if is_valid_atc_code(atc_code_val):
                atc_parents = drugbank_atc_parent_levels(atc_code_val)
                if len(atc_parents) == 4:
                    atc_list_el = etree.SubElement(drug_el, "atc_codes")
                    atc_el = etree.SubElement(atc_list_el, "atc_code", code=atc_code_val)
                    for parent in atc_parents:
                        lvl_el = etree.SubElement(atc_el, "level", code=parent["code"])
                        lvl_el.text = parent["label"]

        pc = item.get("pharmacologic_classes")
        if pc and any(pc.get(k) for k in ("epc", "moa", "pe", "cs")):
            pc_el = etree.SubElement(drug_el, "pharmacologic_classes")
            for k in ("epc", "moa", "pe", "cs"):
                for val in pc.get(k, []):
                    etree.SubElement(pc_el, k).text = str(val)

        lbl = item.get("fda_label")
        if lbl and any(lbl.get(k) for k in ("spl_set_id", "mechanism_of_action", "contraindications", "label_interactions")):
            lbl_el = etree.SubElement(drug_el, "fda_label")
            for tag in (
                "spl_set_id",
                "fda_label_url",
                "mechanism_of_action",
                "clinical_pharmacology",
                "contraindications",
                "warnings",
                "drug_interactions_summary",
            ):
                if lbl.get(tag):
                    etree.SubElement(lbl_el, tag).text = str(lbl[tag])
            li_list = lbl.get("label_interactions") or []
            if li_list:
                li_wrap = etree.SubElement(lbl_el, "label_interactions")
                for li in li_list:
                    li_el = etree.SubElement(li_wrap, "label_interaction")
                    etree.SubElement(li_el, "interacting_substance").text = str(li["interacting_substance"])
                    if li.get("interacting_unii"):
                        etree.SubElement(li_el, "interacting_unii").text = str(li["interacting_unii"])
                    etree.SubElement(li_el, "severity").text = str(li["severity"])
                    etree.SubElement(li_el, "description").text = str(li["description"])

        fa = item.get("faers_safety_profile")
        if fa:
            fa_el = etree.SubElement(drug_el, "faers_safety_profile")
            etree.SubElement(fa_el, "source").text = str(fa.get("source", "OpenFDA FAERS"))
            if fa.get("meddra_version"):
                etree.SubElement(fa_el, "meddra_version").text = str(fa["meddra_version"])
            etree.SubElement(fa_el, "primary_suspect_reports").text = str(
                int(fa.get("primary_suspect_reports", 0))
            )
            etree.SubElement(fa_el, "serious_reports").text = str(int(fa.get("serious_reports", 0)))
            etree.SubElement(fa_el, "death_reports").text = str(int(fa.get("death_reports", 0)))
            etree.SubElement(fa_el, "hospitalization_reports").text = str(
                int(fa.get("hospitalization_reports", 0))
            )
            etree.SubElement(fa_el, "life_threatening_reports").text = str(
                int(fa.get("life_threatening_reports", 0))
            )
            etree.SubElement(fa_el, "any_role_reports").text = str(int(fa.get("any_role_reports", 0)))
            if fa.get("empirical_safety_score") is not None:
                etree.SubElement(fa_el, "empirical_safety_score").text = str(fa["empirical_safety_score"])
            rxns = fa.get("top_reactions") or []
            if rxns:
                rxns_el = etree.SubElement(fa_el, "top_reactions")
                for r in rxns:
                    r_el = etree.SubElement(rxns_el, "reaction")
                    etree.SubElement(r_el, "effect").text = str(r["effect"])
                    if r.get("meddra_code"):
                        etree.SubElement(r_el, "meddra_code").text = str(r["meddra_code"])
                    if r.get("wikidata_uri"):
                        etree.SubElement(r_el, "wikidata_uri").text = str(r["wikidata_uri"])
                    etree.SubElement(r_el, "report_count").text = str(int(r["report_count"]))
                    etree.SubElement(r_el, "serious_count").text = str(int(r["serious_count"]))
            poly = fa.get("polypharmacy_risk_pairs") or []
            if poly:
                poly_el = etree.SubElement(fa_el, "polypharmacy_risk_pairs")
                for pp in poly:
                    item_el = etree.SubElement(poly_el, "polypharmacy_pair")
                    etree.SubElement(item_el, "interacting_substance").text = str(
                        pp["interacting_substance"]
                    )
                    if pp.get("interacting_unii"):
                        etree.SubElement(item_el, "interacting_unii").text = str(pp["interacting_unii"])
                    etree.SubElement(item_el, "role_pattern").text = str(pp.get("role_pattern", "Suspect+Concomitant"))
                    etree.SubElement(item_el, "co_report_count").text = str(int(pp["co_report_count"]))
                    etree.SubElement(item_el, "serious_count").text = str(int(pp["serious_count"]))
                    etree.SubElement(item_el, "death_count").text = str(int(pp.get("death_count", 0)))
                    etree.SubElement(item_el, "hospitalization_count").text = str(
                        int(pp.get("hospitalization_count", 0))
                    )

    xml_path.parent.mkdir(parents=True, exist_ok=True)
    tree = etree.ElementTree(root)
    tree.write(str(xml_path), xml_declaration=True, encoding="UTF-8", pretty_print=True)


def export_to_drugbank_xml(drugs: list[dict[str, Any]], xml_path: Path) -> None:
    """Mengekspor katalog MediFinder ke format XML resmi DrugBank (targetNamespace http://www.drugbank.ca)."""
    nsmap = {None: DRUGBANK_NS}

    def db_el(parent: etree._Element, tag: str, text: str | None = None, **attrs: str) -> etree._Element:
        el = etree.SubElement(parent, f"{{{DRUGBANK_NS}}}{tag}", **attrs)
        if text is not None:
            el.text = text
        return el

    # Bangun peta nama -> DrugBank ID untuk mengisi <drug-interactions> yang valid secara XSD
    name_to_dbid: dict[str, str] = {}
    for item in drugs:
        dbid = (item.get("external_links") or {}).get("drugbank_id", "")
        if DRUGBANK_ID_RE.match(dbid):
            name_to_dbid[item["generic_name"].lower()] = dbid
            for ing in item.get("active_ingredients", []):
                name_to_dbid.setdefault(ing["name"].lower(), dbid)
    # Tambahkan ID DrugBank standar untuk zat interaksi eksternal populer
    name_to_dbid.update(
        {
            "warfarin": "DB00682",
            "etanol (alkohol)": "DB00898",
            "clopidogrel": "DB00758",
            "simvastatin": "DB00641",
            "atorvastatin": "DB01076",
            "aspirin": "DB00945",
            "allopurinol": "DB00437",
            "metotreksat": "DB00563",
            "ketoconazole": "DB01026",
            "sucralfate": "DB00364",
            "kafein": "DB00201",
            "aluminium hidroksida (antasida)": "DB06723",
            "digoxin": "DB00390",
            "lithium": "DB01356",
            "phenytoin": "DB00252",
            "rifampicin": "DB01045",
            "rifampin": "DB01045",
            "propranolol": "DB00571",
            "theophylline": "DB00277",
            "nitroglycerin": "DB00727",
            "clarithromycin": "DB01211",
            "cyclosporine": "DB00091",
            "probenecid": "DB01032",
            "salbutamol": "DB01001",
            "dexamethasone": "DB01234",
            "methylprednisolone": "DB00959",
            "spironolactone": "DB00421",
            "loperamide": "DB00836",
            "famotidine": "DB00927",
            "metronidazole": "DB00916",
            "acyclovir": "DB00787",
            "acetylcysteine": "DB06151",
        }
    )

    export_date = drugs[0]["dublin_core"]["dc_date"]
    root = etree.Element(
        f"{{{DRUGBANK_NS}}}drugbank",
        nsmap=nsmap,
        version="5.1",
        attrib={"exported-on": export_date},
    )

    exported_db_count = 0
    for item in drugs:
        ext = item.get("external_links") or {}
        fp = item.get("farmaplus_profile") or {}
        pc = item.get("pharmacologic_classes") or {}
        dc = item["dublin_core"]
        dbid = str(ext.get("drugbank_id") or "").strip()
        if not DRUGBANK_ID_RE.match(dbid):
            continue
        exported_db_count += 1
        date_val = dc["dc_date"]

        drug_node = db_el(root, "drug", type="small molecule", created=date_val, updated=date_val)
        db_el(drug_node, "drugbank-id", dbid, primary="true")
        db_el(drug_node, "name", item["generic_name"])
        db_el(drug_node, "description", item["description"])
        db_el(drug_node, "cas-number", ext.get("cas_number", ""))
        db_el(drug_node, "unii", ext.get("unii", ""))

        groups = db_el(drug_node, "groups")
        db_el(groups, "group", "approved")

        refs = db_el(drug_node, "general-references")
        db_el(refs, "articles")
        db_el(refs, "textbooks")
        links = db_el(refs, "links")
        if ext.get("drugbank_url"):
            lnk = db_el(links, "link")
            db_el(lnk, "title", f"DrugBank Monograph - {item['generic_name']}")
            db_el(lnk, "url", ext["drugbank_url"])
        db_el(refs, "attachments")

        db_el(drug_node, "synthesis-reference", dc["dc_source"])
        db_el(drug_node, "indication", "; ".join(item["indications"]))
        db_el(drug_node, "pharmacodynamics", item["therapeutic_class"])
        moa_text = item.get("mechanism_of_action_id") or "; ".join(pc.get("moa", [])) or item["description"]
        db_el(drug_node, "mechanism-of-action", moa_text)
        db_el(
            drug_node,
            "toxicity",
            "; ".join(f"{se['effect']} ({se['frequency']})" for se in item["side_effects"]),
        )
        db_el(drug_node, "metabolism", "")
        db_el(drug_node, "absorption", ext.get("bioavailability", ""))
        db_el(drug_node, "half-life", ext.get("elimination_half_life", ""))
        db_el(drug_node, "protein-binding", "")
        db_el(drug_node, "route-of-elimination", "")
        db_el(drug_node, "volume-of-distribution", "")
        db_el(drug_node, "clearance", "")

        db_el(drug_node, "salts")

        syns = db_el(drug_node, "synonyms")
        for b in item["brand_names"]:
            db_el(syns, "synonym", b, language="Indonesian", coder="IONI-BPOM")

        # <products> dibiarkan kosong karena product-country-type pada drugbank.xsd membatasi enum ke US/Canada/EU;
        # merek dagang lokal Indonesia ditempatkan pada <international-brands> dan <mixtures>.
        db_el(drug_node, "products")

        intl = db_el(drug_node, "international-brands")
        for b in item["brand_names"]:
            ib = db_el(intl, "international-brand")
            db_el(ib, "name", b)
            db_el(ib, "company", "Farmaplus Kemenkes RI")

        mixtures = db_el(drug_node, "mixtures")
        mix = db_el(mixtures, "mixture")
        db_el(mix, "name", item["generic_name"])
        db_el(
            mix,
            "ingredients",
            " + ".join(f"{i['name']} {i['strength']}" for i in item["active_ingredients"]),
        )

        db_el(drug_node, "packagers")
        db_el(drug_node, "manufacturers")

        prices = db_el(drug_node, "prices")
        if fp.get("het_price_idr") is not None:
            pr = db_el(prices, "price")
            db_el(pr, "description", f"{item['generic_name']} ({fp.get('packaging', 'Kemasan')})")
            db_el(pr, "cost", str(fp["het_price_idr"]), currency="IDR")
            db_el(pr, "unit", fp.get("dosage_form", "Unit"))

        cats = db_el(drug_node, "categories")
        cat_labels = [item["therapeutic_class"]] + pc.get("epc", []) + pc.get("pe", []) + pc.get("cs", [])
        for clabel in dict.fromkeys(cat_labels):
            c_el = db_el(cats, "category")
            db_el(c_el, "category", clabel)
            db_el(c_el, "mesh-id", "")

        db_el(drug_node, "affected-organisms")

        dosages = db_el(drug_node, "dosages")
        d_el = db_el(dosages, "dosage")
        db_el(d_el, "form", fp.get("dosage_form", "Oral"))
        db_el(d_el, "route", item["dosage"]["administration_route"])
        db_el(
            d_el,
            "strength",
            ", ".join(f"{i['name']} {i['strength']}" for i in item["active_ingredients"]),
        )

        atc_codes_el = db_el(drug_node, "atc-codes")
        atc_code = str(ext.get("atc_code") or "").strip().upper()
        if is_valid_atc_code(atc_code):
            atc_parents = drugbank_atc_parent_levels(atc_code)
            if len(atc_parents) == 4:
                ac_el = db_el(atc_codes_el, "atc-code", code=atc_code)
                for parent in atc_parents:
                    db_el(ac_el, "level", parent["label"], code=parent["code"])

        db_el(drug_node, "ahfs-codes")
        db_el(drug_node, "pdb-entries")
        fda_lbl_url = (item.get("fda_label") or {}).get("fda_label_url")
        if fda_lbl_url:
            db_el(drug_node, "fda-label", str(fda_lbl_url))
        db_el(drug_node, "patents")

        food_el = db_el(drug_node, "food-interactions")
        for fi in item.get("food_interactions", []):
            db_el(food_el, "food-interaction", fi)

        di_list = db_el(drug_node, "drug-interactions")
        for inter in item.get("interactions", []):
            target_name = inter["interacting_drug_or_ingredient"]
            target_dbid = name_to_dbid.get(target_name.lower())
            if target_dbid and DRUGBANK_ID_RE.match(target_dbid):
                di = db_el(di_list, "drug-interaction")
                db_el(di, "drugbank-id", target_dbid)
                db_el(di, "name", target_name)
                db_el(di, "description", f"[{inter['severity']}] {inter['description']}")

        db_el(drug_node, "experimental-properties")

        ext_ids = db_el(drug_node, "external-identifiers")
        if ext.get("rxcui"):
            eid = db_el(ext_ids, "external-identifier")
            db_el(eid, "resource", "RxCUI")
            db_el(eid, "identifier", str(ext["rxcui"]))
        if ext.get("dbpedia_uri"):
            eid = db_el(ext_ids, "external-identifier")
            db_el(eid, "resource", "Wikipedia")
            db_el(eid, "identifier", ext["dbpedia_uri"].rsplit("/", 1)[-1])

        db_el(drug_node, "external-links")
        db_el(drug_node, "pathways")
        db_el(drug_node, "reactions")
        db_el(drug_node, "snp-effects")
        db_el(drug_node, "snp-adverse-drug-reactions")
        db_el(drug_node, "targets")
        db_el(drug_node, "enzymes")
        db_el(drug_node, "carriers")
        db_el(drug_node, "transporters")

    xml_path.parent.mkdir(parents=True, exist_ok=True)
    tree = etree.ElementTree(root)
    tree.write(str(xml_path), xml_declaration=True, encoding="UTF-8", pretty_print=True)


def validate_xml_with_xsd(xml_path: Path, xsd_path: Path) -> None:
    """Memvalidasi file XML terhadap skema XSD menggunakan xmlschema."""
    schema = xmlschema.XMLSchema(str(xsd_path))
    schema.validate(str(xml_path))


def main() -> int:
    if not JSON_PATH.exists():
        print(f"ERROR: File dataset tidak ditemukan di {JSON_PATH}", file=sys.stderr)
        return 1
    if not XSD_PATH.exists():
        print(f"ERROR: File skema XSD tidak ditemukan di {XSD_PATH}", file=sys.stderr)
        return 1

    with JSON_PATH.open("r", encoding="utf-8") as f:
        raw_data = json.load(f)

    drugs = validate_json_structure(raw_data)
    export_to_csv(drugs, CSV_PATH)
    export_to_xml(drugs, XML_PATH)
    validate_xml_with_xsd(XML_PATH, XSD_PATH)

    drugbank_status = "Skipped (drugbank.xsd tidak ditemukan)"
    if DRUGBANK_XSD_PATH.exists():
        export_to_drugbank_xml(drugs, DRUGBANK_XML_PATH)
        validate_xml_with_xsd(DRUGBANK_XML_PATH, DRUGBANK_XSD_PATH)
        drugbank_status = f"{DRUGBANK_XSD_PATH} (Valid)"

    from collections import Counter

    src_counts = Counter(d.get("catalog_source", "IONI-ID") for d in drugs)
    moa_cnt = sum(1 for d in drugs if d.get("mechanism_of_action_id"))
    atc_cnt = sum(1 for d in drugs if (d.get("external_links") or {}).get("atc_code"))
    db_cnt = sum(
        1
        for d in drugs
        if DRUGBANK_ID_RE.match(str((d.get("external_links") or {}).get("drugbank_id") or ""))
    )

    print(f"VALIDASI SUKSES: {len(drugs)} obat divalidasi.")
    print(f"  - Sumber Katalog : {dict(src_counts)}")
    print(f"  - Cakupan Field  : MoA-ID={moa_cnt}/{len(drugs)}, ATC={atc_cnt}/{len(drugs)}, DrugBankID={db_cnt}/{len(drugs)}")
    print(f"  - CSV            : {CSV_PATH}")
    print(f"  - XML Katalog    : {XML_PATH} -> {XSD_PATH} (Valid)")
    print(f"  - XML DrugBank   : {DRUGBANK_XML_PATH} ({db_cnt} obat ber-DrugBank ID) -> {drugbank_status}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
