"""T6 của docs/PLAN_EN_TWOWAY_DATA.md: chấm tập test tiếng Anh đóng băng MỘT lần, chỉ để biết thêm.

Chạy sau training/twoway_en_check.py (quyết định đã ghi trong training/reports/twoway-en-selection.json). Kết quả ở đây
KHÔNG được dùng để đổi quyết định chọn model. Chạy (từ thư mục ``ai``, trong ivpds/train:dev với --gpus all):

    python -m training.twoway_en_tests --new distilroberta-en-all-r2

Với model hiện tại, xác suất NLP lấy từ ``data/risk/signals_en.jsonl`` (đã ghi ở E9). Với model mới, chấm lại bằng
``TextClassifier`` rồi đưa qua Risk Engine với tham số CŨ (``config_for("en")``), dùng nguyên các dấu hiệu Rule Engine đã
ghi (luật không phụ thuộc model). Ghi ``training/reports/twoway-en-tests.json``.
"""

import argparse
import json
import sys
from pathlib import Path

import torch

from app.nlp import TextClassifier
from app.risk import assess, config_for
from app.rules import Indicator, IndicatorMatch, Severity
from training.common import LANGUAGES, MODELS, REPORTS, check_frozen, evaluate, load

SIGNALS = Path("data/risk/signals_en.jsonl")


def risk_summary(rows: list[dict], probability: dict[str, float]) -> dict:
    """Recall và báo nhầm của Risk Engine (MEDIUM trở lên = phát hiện), tổng và theo nguồn."""
    config = config_for("en")
    flagged = {}
    for row in rows:
        matches = [IndicatorMatch(Indicator(code), Severity(severity), [], []) for code, severity in row["indicators"]]
        flagged[row["id"]] = assess(matches, probability[row["id"]], words=row["words"], config=config).risk_level.value != "LOW"

    def count(subset: list[dict]) -> dict:
        scam = [row for row in subset if row["label"] == 1]
        normal = [row for row in subset if row["label"] == 0]
        return {"scam_total": len(scam), "scam_detected": sum(flagged[row["id"]] for row in scam),
                "normal_total": len(normal), "normal_flagged": sum(flagged[row["id"]] for row in normal)}

    return {"all": count(rows), "by_source": {source: count([row for row in rows if row["source"] == source])
                                              for source in sorted({row["source"] for row in rows})},
            "risk_engine_version": config.version}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--new", required=True)
    args = parser.parse_args()
    selection = json.loads((REPORTS / "twoway-en-selection.json").read_text(encoding="utf-8"))
    tests = LANGUAGES["en"]["tests"]
    for split in tests:
        check_frozen(split)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    classifier = TextClassifier(MODELS / args.new, device=device)
    signals = [json.loads(line) for line in SIGNALS.read_text(encoding="utf-8").splitlines() if line.strip()]
    report = {"plan": "docs/PLAN_EN_TWOWAY_DATA.md T6", "decision_before_tests": selection["decision"],
              "note": "informational only; does not change the T5 decision", "model": args.new, "evaluated_on": device,
              "nlp": {}, "risk": {}}
    for split in tests:
        rows = load(split)
        probabilities = {row["id"]: classifier.predict(row["text_plain"]).phishing_probability for row in rows}
        result = evaluate(rows, [probabilities[row["id"]] for row in rows], classifier.config["threshold"])
        report["nlp"][split] = {"all": result["all"], "by_source": result["by_source"]}
        split_signals = [row for row in signals if row["set"] == split]
        if {row["id"] for row in split_signals} != set(probabilities):
            raise SystemExit(f"{split}: signals_en.jsonl rows do not match the test file")
        report["risk"][split] = {
            "current_model": risk_summary(split_signals, {row["id"]: row["probability"] for row in split_signals}),
            "new_model": risk_summary(split_signals, probabilities),
        }
    (REPORTS / "twoway-en-tests.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for split in tests:
        summary = report["nlp"][split]["all"]
        print(f"NLP {split:22} n={summary['samples']} P={summary['phishing']['precision']} R={summary['phishing']['recall']} "
              f"F1={summary['phishing']['f1']} FP={summary['false_positives']} FN={summary['false_negatives']}")
        for source, value in report["nlp"][split]["by_source"].items():
            print(f"    {source:28} R={value['phishing']['recall']} FP={value['false_positives']} n={value['samples']}")
        for which in ("current_model", "new_model"):
            print(f"  RISK {which:13} {report['risk'][split][which]['all']}")
            for source, value in report["risk"][split][which]["by_source"].items():
                print(f"      {source:28} {value}")
    print("TWOWAY-T6-DONE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
