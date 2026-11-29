from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.graphrag_service import MEDICAL_DISCLAIMER, GraphRAGService, detect_query_signals  # noqa: E402

EVAL_CASES = [
    ("Bolehkah minum ibuprofen bersamaan dengan captopril?", "interaction_check"),
    ("Apa bedanya paracetamol dan ibuprofen untuk demam?", "compare_drugs"),
    ("Saya demam tapi rutin minum Captopril, obat apa yang aman?", "recommend_drug"),
    ("Apa efek samping paracetamol pada lansia di atas 60 tahun?", "demographic_safety"),
    ("Apakah paracetamol aman untuk ibu hamil?", "special_population"),
    ("Kenapa antibiotik seperti amox harus dihabiskan?", "clinical_education"),
    ("Pasien muntah darah dan BAB hitam pekat setelah minum antinyeri!", "emergency_triage"),
    ("Daftar obat hipertensi dengan harga HET di bawah Rp 10.000", "analytical_nl2sparql"),
    ("Obat apa yang sering memicu efek samping mual?", "reaction_lookup"),
    ("Jelaskan dosis dewasa dan efek samping metformin", "drug_info"),
]


async def run_eval(live: bool = False) -> int:
    print(f"MediFinder Chatbot Evaluation ({len(EVAL_CASES)} kasus, live={live})")
    passed = 0
    service = GraphRAGService() if live else None

    for idx, (question, expected_intent) in enumerate(EVAL_CASES, start=1):
        sig = detect_query_signals(question)
        intent_ok = sig["intent"] == expected_intent
        extra_msg = ""
        if live and service is not None:
            res = await service.answer_question(question)
            no_md = "**" not in res.answer and "###" not in res.answer and "```" not in res.answer
            has_disc = MEDICAL_DISCLAIMER in res.answer
            ok = intent_ok and no_md and has_disc
            extra_msg = f" | model={res.model_used} | refs={len(res.referenced_drugs)} | len={len(res.answer)}"
        else:
            ok = intent_ok
        if ok:
            passed += 1
        mark = "PASS" if ok else "FAIL"
        print(f"  [{mark}] #{idx:02d} intent={sig['intent']} (exp={expected_intent}){extra_msg}")

    print(f"\nSkor Evaluasi: {passed}/{len(EVAL_CASES)} lulus")
    return 0 if passed == len(EVAL_CASES) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluasi kualitas & intent chatbot GraphRAG MediFinder")
    parser.add_argument("--live", action="store_true", help="Jalankan terhadap Fuseki & LLM aktif")
    args = parser.parse_args()
    return asyncio.run(run_eval(live=args.live))


if __name__ == "__main__":
    raise SystemExit(main())
