"""R4 của docs/PLAN_EN_R3.md: so sánh model hiện tại với r3, CHỈ trên tập validation (không đọc tập test nào).

Chạy (từ thư mục ``ai``, trong ivpds/train:dev với --gpus all):

    python -m training.r3_en_check --old distilroberta-en-all --new distilroberta-en-all-r3 \
        --baselines baseline-en-all baseline-en-all-r3

Quy tắc chọn, ghi trong plan TRƯỚC khi train: chọn r3 chỉ khi đủ cả bốn điều kiện
  1. recall PHISHING trên validation_en_twoway_real tăng so với model hiện tại;
  2. macro F1 trên tập chọn model E8 (load_selection_en) giảm không quá 0,01;
  3. tỷ lệ báo nhầm trên validation_en_natural_normal (SwDA) không cao hơn model hiện tại quá 1 điểm phần trăm;
  4. recall trên robocall thật của tập chọn model (nguồn "robocall") giảm không quá 3 điểm phần trăm.
Ghi training/reports/r3-en-selection.json.
"""

import argparse
import json
import sys
import time

import torch

from training.common import REPORTS, evaluate, load, load_selection_en
from training.twoway_en_check import score_baseline, score_transformer

SETS = ("selection", "validation_en", "validation_en_twoway_real", "validation_en_natural_normal")


def summarize(rows_by_set: dict, scores: dict) -> dict:
    out = {}
    for key, rows in rows_by_set.items():
        probabilities, threshold = scores[key]
        full = evaluate(rows, probabilities, threshold)
        out[key] = {"all": full["all"], "by_source": full["by_source"]}
    return out


def fp_rate(result: dict) -> float:
    summary = result["validation_en_natural_normal"]["all"]
    return summary["false_positives"] / summary["samples"]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--old", required=True)
    parser.add_argument("--new", required=True)
    parser.add_argument("--baselines", nargs="*", default=[])
    args = parser.parse_args()
    started = time.perf_counter()
    rows_by_set = {"selection": load_selection_en(), **{name: load(name) for name in SETS[1:]}}
    device = "cuda" if torch.cuda.is_available() else "cpu"
    models = {name: summarize(rows_by_set, score_transformer(name, rows_by_set, device)) for name in (args.old, args.new)}
    for name in args.baselines:
        models[name] = summarize(rows_by_set, score_baseline(name, rows_by_set))

    old, new = models[args.old], models[args.new]
    recall = lambda m: m["validation_en_twoway_real"]["all"]["phishing"]["recall"]  # noqa: E731
    macro = lambda m: m["selection"]["all"]["macro_f1"]  # noqa: E731
    robocall = lambda m: m["selection"]["by_source"]["robocall"]["phishing"]["recall"]  # noqa: E731
    conditions = {
        "1_twoway_recall_improves": {"old": recall(old), "new": recall(new), "pass": recall(new) > recall(old)},
        "2_selection_macro_f1_drop_at_most_0.01": {"old": macro(old), "new": macro(new),
                                                    "drop": round(macro(old) - macro(new), 4),
                                                    "pass": macro(old) - macro(new) <= 0.01},
        "3_natural_normal_fp_increase_at_most_1pp": {"old": round(fp_rate(old), 4), "new": round(fp_rate(new), 4),
                                                     "delta_pp": round(100 * (fp_rate(new) - fp_rate(old)), 2),
                                                     "pass": fp_rate(new) - fp_rate(old) <= 0.01},
        "4_robocall_recall_drop_at_most_3pp": {"old": robocall(old), "new": robocall(new),
                                               "drop_pp": round(100 * (robocall(old) - robocall(new)), 2),
                                               "pass": robocall(old) - robocall(new) <= 0.03},
    }
    chosen = all(condition["pass"] for condition in conditions.values())
    report = {
        "plan": "docs/PLAN_EN_R3.md R4", "written_before_frozen_tests": True, "frozen_tests_scored": False,
        "evaluated_on": device, "seconds": round(time.perf_counter() - started, 1),
        "current_model": args.old, "candidate_model": args.new, "conditions": conditions,
        "decision": args.new if chosen else args.old,
        "decision_text": "choose candidate: all four conditions pass" if chosen
        else "keep current model: at least one condition fails",
        "models": models,
    }
    (REPORTS / "r3-en-selection.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for name, result in models.items():
        print(name)
        for key in SETS:
            s = result[key]["all"]
            print(f"  {key:30} n={s['samples']:5} P={s['phishing']['precision']} R={s['phishing']['recall']} "
                  f"macroF1={s['macro_f1']} FP={s['false_positives']} FN={s['false_negatives']}")
        print("  selection robocall recall:", result["selection"]["by_source"]["robocall"]["phishing"]["recall"])
    print(json.dumps(conditions, indent=2))
    print("DECISION:", report["decision"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
