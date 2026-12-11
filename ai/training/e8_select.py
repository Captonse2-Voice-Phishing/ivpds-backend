"""Bước E8: chọn NLP Model tiếng Anh CHỈ dựa trên tập chọn model (không dùng tập test đóng băng), rồi ghi quyết định.

Chạy sau training/run_e8_en.sh:  python -m training.e8_select
Đọc training/reports/<tên>/metrics.json (đã chấm bằng app.nlp.TextClassifier trên "selection" và các tập validation),
xếp hạng theo macro F1 trên tập chọn model (hòa thì theo macro F1 của validation_en), ghi
training/reports/e8-en-selection.json. File này phải có TRƯỚC khi chấm tập test (training/run_e8_en_tests.sh).
"""

import json
import sys
import time

from training.common import REPORTS

CANDIDATES = ("baseline-en-all", "baseline-en-native", "baseline-en-translated", "distilroberta-en-all",
              "distilroberta-en-native", "distilroberta-en-translated", "roberta-en-all", "deberta-en-all")
# Model phục vụ phải là Transformer (README: NLP Model dùng Hugging Face Transformers); baseline chỉ để so sánh.
DEPLOYABLE_PREFIXES = ("distilroberta", "roberta", "deberta")


def main() -> int:
    table = []
    for name in CANDIDATES:
        path = REPORTS / name / "metrics.json"
        if not path.is_file():
            continue
        report = json.loads(path.read_text(encoding="utf-8"))
        if report.get("includes_frozen_tests"):
            raise SystemExit(f"{name}: report already includes frozen tests; selection must come first")
        selection, validation = report["results"]["selection"]["all"], report["results"]["validation_en"]["all"]
        table.append({"name": name, "selection_macro_f1": selection["macro_f1"],
                      "selection_fp": selection["false_positives"], "selection_fn": selection["false_negatives"],
                      "validation_en_macro_f1": validation["macro_f1"],
                      "tune_en_robocall_real_recall": report["results"]["tune_en_robocall_real"]["all"]["phishing"]["recall"],
                      "selection_by_length": {bucket: {"fp": m["false_positives"], "fn": m["false_negatives"],
                                                       "samples": m["samples"]}
                                              for bucket, m in report["results"]["selection"]["by_length"].items()}})
    table.sort(key=lambda row: (row["selection_macro_f1"] or 0, row["validation_en_macro_f1"] or 0), reverse=True)
    chosen = next(row["name"] for row in table if row["name"].startswith(DEPLOYABLE_PREFIXES))
    decision = {"decided_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "rule": "highest macro F1 on the English selection set "
                "(validation_en_context + real NORMAL calls of validation_en + validation_en_robocall + up to 3 calls per "
                "campaign of tune_en_robocall_real); ties by validation_en macro F1; must be a Transformer",
                "frozen_tests_seen_before_decision": False, "chosen": chosen, "ranking": table}
    (REPORTS / "e8-en-selection.json").write_text(json.dumps(decision, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for row in table:
        print(f"{row['name']:30} selection macroF1={row['selection_macro_f1']} FP={row['selection_fp']} FN={row['selection_fn']} "
              f"validation_en macroF1={row['validation_en_macro_f1']} robocall_real R={row['tune_en_robocall_real_recall']}")
    print("chosen:", chosen)
    return 0


if __name__ == "__main__":
    sys.exit(main())
