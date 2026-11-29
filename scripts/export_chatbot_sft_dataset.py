from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = BASE_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.chatbot_prompts import MEDICAL_DISCLAIMER, build_pharmacist_system_prompt  # noqa: E402

DRUGS_JSON = BASE_DIR / "data" / "processed" / "drugs.json"
KNOWLEDGE_JSON = BASE_DIR / "backend" / "app" / "data" / "clinical_knowledge.json"
DEFAULT_OUT = BASE_DIR / "runtime" / "chatbot_sft_dataset.jsonl"


def build_sft_examples(drugs: list[dict[str, Any]], knowledge: dict[str, Any], limit: int = 400) -> list[dict[str, Any]]:
    examples: list[dict[str, Any]] = []

    # 1. Contoh edukasi farmasi klinis dari clinical_knowledge.json
    sys_edu = build_pharmacist_system_prompt("clinical_education", has_clinical_notes=True)
    for topic in knowledge.get("clinical_topics") or []:
        title = topic.get("title", "")
        summary = topic.get("summary_id", "")
        if not title or not summary:
            continue
        examples.append(
            {
                "messages": [
                    {"role": "system", "content": sys_edu},
                    {"role": "user", "content": f"Jelaskan secara praktis tentang {title.lower()}."},
                    {"role": "assistant", "content": f"{summary}\n\n{MEDICAL_DISCLAIMER}"},
                ]
            }
        )

    # 2. Contoh triase red-flag
    sys_rf = build_pharmacist_system_prompt("emergency_triage", has_clinical_notes=True)
    for rf in knowledge.get("red_flags") or []:
        examples.append(
            {
                "messages": [
                    {"role": "system", "content": sys_rf},
                    {"role": "user", "content": f"Pasien mengalami tanda bahaya {rf.get('title', '').lower()}, apa yang harus dilakukan?"},
                    {"role": "assistant", "content": f"{rf.get('guidance_id', '')}\n\n{MEDICAL_DISCLAIMER}"},
                ]
            }
        )

    # 3. Contoh dialog informasi obat + interaksi klinis dari Knowledge Graph
    sys_info = build_pharmacist_system_prompt("drug_info")
    sys_inter = build_pharmacist_system_prompt("interaction_check")
    for d in drugs[:limit]:
        name = d["generic_name"]
        inds = ", ".join((d.get("indications") or [])[:3])
        dose = (d.get("dosage") or {}).get("adult", "-")
        max_d = (d.get("dosage") or {}).get("max_daily_dose", "-")
        moa = d.get("mechanism_of_action_id") or d.get("description") or ""
        ses = ", ".join(f"{se['effect']} ({se['frequency']})" for se in (d.get("side_effects") or [])[:3])
        rx = "Wajib Resep Dokter" if (d.get("farmaplus_profile") or {}).get("requires_prescription") else "Obat Bebas / sesuai aturan pakai"

        ans_info = (
            f"{name} digunakan untuk membantu mengatasi {inds}. {moa}\n\n"
            f"Pada orang dewasa, dosis lazimnya adalah {dose} dengan batas harian {max_d} ({rx}). "
            f"Efek samping yang perlu diperhatikan antara lain {ses}.\n\n{MEDICAL_DISCLAIMER}"
        )
        examples.append(
            {
                "messages": [
                    {"role": "system", "content": sys_info},
                    {"role": "user", "content": f"Untuk apa obat {name} dan berapa dosis dewasanya?"},
                    {"role": "assistant", "content": ans_info},
                ]
            }
        )

        inters = d.get("interactions") or []
        if inters:
            inter = inters[0]
            other = inter["interacting_drug_or_ingredient"]
            sev = inter["severity"]
            desc = inter["description"]
            status_txt = (
                f"Menggunakan {name} bersamaan dengan {other} tidak dianjurkan tanpa pemantauan ketat karena berpotensi menimbulkan interaksi tingkat {sev.lower()}."
                if sev in ("Berat", "Kontraindikasi", "Sedang")
                else f"Kombinasi {name} dan {other} memiliki catatan interaksi ringan."
            )
            examples.append(
                {
                    "messages": [
                        {"role": "system", "content": sys_inter},
                        {"role": "user", "content": f"Bolehkah minum {name} bersamaan dengan {other}?"},
                        {"role": "assistant", "content": f"{status_txt} {desc}\n\n{MEDICAL_DISCLAIMER}"},
                    ]
                }
            )
    return examples


def main() -> int:
    parser = argparse.ArgumentParser(description="Ekspor dataset SFT chatbot MediFinder (format OpenAI JSONL)")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--limit", type=int, default=400)
    args = parser.parse_args()

    drugs = json.loads(DRUGS_JSON.read_text(encoding="utf-8")) if DRUGS_JSON.exists() else []
    knowledge = json.loads(KNOWLEDGE_JSON.read_text(encoding="utf-8")) if KNOWLEDGE_JSON.exists() else {}
    examples = build_sft_examples(drugs, knowledge, limit=args.limit)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as f:
        for ex in examples:
            f.write(json.dumps(ex, ensure_ascii=False) + "\n")
    print(f"SFT DATASET BERHASIL DIEKSPOR: {len(examples)} dialog -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
