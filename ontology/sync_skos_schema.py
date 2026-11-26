from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

from rdflib import Graph, Namespace
from rdflib.namespace import SKOS

BASE_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = BASE_DIR / "data" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from localize_1000_drugs import SKOS_TOP_GROUPS, infer_skos_top_group_from_atc

SCHEMA_PATH = BASE_DIR / "ontology" / "obat_schema.owl"
DRUGS_JSON = BASE_DIR / "data" / "processed" / "drugs.json"
SKOS_META_JSON = BASE_DIR / "data" / "staging" / "localized_skos_metadata.json"

DATA = Namespace("http://medifinder.org/resource/obat/")

BEGIN_MARKER = "# === BEGIN AUTO-SYNCED SKOS V4 ==="
END_MARKER = "# === END AUTO-SYNCED SKOS V4 ==="


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "item"


def escape_ttl_str(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", " ")
        .replace("\r", " ")
        .strip()
    )


def main() -> int:
    raw_schema = SCHEMA_PATH.read_text(encoding="utf-8")
    # Hapus blok auto-sync sebelumnya agar benar-benar idempoten
    if BEGIN_MARKER in raw_schema and END_MARKER in raw_schema:
        pre = raw_schema.split(BEGIN_MARKER, 1)[0].rstrip()
        post = raw_schema.split(END_MARKER, 1)[1].lstrip()
        base_schema = (pre + ("\n\n" + post if post else "")).rstrip() + "\n"
    else:
        base_schema = raw_schema.rstrip() + "\n"

    g = Graph()
    g.parse(data=base_schema, format="turtle")

    drugs: list[dict[str, Any]] = json.loads(DRUGS_JSON.read_text(encoding="utf-8"))
    meta: dict[str, Any] = (
        json.loads(SKOS_META_JSON.read_text(encoding="utf-8"))
        if SKOS_META_JSON.exists()
        else {}
    )
    class_to_top: dict[str, str] = meta.get("class_to_top") or {}
    ind_syns: dict[str, list[str]] = meta.get("indication_synonyms") or {}

    # 1. Kumpulkan semua KelasTerapi yang belum punya skos:broader pada base_schema
    new_classes: dict[str, tuple[str, str]] = {}  # slug -> (label, top_group_id)
    for d in drugs:
        tclass = (d.get("therapeutic_class") or "").strip()
        if not tclass:
            continue
        c_slug = slugify(tclass)
        c_uri = DATA[f"kelas_{c_slug}"]
        if list(g.objects(c_uri, SKOS.broader)):
            continue
        if c_slug not in new_classes:
            top_grp = class_to_top.get(tclass, "")
            if top_grp not in SKOS_TOP_GROUPS:
                atc = (d.get("external_links") or {}).get("atc_code", "")
                epc = (d.get("pharmacologic_classes") or {}).get("epc") or []
                top_grp = infer_skos_top_group_from_atc(atc, epc)
            new_classes[c_slug] = (tclass, top_grp)

    # 2. Kumpulkan semua Penyakit yang belum punya skos:altLabel pada base_schema
    new_diseases: dict[str, tuple[str, list[str]]] = {}  # slug -> (label, alt_labels)
    for d in drugs:
        for ind in d.get("indications") or []:
            ind_clean = str(ind).strip()
            if not ind_clean:
                continue
            p_slug = slugify(ind_clean)
            p_uri = DATA[f"penyakit_{p_slug}"]
            if list(g.objects(p_uri, SKOS.altLabel)):
                continue
            alts = new_diseases.setdefault(p_slug, (ind_clean, []))[1]
            for s in ind_syns.get(ind_clean, []):
                s_clean = str(s).strip()
                if s_clean and s_clean not in alts:
                    alts.append(s_clean)
            if not alts:
                # Fallback deterministik: istilah terstandardisasi / versi ringkas sebagai altLabel
                words = [w for w in re.split(r"[\s,/()]+", ind_clean) if len(w) >= 3]
                fallback_alt = " ".join(words[:3]) if len(words) > 3 else ind_clean
                alts.append(fallback_alt)

    lines: list[str] = [
        "",
        BEGIN_MARKER,
        f"# Disinkronkan otomatis oleh ontology/sync_skos_schema.py ({len(new_classes)} kelas terapi, {len(new_diseases)} penyakit baru)",
        "",
    ]

    for c_slug, (c_label, top_grp) in sorted(new_classes.items()):
        esc = escape_ttl_str(c_label)
        lines.append(
            f"data:kelas_{c_slug}\n"
            f"    a obat:KelasTerapi, skos:Concept ;\n"
            f"    skos:inScheme data:SkemaTaksonomiMediFinder ;\n"
            f"    skos:broader data:{top_grp} ;\n"
            f'    rdfs:label "{esc}"@id ;\n'
            f'    skos:prefLabel "{esc}"@id .\n'
            f"data:{top_grp} skos:narrower data:kelas_{c_slug} .\n"
        )

    for p_slug, (p_label, alts) in sorted(new_diseases.items()):
        esc_lbl = escape_ttl_str(p_label)
        alt_literals = ", ".join(f'"{escape_ttl_str(a)}"@id' for a in alts[:5])
        lines.append(
            f"data:penyakit_{p_slug}\n"
            f"    a obat:Penyakit, skos:Concept ;\n"
            f"    skos:inScheme data:SkemaTaksonomiMediFinder ;\n"
            f'    rdfs:label "{esc_lbl}"@id ;\n'
            f'    skos:prefLabel "{esc_lbl}"@id ;\n'
            f"    skos:altLabel {alt_literals} .\n"
        )

    lines.append(END_MARKER)
    updated_schema = base_schema + "\n".join(lines) + "\n"

    # Verifikasi parse Turtle sebelum menulis ke disk
    check_g = Graph()
    check_g.parse(data=updated_schema, format="turtle")
    SCHEMA_PATH.write_text(updated_schema, encoding="utf-8")

    print(
        f"SYNC SKOS SUKSES: +{len(new_classes)} KelasTerapi ber-hierarki, "
        f"+{len(new_diseases)} Penyakit ber-altLabel -> total {len(check_g)} triples di {SCHEMA_PATH.name}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
