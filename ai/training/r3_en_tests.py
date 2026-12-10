"""R5 của docs/PLAN_EN_R3.md: chấm tập test đóng băng MỘT lần cho model hiện tại và r3.

Tập: 3 tập test cũ (MANIFEST_en_test.json) + test_en_callfriend (MANIFEST_en_test_r3.json). Hash được kiểm trước khi chấm.
Mỗi dòng: xác suất NLP của từng model, dấu hiệu Rule Engine tiếng Anh (EnglishRuleEngine, không phụ thuộc model), rồi
Risk Engine với tham số CŨ (config_for("en")). "Phát hiện" / "báo nhầm" = mức rủi ro từ MEDIUM trở lên.

Ghi chú (PLAN_EN_R3 R5): user CHƯA chốt chọn A/B trước khi chấm, nên kết quả ở đây có thể được dùng để chọn model và
không còn là ước lượng độc lập hoàn toàn.

Chạy (từ thư mục ``ai``, trong ivpds/train:dev với --gpus all):
    python -m training.r3_en_tests --models distilroberta-en-all distilroberta-en-all-r3
"""

import argparse
import hashlib
import json
import sys

import torch

from app.nlp import TextClassifier
from app.rules_en import EnglishRuleEngine
from training.common import DATA, LANGUAGES, MODELS, REPORTS, check_frozen, evaluate, load
from training.twoway_en_tests import risk_summary

NEW_TEST = "test_en_callfriend"


def check_new_test() -> None:
    manifest = json.loads((DATA / "MANIFEST_en_test_r3.json").read_text(encoding="utf-8"))["files"]
    actual = hashlib.sha256((DATA / f"{NEW_TEST}.jsonl").read_bytes()).hexdigest()
    if actual != manifest[f"{NEW_TEST}.jsonl"]["sha256"]:
        raise SystemExit(f"{NEW_TEST}.jsonl does not match MANIFEST_en_test_r3.json")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", nargs="+", required=True)
    args = parser.parse_args()
    tests = (*LANGUAGES["en"]["tests"], NEW_TEST)
    for split in LANGUAGES["en"]["tests"]:
        check_frozen(split)
    check_new_test()
    device = "cuda" if torch.cuda.is_available() else "cpu"
    engine = EnglishRuleEngine()
    data = {split: load(split) for split in tests}
    signals = {split: [{"id": row["id"], "label": row["label"], "source": row["source"],
                        "words": len(row["text_plain"].split()),
                        "indicators": [[m.code.value, m.severity.value] for m in engine.analyze(row["text_plain"])]}
                       for row in rows] for split, rows in data.items()}
    report = {"plan": "docs/PLAN_EN_R3.md R5", "ruleset_version": engine.version, "evaluated_on": device,
              "note": "user had NOT fixed the A/B choice before this run; test results may influence selection",
              "results": {}}
    for name in args.models:
        classifier = TextClassifier(MODELS / name, device=device)
        report["results"][name] = {}
        for split, rows in data.items():
            probability = {row["id"]: classifier.predict(row["text_plain"]).phishing_probability for row in rows}
            nlp = evaluate(rows, [probability[row["id"]] for row in rows], classifier.config["threshold"])
            risk = risk_summary(signals[split], probability)
            entry = {"nlp": {"all": nlp["all"], "by_source": nlp["by_source"]}, "risk": risk}
            if split == NEW_TEST:
                flagged_calls = {row["cluster"] for row in rows if probability[row["id"]] >= classifier.config["threshold"]}
                entry["nlp_calls_with_false_positive"] = {"calls": len({row["cluster"] for row in rows}),
                                                          "flagged": len(flagged_calls)}
            report["results"][name][split] = entry
        del classifier
        if device == "cuda":
            torch.cuda.empty_cache()
    (REPORTS / "r3-en-tests.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for split in tests:
        print(f"=== {split}")
        for name in args.models:
            entry = report["results"][name][split]
            s = entry["nlp"]["all"]
            print(f"  {name:26} NLP P={s['phishing']['precision']} R={s['phishing']['recall']} F1={s['phishing']['f1']} "
                  f"FP={s['false_positives']} FN={s['false_negatives']} | RISK {entry['risk']['all']}")
            for source, value in entry["risk"]["by_source"].items():
                nlp_source = entry["nlp"]["by_source"][source]
                print(f"      {source:28} NLP R={nlp_source['phishing']['recall']} FP={nlp_source['false_positives']} "
                      f"| RISK {value}")
            if "nlp_calls_with_false_positive" in entry:
                print("      calls with >=1 NLP false positive:", entry["nlp_calls_with_false_positive"])
    print("R3-R5-DONE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
