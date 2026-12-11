"""Ghi lại hai tín hiệu đầu vào của Risk Engine cho từng cuộc gọi trong các bộ validation và test.

Cách dùng (chạy từ thư mục ``ai`` trong image huấn luyện, có GPU thì nhanh hơn):

    docker run --rm --gpus all -e PYTHONPATH=/work -v "E:/Captonse2/Voice-Phishing/ivpds-backend/ai:/work" -w /work \
        ivpds/train:dev python -m tools.risk_signals_dump phobert-base-r6

Tiếng Anh (bước E9): ``python -m tools.risk_signals_dump distilroberta-en-all --language en`` -> ``data/risk/signals_en.jsonl``.
Các tập test tiếng Anh đóng băng được kiểm SHA-256 với MANIFEST_en_test.json trước khi chấm.

Với mỗi dòng, script chạy NLP Model và Rule Engine trên cùng một transcript liền (không có nhãn người nói, giống
transcript Whisper trả về) rồi ghi xác suất của model và danh sách dấu hiệu vào ``data/risk/signals.jsonl``.
File này dùng để chọn trọng số và đánh giá Risk Engine mà không phải chạy lại model mỗi lần đổi công thức.
"""

import json
import sys
from pathlib import Path

from app.nlp import TextClassifier
from app.rules import RuleEngine
from app.rules_en import EnglishRuleEngine

OUT = Path("data/risk/signals.jsonl")
OUT_EN = Path("data/risk/signals_en.jsonl")
# Tập dùng để CHỌN trọng số (tuning) và tập chỉ dùng để BÁO CÁO kết quả (report).
SETS = {
    "tuning": ["data/processed/validation.jsonl", "data/processed/validation_vi_context.jsonl"],
    "report": ["data/processed/test.jsonl", "data/processed/test_vi_context.jsonl",
               "data/extra_tests/real_calls.jsonl", "data/extra_tests/everyday_calls.jsonl",
               "data/extra_tests/short_sentences.jsonl", "data/extra_tests/short_requests.jsonl",
               "data/extra_tests/context_pairs.jsonl", "data/extra_tests/translated_calls.jsonl",
               "data/extra_tests/vlsp_ordinary_speech.jsonl"],
    # Bộ test làm sau khi đã chốt công thức Risk Engine. ``generated_test_calls`` đã chuyển sang huấn luyện từ đợt 6
    # nên không còn ở đây; thay vào đó là phần giữ lại của bộ viết tay và 38 hội thoại của kho data_scam/gendata.
    "final": ["data/extra_tests/handwritten_holdout.jsonl", "data/extra_tests/user_gendata.jsonl",
              "data/extra_tests/translated_calls_rest.jsonl"],
    # Đoạn ngắn chỉ có lời người gọi (12/10/2026), để đo báo nhầm với lời đề nghị thanh toán đời thường.
    "short": ["data/extra_tests/short_monologues.jsonl"],
}
# Tiếng Anh. "tuning": chỉ những tập này được dùng để chọn tham số Risk Engine tiếng Anh (không tập nào dùng để train
# NLP Model). "final": test đóng băng của bước E4, chỉ để báo cáo, chấm sau khi đã chốt tham số.
SETS_EN = {
    "tuning": ["data/processed/validation_en.jsonl", "data/processed/validation_en_context.jsonl",
               "data/processed/validation_en_robocall.jsonl", "data/processed/tune_en_robocall_real.jsonl"],
    "final": ["data/processed/test_real_calls_en.jsonl", "data/processed/test_en_context.jsonl",
              "data/processed/test_en_native_synth.jsonl"],
}


def main(model_name: str, language: str = "vi") -> int:
    """Chạy model và bộ luật trên từng dòng, ghi kết quả ra file."""
    model = TextClassifier(f"models/{model_name}", device="cuda" if _has_cuda() else "cpu")
    if model.config.get("language", "vi") != language:
        raise SystemExit(f"models/{model_name} is a '{model.config.get('language', 'vi')}' model, not '{language}'")
    engine = EnglishRuleEngine() if language == "en" else RuleEngine()
    sets, out = (SETS_EN, OUT_EN) if language == "en" else (SETS, OUT)
    lines = []
    for role, paths in sets.items():
        for path in paths:
            if not Path(path).is_file():
                print(f"{path}: missing, skipped", flush=True)
                continue
            if language == "en" and role == "final":
                from training.common import check_frozen

                check_frozen(Path(path).stem)
            rows = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
            for row in rows:
                text = row.get("text_plain") or row["text"]
                prediction = model.predict(text)
                lines.append(json.dumps({
                    "role": role, "set": Path(path).stem, "id": row["id"], "label": row["label"],
                    "group": row.get("group") or row.get("type") or "", "source": row.get("source", ""),
                    "synthetic": bool(row.get("synthetic")), "words": len(text.split()),
                    "probability": round(prediction.phishing_probability, 6),
                    "indicators": [[m.code.value, m.severity.value] for m in engine.analyze(text)],
                }, ensure_ascii=False))
            print(f"{path}: {len(rows)} rows", flush=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    print(f"wrote {out}: {len(lines)} rows (model {model.config['version']}, ruleset {engine.version})")
    return 0


def _has_cuda() -> bool:
    """Có GPU dùng được không."""
    import torch

    return torch.cuda.is_available()


if __name__ == "__main__":
    arguments = sys.argv[1:]
    chosen = "vi"
    if "--language" in arguments:
        index = arguments.index("--language")
        chosen = arguments[index + 1]
        del arguments[index:index + 2]
    sys.exit(main(arguments[0], chosen))
