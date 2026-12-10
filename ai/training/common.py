"""Phần dùng chung của các bước huấn luyện: đọc dữ liệu đã chia, tính chỉ số đánh giá."""

import json
from pathlib import Path

from sklearn.metrics import confusion_matrix, precision_recall_fscore_support

DATA = Path("data/processed")
MODELS = Path("models")
REPORTS = Path("training/reports")
SEED = 20261009
# Tập validation tổng hợp quá dễ (baseline đạt 100%) nên không phân biệt được các model. Việc chọn model dựa
# trên ``validation_vi_context``: 100 hội thoại Việt Nam viết tay, khác nguồn với dữ liệu huấn luyện.
SELECTION_SET = "validation_vi_context"
EVALUATION_SETS = ("validation", "validation_vi_context", "test", "test_vi_context", "test_real_calls")

# Tập dữ liệu theo ngôn ngữ. Tiếng Việt giữ nguyên như trên; tiếng Anh (bước E8) dùng các file *_en của
# tools/dataset_prepare_en.py và tools/en_test_build.py. "tests" là các tập test đóng băng: chỉ chấm SAU khi đã chọn model.
LANGUAGES = {
    "vi": {"train": "train", "validation": "validation", "selection": SELECTION_SET, "evaluation": EVALUATION_SETS,
           "tests": ("test", "test_vi_context", "test_real_calls"), "audit": "AUDIT.json"},
    "en": {"train": "train_en", "validation": "validation_en", "selection": "validation_en_context",
           "evaluation": ("validation_en", "validation_en_context", "validation_en_robocall", "tune_en_robocall_real",
                          "validation_en_twoway_real", "validation_en_natural_normal", "test_en_context", "test_en_native_synth", "test_real_calls_en"),
           "tests": ("test_en_context", "test_en_native_synth", "test_real_calls_en"), "audit": "AUDIT_en.json"},
}
# Bộ train tiếng Anh được phép thay cho "train" qua --train-file. train_en_r2 = train_en + hội thoại lừa đảo hai chiều thật
# (docs/PLAN_EN_TWOWAY_DATA.md, tools/dataset_prepare_en_twoway.py); validation_en_twoway_real là phần validation của nó.
# train_en_r3 = train_en_r2 + hội thoại bình thường tự nhiên SwDA (docs/PLAN_EN_R3.md, tools/dataset_prepare_en_r3.py).
TRAIN_FILES = ("train", "train_en", "train_en_r2", "train_en_r3")
# Ablation dữ liệu của E8: "native" = hội thoại tiếng Anh gốc (kể cả hội thoại tiếng Anh do Claude viết),
# "translated" = chỉ bản dịch từ dữ liệu tiếng Việt, "all" = gộp.
TRAIN_SUBSETS = ("all", "native", "translated")
# Mỗi kịch bản robocall thật chỉ góp tối đa chừng này cuộc vào tập chọn model, để vài kịch bản lớn không lấn át.
ROBOCALL_PER_CAMPAIGN = 3


def check_frozen(split: str) -> None:
    """Tập test tiếng Anh đóng băng phải khớp SHA-256 trong MANIFEST_en_test.json trước khi được chấm."""
    import hashlib

    manifest = json.loads((DATA / "MANIFEST_en_test.json").read_text(encoding="utf-8"))
    entry = manifest["files"].get(f"{split}.jsonl")
    if entry is None:
        return
    actual = hashlib.sha256((DATA / f"{split}.jsonl").read_bytes()).hexdigest()
    if actual != entry["sha256"]:
        raise SystemExit(f"{split}.jsonl does not match MANIFEST_en_test.json ({actual} != {entry['sha256']})")


def train_subset(rows: list[dict], subset: str) -> list[dict]:
    """Lọc tập train theo phần dữ liệu của ablation."""
    if subset == "all":
        return rows
    translated = [row["source"].startswith("translated_from_vi") for row in rows]
    if subset == "translated":
        return [row for row, flag in zip(rows, translated) if flag]
    if subset == "native":
        return [row for row, flag in zip(rows, translated) if not flag]
    raise ValueError(f"unknown train subset: {subset}")


