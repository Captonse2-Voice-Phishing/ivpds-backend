"""Tải model nền tiếng Anh cho bước E8 (fine-tune NLP Model tiếng Anh) về ai/models/base_en/.

Chạy trên máy host, từ thư mục ai:  py -3 tools/nlp_en_models_fetch.py   (hoặc python3)
Cùng cách làm với tools/stt_models_fetch.py (commit cố định, kiểm SHA-256 / git blob SHA-1), vì Docker trên máy
phát triển không kết nối HTTPS tới huggingface.co được. Chỉ cần cho huấn luyện; service nạp artifact đã fine-tune.

Model (quyết định D5: deberta-v3-base chính, distilroberta dự phòng; roberta-base để so sánh theo kế hoạch E8):
* distilroberta-base (Apache-2.0)   * roberta-base (MIT)   * deberta-v3-base (MIT)
"""

import json
import sys
from pathlib import Path

import stt_models_fetch as fetcher

fetcher.TARGET = Path(__file__).resolve().parent.parent / "models" / "base_en"

MODELS = {
    "distilroberta-base": {
        "repo": "distilbert/distilroberta-base",
        "revision": "fb53ab8802853c8e4fbdbcd0529f21fc6f459b2b",
        "license": "Apache-2.0",
        "files": {
            "config.json": ("blob", "54a642f6233f36fbad8fe9bec08a3de265a88874"),
            "model.safetensors": ("sha256", "2b11ca9cf3d2cbb44cc1a93ad96aedc2894231ae6e33e2d2268c3d7b1ff97663"),
            "merges.txt": ("blob", "226b0752cac7789c48f0cb3ec53eda48b7be36cc"),
            "vocab.json": ("blob", "5606f48548d99a9829d10a96cd364b816b02cd21"),
            "tokenizer.json": ("blob", "ad0bcbeb288f0d1373d88e0762e66357f55b8311"),
            "tokenizer_config.json": ("blob", "34ddbd64a4cd3f2d9d8a9120d3662d0bf91baead"),
            "README.md": ("blob", "f61beaf6802fe8b83e89f298c44f8fa70c80fcdf"),
        },
    },
    "roberta-base": {
        "repo": "FacebookAI/roberta-base",
        "revision": "e2da8e2f811d1448a5b465c236feacd80ffbac7b",
        "license": "MIT",
        "files": {
            "config.json": ("blob", "8db5e7ac5bfc9ec8b613b776009300fe3685d957"),
            "model.safetensors": ("sha256", "5bde1d28afb363d0103324efeb5afc8b2b397fe5e04beabb9b1ef355255ade81"),
            "merges.txt": ("blob", "226b0752cac7789c48f0cb3ec53eda48b7be36cc"),
            "vocab.json": ("blob", "5606f48548d99a9829d10a96cd364b816b02cd21"),
            "tokenizer.json": ("blob", "ad0bcbeb288f0d1373d88e0762e66357f55b8311"),
            "tokenizer_config.json": ("blob", "34ddbd64a4cd3f2d9d8a9120d3662d0bf91baead"),
            "README.md": ("blob", "a57bd1a36742d07c767fcbc6187d539fcf1774e4"),
        },
    },
    "deberta-v3-base": {
        "repo": "microsoft/deberta-v3-base",
        "revision": "8ccc9b6f36199bec6961081d44eb72fb3f7353f3",
        "license": "MIT",
        "files": {
            "config.json": ("blob", "904b7ba900060d5ff61289fb29bee393189716c7"),
            "pytorch_model.bin": ("sha256", "691d48a2800b926a19e3051def466fc2cca4f59a15e42ce4a0cf7f1b380b5e33"),
            "spm.model": ("sha256", "c679fbf93643d19aab7ee10c0b99e460bdbc02fedf34b92b05af343b4af586fd"),
            "tokenizer_config.json": ("blob", "acfd94e399c5659e4bed75f91b4ee24b111fc7a6"),
            "README.md": ("blob", "340cb56cdc9bb884bb1857d8fb5013d8f17a6a82"),
        },
    },
}


def main() -> int:
    path = fetcher.TARGET / "PROVENANCE.json"
    provenance = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    names = [name for name in MODELS if not sys.argv[1:] or name in sys.argv[1:]]
    provenance |= {name: fetcher.fetch(name, MODELS[name]) for name in names}
    path.write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
    print(f"models ready in {fetcher.TARGET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
