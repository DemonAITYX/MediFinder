from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd
import xmlschema
from lxml import etree

BASE_DIR = Path(__file__).resolve().parents[2]
JSON_PATH = BASE_DIR / "data" / "processed" / "drugs.json"
CSV_PATH = BASE_DIR / "data" / "processed" / "drugs.csv"
XML_PATH = BASE_DIR / "data" / "processed" / "drugs.xml"
XSD_PATH = BASE_DIR / "data" / "schema" / "drug_catalog.xsd"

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

        dc = item["dublin_core"]
        if not isinstance(dc, dict) or (REQUIRED_DC_FIELDS - set(dc.keys())):
            raise ValueError(f"{drug_id}: dublin_core wajib memiliki {sorted(REQUIRED_DC_FIELDS)}")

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
        rows.append(
            {
                "drug_id": item["drug_id"],
                "generic_name": item["generic_name"],
                "brand_names": "; ".join(item["brand_names"]),
                "active_ingredients": ingredients_str,
                "therapeutic_class": item["therapeutic_class"],
                "description": item["description"],
                "indications": "; ".join(item["indications"]),
                "dosage_adult": item["dosage"]["adult"],
                "dosage_pediatric": item["dosage"]["pediatric"],
                "dosage_max_daily": item["dosage"]["max_daily_dose"],
                "administration_route": item["dosage"]["administration_route"],
                "side_effects": side_effects_str,
                "interactions": interactions_str,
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
            }
        )

    df = pd.DataFrame(rows)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(csv_path, index=False, encoding="utf-8")


def export_to_xml(drugs: list[dict[str, Any]], xml_path: Path) -> None:
    """Mengonversi dataset obat terkurasi ke format XML menggunakan lxml."""
    root = etree.Element("drug_catalog", total=str(len(drugs)))

    for item in drugs:
        drug_el = etree.SubElement(root, "drug")
        etree.SubElement(drug_el, "drug_id").text = item["drug_id"]
        etree.SubElement(drug_el, "generic_name").text = item["generic_name"]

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

        dc_el = etree.SubElement(drug_el, "dublin_core")
        etree.SubElement(dc_el, "dc_title").text = item["dublin_core"]["dc_title"]
        etree.SubElement(dc_el, "dc_source").text = item["dublin_core"]["dc_source"]
        etree.SubElement(dc_el, "dc_publisher").text = item["dublin_core"]["dc_publisher"]
        etree.SubElement(dc_el, "dc_date").text = item["dublin_core"]["dc_date"]
        etree.SubElement(dc_el, "dc_language").text = item["dublin_core"]["dc_language"]

        fp = item.get("farmaplus_profile")
        if fp:
            fp_el = etree.SubElement(drug_el, "farmaplus_profile")
            etree.SubElement(fp_el, "drug_category").text = str(fp["drug_category"])
            etree.SubElement(fp_el, "dosage_form").text = str(fp["dosage_form"])
            etree.SubElement(fp_el, "packaging").text = str(fp["packaging"])
            etree.SubElement(fp_el, "het_price_idr").text = str(fp["het_price_idr"])
            etree.SubElement(fp_el, "requires_prescription").text = (
                "true" if fp["requires_prescription"] else "false"
            )

        ext = item.get("external_links")
        if ext:
            ext_el = etree.SubElement(drug_el, "external_links")
            etree.SubElement(ext_el, "dbpedia_uri").text = str(ext["dbpedia_uri"])
            etree.SubElement(ext_el, "drugbank_id").text = str(ext["drugbank_id"])
            etree.SubElement(ext_el, "drugbank_url").text = str(ext["drugbank_url"])
            etree.SubElement(ext_el, "atc_code").text = str(ext["atc_code"])
            etree.SubElement(ext_el, "cas_number").text = str(ext["cas_number"])
            etree.SubElement(ext_el, "bioavailability").text = str(ext["bioavailability"])
            etree.SubElement(ext_el, "elimination_half_life").text = str(ext["elimination_half_life"])

    xml_path.parent.mkdir(parents=True, exist_ok=True)
    tree = etree.ElementTree(root)
    tree.write(
        str(xml_path),
        xml_declaration=True,
        encoding="UTF-8",
        pretty_print=True,
    )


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

    print(f"VALIDASI SUKSES: {len(drugs)} obat divalidasi.")
    print(f"  - CSV : {CSV_PATH}")
    print(f"  - XML : {XML_PATH}")
    print(f"  - XSD : {XSD_PATH} (Valid)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