def load_selection_en() -> list[dict]:
    """Tập chọn model tiếng Anh: 100 hội thoại viết tay + cuộc gọi bình thường THẬT của validation_en + robocall.

    Robocall gồm 200 tin nhắn do Claude viết (validation_en_robocall, có 80 tin bình thường ngắn) và nửa robocall thật
    dành cho chỉnh luật / chọn model (tune_en_robocall_real, tối đa ``ROBOCALL_PER_CAMPAIGN`` cuộc mỗi kịch bản).
    Không file nào trong số này được dùng để train.
    """
    real_normal = [row for row in load("validation_en") if not row.get("synthetic") and row["label"] == 0]
    taken: dict[str, int] = {}
    real_robocall = []
    for row in sorted(load("tune_en_robocall_real"), key=lambda row: row["id"]):
        if taken.get(row["cluster"], 0) < ROBOCALL_PER_CAMPAIGN:
            taken[row["cluster"]] = taken.get(row["cluster"], 0) + 1
            real_robocall.append(row)
    return load("validation_en_context") + real_normal + load("validation_en_robocall") + real_robocall


def load_selection(language: str = "vi") -> list[dict]:
    """Các mẫu dùng để chọn model: hội thoại Việt Nam viết tay cộng với lời nói thường ngày thật của tập validation.

    Phần lời nói thật được thêm vào sau khi phép thử cho thấy model báo nhầm rất nhiều trên tiếng Việt thật:
    một model chỉ giỏi trên dữ liệu tự viết không nên được chọn.
    """
    if language == "en":
        return load_selection_en()
    validation = load("validation")
    real_normal = [row for row in validation if row["source"] == "vlsp_ordinary_speech"]
    # Đoạn ngắn của các kịch bản model chưa từng thấy: để model bỏ sót câu lừa đảo ngắn không còn được chọn.
    short = [row for row in validation if row.get("short")]
    return load(SELECTION_SET) + real_normal + short


def load(split: str) -> list[dict]:
    """Đọc một tập dữ liệu. Văn bản đưa vào model là ``text_plain`` (không có nhãn người nói)."""
    path = DATA / f"{split}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def metrics(labels: list[int], predictions: list[int]) -> dict:
    """Precision, recall, F1 từng lớp, macro F1 và ma trận nhầm lẫn, tính bằng ``sklearn.metrics`` (theo README).

    Chỉ số của một lớp là ``None`` khi tập không có mẫu nào thuộc lớp đó (ví dụ tập cuộc gọi thật chỉ có lừa đảo).
    """
    tn, fp, fn, tp = confusion_matrix(labels, predictions, labels=[0, 1]).ravel().tolist()
    precision, recall, f1, support = precision_recall_fscore_support(
        labels, predictions, labels=[0, 1], zero_division=0,
    )

    def per_class(index: int) -> dict:
        """Chỉ số của một lớp; ``None`` nếu lớp đó không có trong tập."""
        if support[index] == 0:
            return {"precision": None, "recall": None, "f1": None}
        return {"precision": round(float(precision[index]), 4), "recall": round(float(recall[index]), 4),
                "f1": round(float(f1[index]), 4)}

    normal, phishing = per_class(0), per_class(1)
    both = [value for value in (phishing["f1"], normal["f1"]) if value is not None]
    return {
        "samples": len(labels),
        "accuracy": round((tp + tn) / len(labels), 4) if labels else None,
        "phishing": phishing,
        "normal": normal,
        # Macro F1 chỉ có nghĩa khi tập có cả hai lớp.
        "macro_f1": round(sum(both) / 2, 4) if len(both) == 2 else None,
        "confusion_matrix": {"true_normal_pred_normal": tn, "true_normal_pred_phishing": fp,
                             "true_phishing_pred_normal": fn, "true_phishing_pred_phishing": tp},
        "false_positives": fp,
        "false_negatives": fn,
    }


def evaluate(rows: list[dict], probabilities: list[float], threshold: float) -> dict:
    """Chỉ số trên toàn tập và tách theo nguồn dữ liệu."""
    labels = [row["label"] for row in rows]
    predictions = [int(probability >= threshold) for probability in probabilities]
    result = {"all": metrics(labels, predictions), "by_source": {}, "by_length": {}}
    for source in sorted({row["source"] for row in rows}):
        index = [i for i, row in enumerate(rows) if row["source"] == source]
        result["by_source"][source] = metrics([labels[i] for i in index], [predictions[i] for i in index])
    # Tách theo độ dài (số từ) để thấy model có dựa vào độ dài không: lừa đảo trong dữ liệu train thường ngắn.
    for bucket, low, high in LENGTH_BUCKETS:
        index = [i for i, row in enumerate(rows) if low <= len(row["text_plain"].split()) < high]
        if index:
            result["by_length"][bucket] = metrics([labels[i] for i in index], [predictions[i] for i in index])
    return result


LENGTH_BUCKETS = (("<100 words", 0, 100), ("100-399 words", 100, 400), (">=400 words", 400, 10 ** 9))
