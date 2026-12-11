"""Tải model dịch Việt -> Anh (quyết định D3: Helsinki-NLP/opus-mt-vi-en, Apache-2.0) về ai/models/translate/.

Chạy trên máy host, từ thư mục ai:  py -3 tools/translator_fetch.py   (hoặc python3)
Cùng cách làm với tools/stt_models_fetch.py (commit cố định, kiểm SHA-256 / git blob SHA-1), vì Docker trên máy
phát triển không kết nối HTTPS tới huggingface.co được. Chỉ dùng cho bước E5 (dịch dữ liệu train), không cần cho service.
"""

import json
import sys
from pathlib import Path

import stt_models_fetch as fetcher

fetcher.TARGET = Path(__file__).resolve().parent.parent / "models" / "translate"

MODELS = {
    "opus-mt-vi-en": {
        "repo": "Helsinki-NLP/opus-mt-vi-en",
        "revision": "c8d2853e77f5fae31124d993e0b35176b1c8914e",
        "license": "Apache-2.0",
        "files": {
            "config.json": ("blob", "7cd711072217876130d12c51444b931e27291dd2"),
            "generation_config.json": ("blob", "6c268c77b057438bd3bb8a3bd6a188b443464467"),
            "pytorch_model.bin": ("sha256", "b824e712e1668a5387d897cdd55f58ef45431bd61b14298d0426650cda4de58d"),
            "source.spm": ("blob", "4f9fbfe1f41c3c52139b3bb6d43def81284b7d71"),
            "target.spm": ("blob", "3bde4f6bed8f54810769924001f859a4e8d39d36"),
            "tokenizer_config.json": ("blob", "cb3827d91f28ed4da2a18066c198c9a84941fb02"),
            "vocab.json": ("blob", "ad8761af5b49c2000701c851c3c976db15ed7535"),
            "README.md": ("blob", "79f5e057cb33f13dc1ce29a6227d8bdebf7161e6"),
        },
    },
}


def main() -> int:
    path = fetcher.TARGET / "PROVENANCE.json"
    provenance = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    provenance |= {name: fetcher.fetch(name, spec) for name, spec in MODELS.items()}
    path.write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
    print(f"translator ready in {fetcher.TARGET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
