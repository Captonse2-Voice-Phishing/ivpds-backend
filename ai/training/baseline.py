"""Baseline: TF-IDF + Logistic Regression (scikit-learn).

Chạy (từ thư mục ``ai``, không cần GPU):

    docker run --rm -v "E:/Captonse2/Voice-Phishing/ivpds-backend/ai:/work" -w /work ivpds/train:dev python -m training.baseline

Baseline cho biết bài toán khó tới đâu trước khi dùng Transformer: nếu một model đếm từ đã đạt điểm rất cao
trên tập test thì tập test đó dễ, và điểm cao của Transformer trên cùng tập không chứng minh được nhiều.
"""

import argparse
import json
import sys
import time

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, Pipeline

from app.nlp import normalize_for_model
from training.common import (LANGUAGES, MODELS, REPORTS, SEED, TRAIN_FILES, TRAIN_SUBSETS, check_frozen, evaluate, load, load_selection,
                             train_subset)

C_VALUES = (0.1, 1.0, 10.0)


def build(c: float) -> Pipeline:
    """Đặc trưng từ (1-2 từ) và ký tự (2-5 ký tự, chịu lỗi chính tả tốt hơn) đưa vào hồi quy logistic."""
    features = FeatureUnion([
        ("words", TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True)),
        ("chars", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), min_df=3, sublinear_tf=True)),
    ])
    return Pipeline([("features", features), ("classifier", LogisticRegression(C=c, max_iter=2000, random_state=SEED))])


def texts(rows: list[dict]) -> list[str]:
    """Lấy văn bản của từng mẫu và chuẩn hóa giống hệt lúc chạy thật (chữ thường, không dấu câu)."""
    return [normalize_for_model(row["text_plain"]) for row in rows]


def main() -> int:
    """Huấn luyện baseline với vài mức điều chuẩn C, giữ mức tốt nhất trên tập chọn model, rồi chấm trên mọi tập.

    Lưu model vào ``models/<tên>/`` và các chỉ số vào ``training/reports/<tên>/``. Với ``--language en`` các tập test
    đóng băng chỉ được chấm khi có ``--include-tests`` (sau khi đã chọn model).
    """
    parser = argparse.ArgumentParser()
    # Tên thư mục kết quả; truyền tên khác để giữ lại kết quả của lần huấn luyện trước.
    parser.add_argument("name", nargs="?", default="baseline-tfidf-logreg")
    parser.add_argument("--language", choices=tuple(LANGUAGES), default="vi")
    parser.add_argument("--train-subset", choices=TRAIN_SUBSETS, default="all")
    parser.add_argument("--train-file", choices=TRAIN_FILES, default=None)
    parser.add_argument("--include-tests", action="store_true")
    args = parser.parse_args()
    NAME, sets = args.name, dict(LANGUAGES[args.language])
    if args.train_file:
        sets["train"] = args.train_file
    started = time.perf_counter()
    train = train_subset(load(sets["train"]), args.train_subset)
    validation = load_selection(args.language)
    tried = {}
    best = None
    for c in C_VALUES:
        model = build(c).fit(texts(train), [row["label"] for row in train])
        score = evaluate(validation, model.predict_proba(texts(validation))[:, 1].tolist(), 0.5)["all"]["macro_f1"]
        tried[str(c)] = score
        if best is None or score > best[0]:
            best = (score, c, model)
    _, c, model = best

    out = MODELS / NAME
    out.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, out / "model.joblib")
    report = {
        "name": NAME, "kind": "baseline", "language": args.language, "train_subset": args.train_subset, "train_file": sets["train"], "seed": SEED,
        "selected_C": c, "selection_set": sets["selection"], "selection_size": len(validation), "selection_macro_f1_by_C": tried,
        "train_samples": len(train), "training_seconds": round(time.perf_counter() - started, 1),
        "hardware": "CPU", "threshold": 0.5, "results": {},
    }
    splits = [split for split in sets["evaluation"]
              if args.language == "vi" or args.include_tests or split not in sets["tests"]]
    if args.language == "en":
        for split in splits:
            if split in sets["tests"]:
                check_frozen(split)
    report["results"]["selection"] = evaluate(validation, model.predict_proba(texts(validation))[:, 1].tolist(), 0.5)
    for split in splits:
        rows = load(split)
        report["results"][split] = evaluate(rows, model.predict_proba(texts(rows))[:, 1].tolist(), 0.5)
    (REPORTS / NAME).mkdir(parents=True, exist_ok=True)
    (REPORTS / NAME / "metrics.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for split in ["selection", *splits]:
        summary = report["results"][split]["all"]
        print(f"{split:16} n={summary['samples']:4} P={summary['phishing']['precision']} R={summary['phishing']['recall']} "
              f"F1={summary['phishing']['f1']} macroF1={summary['macro_f1']} FP={summary['false_positives']} "
              f"FN={summary['false_negatives']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
