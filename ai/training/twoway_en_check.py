"""T5 của docs/PLAN_EN_TWOWAY_DATA.md: so sánh model hiện tại với model train lại, CHỈ trên tập validation.

Chạy (từ thư mục ``ai``, trong ivpds/train:dev với --gpus all):

    python -m training.twoway_en_check --old distilroberta-en-all --new distilroberta-en-all-r2 \
        --old-baseline baseline-en-all --new-baseline baseline-en-all-r2

Không đọc tập test đóng băng nào. Ghi training/reports/twoway-en-selection.json với quyết định chọn model theo quy tắc
đã ghi trong plan TRƯỚC khi train:
  1. recall PHISHING trên validation_en_twoway_real tăng so với model hiện tại;
  2. macro F1 trên tập chọn model E8 (load_selection_en) giảm không quá 0,01;
  3. "kiểm mẹo": trên các cuộc NORMAL thật của validation_en, viết thường + bỏ dấu câu, tỷ lệ báo nhầm của model mới
     không tăng quá 2 điểm phần trăm so với văn bản gốc.

Ghi chú: model chuẩn hóa mọi đầu vào về chữ thường, không dấu câu (app.nlp.normalize_for_model) nên điều kiện 3 luôn
cho cùng một kết quả trên văn bản gốc và văn bản đã biến đổi. Điều kiện vẫn được chấm đúng như đã ghi. Phép thử chèn từ
đệm ("uh", "um") là phép thử thêm, chỉ để tham khảo, KHÔNG nằm trong quy tắc chọn.
"""

import argparse
import json
import random
import re
import sys
import time

import joblib
import torch

from app.nlp import TextClassifier, normalize_for_model
from training.common import MODELS, REPORTS, SEED, evaluate, load, load_selection_en

SETS = ("selection", "validation_en", "validation_en_twoway_real")
FILLERS = ("uh", "um", "uhm", "you know", "like")


def strip_style(text: str) -> str:
    """Viết thường và bỏ dấu câu (giữ chữ, số, khoảng trắng)."""
    return " ".join(re.sub(r"[^\w\s]", " ", text.lower()).split())


def add_fillers(text: str, rng: random.Random) -> str:
    """Chèn từ đệm sau khoảng 1/6 số từ, mô phỏng lời nói tự nhiên như transcript YouTube."""
    words = text.split()
    out = []
    for word in words:
        out.append(word)
        if rng.random() < 1 / 6:
            out.append(rng.choice(FILLERS))
    return " ".join(out)


def score_transformer(name: str, rows_by_set: dict, device: str) -> dict:
    classifier = TextClassifier(MODELS / name, device=device)
    threshold = classifier.config["threshold"]
    return {key: ([classifier.predict(row["text_plain"]).phishing_probability for row in rows], threshold)
            for key, rows in rows_by_set.items()}


def score_baseline(name: str, rows_by_set: dict) -> dict:
    model = joblib.load(MODELS / name / "model.joblib")
    return {key: (model.predict_proba([normalize_for_model(row["text_plain"]) for row in rows])[:, 1].tolist(), 0.5)
            for key, rows in rows_by_set.items()}


def summarize(rows_by_set: dict, scores: dict) -> dict:
    result = {}
    for key, rows in rows_by_set.items():
        probabilities, threshold = scores[key]
        full = evaluate(rows, probabilities, threshold)
        result[key] = {"all": full["all"], "by_source": full["by_source"]}
    normal = {key: sum(p >= scores[key][1] for p in scores[key][0]) / len(scores[key][0])
              for key in ("real_normal", "real_normal_stripped", "real_normal_fillers")}
    result["trick_check"] = {"real_normal_rows": len(rows_by_set["real_normal"]),
                             "fp_rate_original": round(normal["real_normal"], 4),
                             "fp_rate_lowercase_no_punctuation": round(normal["real_normal_stripped"], 4),
                             "fp_rate_with_fillers": round(normal["real_normal_fillers"], 4)}
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--old", required=True)
    parser.add_argument("--new", required=True)
    parser.add_argument("--old-baseline")
    parser.add_argument("--new-baseline")
    args = parser.parse_args()
    started = time.perf_counter()
    rng = random.Random(SEED)
    real_normal = [row for row in load("validation_en") if not row.get("synthetic") and row["label"] == 0]
    rows_by_set = {
        "selection": load_selection_en(),
        "validation_en": load("validation_en"),
        "validation_en_twoway_real": load("validation_en_twoway_real"),
        "real_normal": real_normal,
        "real_normal_stripped": [{**row, "text_plain": strip_style(row["text_plain"])} for row in real_normal],
        "real_normal_fillers": [{**row, "text_plain": add_fillers(row["text_plain"], rng)} for row in real_normal],
    }
    device = "cuda" if torch.cuda.is_available() else "cpu"
    models = {args.old: summarize(rows_by_set, score_transformer(args.old, rows_by_set, device)),
              args.new: summarize(rows_by_set, score_transformer(args.new, rows_by_set, device))}
    for name in (args.old_baseline, args.new_baseline):
        if name:
            models[name] = summarize(rows_by_set, score_baseline(name, rows_by_set))

    old, new = models[args.old], models[args.new]
    recall_old = old["validation_en_twoway_real"]["all"]["phishing"]["recall"]
    recall_new = new["validation_en_twoway_real"]["all"]["phishing"]["recall"]
    f1_old, f1_new = old["selection"]["all"]["macro_f1"], new["selection"]["all"]["macro_f1"]
    trick = new["trick_check"]
    trick_delta = trick["fp_rate_lowercase_no_punctuation"] - trick["fp_rate_original"]
    conditions = {
        "1_twoway_recall_improves": {"old": recall_old, "new": recall_new, "pass": recall_new > recall_old},
        "2_selection_macro_f1_drop_at_most_0.01": {"old": f1_old, "new": f1_new, "drop": round(f1_old - f1_new, 4),
                                                    "pass": f1_old - f1_new <= 0.01},
        "3_trick_check_fp_increase_at_most_2pp": {"delta_pp": round(100 * trick_delta, 2), "pass": trick_delta <= 0.02,
                                                  "note": "normalize_for_model already lowercases and strips punctuation, "
                                                          "so this delta is 0 by construction"},
    }
    chosen = all(condition["pass"] for condition in conditions.values())
    report = {
        "plan": "docs/PLAN_EN_TWOWAY_DATA.md T5", "written_before_frozen_tests": True,
        "frozen_tests_scored": False, "evaluated_on": device, "seconds": round(time.perf_counter() - started, 1),
        "current_model": args.old, "candidate_model": args.new, "conditions": conditions,
        "decision": args.new if chosen else args.old,
        "decision_text": ("choose candidate: all three conditions pass" if chosen
                          else "keep current model: at least one condition fails"),
        "informational_only": "trick_check.fp_rate_with_fillers is not part of the selection rule",
        "models": models,
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / "twoway-en-selection.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                                      encoding="utf-8")
    for name, result in models.items():
        print(name)
        for key in SETS:
            summary = result[key]["all"]
            print(f"  {key:26} n={summary['samples']:5} P={summary['phishing']['precision']} "
                  f"R={summary['phishing']['recall']} macroF1={summary['macro_f1']} FP={summary['false_positives']} "
                  f"FN={summary['false_negatives']}")
        print(f"  trick {result['trick_check']}")
    print(json.dumps(conditions, indent=2))
    print("DECISION:", report["decision"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
