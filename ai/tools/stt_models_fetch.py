"""Tải hai model Whisper dùng cho hỗ trợ cuộc gọi tiếng Anh về ai/models/stt/ và kiểm tra checksum.

Chạy trên máy host (không phải trong Docker), từ thư mục ``ai``:

    py -3 tools/stt_models_fetch.py          (Windows)
    python3 tools/stt_models_fetch.py        (Linux/macOS)

Chỉ dùng thư viện chuẩn của Python. Vì sao không tải trong lúc build image: trên máy phát triển hiện tại, kết nối
HTTPS từ bên trong Docker tới huggingface.co bị chặn bởi một chứng chỉ tự ký (CERTIFICATE_VERIFY_FAILED), trong khi
máy host kết nối bình thường. Tắt kiểm tra chứng chỉ là không chấp nhận được, nên model được tải ở host, kiểm tra
SHA-256 (model.bin) và git blob SHA-1 (các file nhỏ) theo đúng commit đã ghi dưới đây, rồi gắn vào container bằng
volume (docker-compose: ./ai/models/stt -> /opt/models/stt), giống artifact của NLP Model.

Model (đều là CTranslate2, license MIT, commit cố định):
* faster-distil-whisper-large-v3: nhận dạng tiếng Anh (lựa chọn tạm thời, chốt ở bước E2).
* faster-whisper-base: Whisper đa ngôn ngữ nhỏ, chỉ dùng để phát hiện ngôn ngữ vi/en.
"""

import hashlib
import json
import sys
import urllib.request
from pathlib import Path

TARGET = Path(__file__).resolve().parent.parent / "models" / "stt"

MODELS = {
    "faster-distil-whisper-large-v3": {
        "repo": "Systran/faster-distil-whisper-large-v3",
        "revision": "c3058b475261292e64a0412df1d2681c06260fab",
        "license": "MIT",
        "files": {
            "config.json": ("blob", "499468d516090aee836412556ca759be4e9e73f7"),
            "model.bin": ("sha256", "b79368e19b6623813609431a6e5ee309a71506701ebc49fd7820e692dec7c5f5"),
            "preprocessor_config.json": ("blob", "931c77a740890c46365c7ae0c9d350ba3cca908f"),
            "tokenizer.json": ("blob", "3a5e2ba63acdcac9a19ba56cf9bd27f185bfff61"),
            "vocabulary.json": ("blob", "0adcd01e7c237205d593b707e66dd5d7bc785d2d"),
        },
    },
    "faster-whisper-base": {
        "repo": "Systran/faster-whisper-base",
        "revision": "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66",
        "license": "MIT",
        "files": {
            "config.json": ("blob", "867cf1a0fece1394e01d55e287ba2f09a577c046"),
            "model.bin": ("sha256", "d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9"),
            "tokenizer.json": ("blob", "7818adb6de9fa3064d3ff81226fdd675be1f6344"),
            "vocabulary.txt": ("blob", "c9074644d9d1205686f16d411564729461324b75"),
        },
    },
}


# Ứng viên chỉ dùng để so sánh ở bước E2 (không cần cho việc chạy service). Tải bằng: stt_models_fetch.py --candidates
CANDIDATES = {
    "faster-whisper-small.en": {
        "repo": "Systran/faster-whisper-small.en",
        "revision": "d1d751a5f8271d482d14ca55d9e2deeebbae577f",
        "license": "MIT",
        "files": {
            "config.json": ("blob", "ced3fd5bbb3e9f7664658065d2d36164712cf1d5"),
            "model.bin": ("sha256", "62b2a45b05ee59acb4a5341b33ee35e041395d378d418a18acfe4c9e768ee37a"),
            "tokenizer.json": ("blob", "15d7bdf9ba25718ca2504eec6a8f02bc55af0a6a"),
            "vocabulary.txt": ("blob", "ee695b8d3e3c10d488304e04468efec4ca27554a"),
        },
    },
    "faster-whisper-medium.en": {
        "repo": "Systran/faster-whisper-medium.en",
        "revision": "a29b04bd15381511a9af671baec01072039215e3",
        "license": "MIT",
        "files": {
            "config.json": ("blob", "094bf1535b71e750d2c721808455dbb34237db98"),
            "model.bin": ("sha256", "11b220779aea4c6f3ce9d2549c8a95ea869ed84066864b999531ef53e594fe5b"),
            "tokenizer.json": ("blob", "15d7bdf9ba25718ca2504eec6a8f02bc55af0a6a"),
            "vocabulary.txt": ("blob", "ee695b8d3e3c10d488304e04468efec4ca27554a"),
        },
    },
    "faster-whisper-large-v3-turbo": {
        "repo": "dropbox-dash/faster-whisper-large-v3-turbo",
        "revision": "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf",
        "license": "MIT",
        "files": {
            "config.json": ("blob", "0351d1d6870005e865747b781b5d7c23ea0459cd"),
            "model.bin": ("sha256", "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da"),
            "preprocessor_config.json": ("blob", "931c77a740890c46365c7ae0c9d350ba3cca908f"),
            "tokenizer.json": ("blob", "17456db595adc78a973f97d69d8cb50bc87c0b1c"),
            "vocabulary.json": ("blob", "0adcd01e7c237205d593b707e66dd5d7bc785d2d"),
        },
    },
}


def checksum(path: Path, kind: str) -> str:
    """SHA-256 của nội dung, hoặc SHA-1 kiểu git blob (``blob <size>\\0`` + nội dung) như Hugging Face công bố."""
    digest = hashlib.sha256() if kind == "sha256" else hashlib.sha1(f"blob {path.stat().st_size}\0".encode())
    with path.open("rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def fetch(name: str, spec: dict) -> dict:
    folder = TARGET / name
    folder.mkdir(parents=True, exist_ok=True)
    record = {"repo": spec["repo"], "revision": spec["revision"], "license": spec["license"], "files": {}}
    for filename, (kind, expected) in spec["files"].items():
        path = folder / filename
        if not (path.is_file() and checksum(path, kind) == expected):
            url = f"https://huggingface.co/{spec['repo']}/resolve/{spec['revision']}/{filename}"
            print(f"downloading {url}", flush=True)
            partial = path.with_suffix(path.suffix + ".part")
            with urllib.request.urlopen(url, timeout=60) as response, partial.open("wb") as out:
                while chunk := response.read(1 << 20):
                    out.write(chunk)
            actual = checksum(partial, kind)
            if actual != expected:
                partial.unlink()
                raise SystemExit(f"{name}/{filename}: {kind} {actual} does not match the expected {expected}")
            partial.replace(path)
        record["files"][filename] = {kind: expected, "bytes": path.stat().st_size}
        print(f"ok  {name}/{filename}", flush=True)
    return record


def main() -> int:
    models = MODELS | (CANDIDATES if "--candidates" in sys.argv[1:] else {})
    path = TARGET / "PROVENANCE.json"
    provenance = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    provenance |= {name: fetch(name, spec) for name, spec in models.items()}
    path.write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
    print(f"models ready in {TARGET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
