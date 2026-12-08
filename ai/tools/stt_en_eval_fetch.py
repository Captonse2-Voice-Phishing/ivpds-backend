"""Tải audio tiếng Anh có transcript chuẩn để đo WER cho bước E2 (docs/PLAN_ENGLISH_SUPPORT.md).

Chạy trên máy host, từ thư mục ``ai``:  py -3 tools/stt_en_eval_fetch.py   (hoặc python3 trên Linux/macOS)

Chỉ dùng thư viện chuẩn. Kết quả nằm ở data/raw/stt_en/ (không vào git). Mỗi file tải theo đúng commit đã ghi và được
kiểm SHA-256 (file của Hugging Face) hoặc được ghi SHA-256 lúc tải (zip của GitHub, không có checksum công bố).
Dữ liệu này CHỈ dùng để đo độ chính xác nhận dạng giọng nói; không dùng để train và không dùng làm tập test NLP (E4).
Các nguồn đã được user duyệt ngày 2026-12-08 (CLAUDE.md §15).

CallHome (Hugging Face talkbank/callhome) cần token Hugging Face của user ở ~/.cache/huggingface/token và đã chấp nhận
điều khoản của dataset. Transcript CallHome lấy từ TalkBank (cần đăng nhập TalkBank), user tải tay vào
data/raw/stt_en/callhome_talkbank/.
"""

import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "data" / "raw" / "stt_en"
HF = "https://huggingface.co/datasets"

SOURCES = {
    "harper_valley": {
        "license": "CC-BY-4.0",
        "url": "https://github.com/cricketclub/gridspace-stanford-harper-valley",
        "files": [("https://codeload.github.com/cricketclub/gridspace-stanford-harper-valley/zip/"
                   "0bd721e877c4a85d8c13ff837e68661ea6200a98", "harper_valley.zip", None)],
    },
    "earnings22": {
        "license": "CC-BY-SA-4.0",
        "url": "https://github.com/revdotcom/speech-datasets/tree/main/earnings22",
        "revision": "0a034f9ed86d33a3859d9025d3e621cf243773ab",
        "repo": "distil-whisper/earnings22",
        "files": [
            ("chunked/test-00000-of-00038-6f4f182bdbb6f186.parquet", None,
             "2e208c1a7635969d41f938341bf573f789f266f2af307bc4c41c2b6dfac3ba57"),
            ("chunked/test-00010-of-00038-060854d670222f19.parquet", None,
             "caa635643e1251055d3b21ad561da0bbe17662a8a45e871460f8465b7127707a"),
        ],
    },
    "ami": {
        "license": "CC-BY-4.0",
        "url": "https://huggingface.co/datasets/edinburghcstr/ami",
        "revision": "46f28f2503e2ec48f8867a84eef356c70476beab",
        "repo": "edinburghcstr/ami",
        "files": [
            ("ihm/test-00000-of-00004.parquet", "ihm-test-00000-of-00004.parquet",
             "d95920dccc6924c15215239461bf5d1152fe07c9c61add073bd12da26dd602e0"),
            ("sdm/test-00000-of-00004.parquet", "sdm-test-00000-of-00004.parquet",
             "90eaf6b410dff4ab03a90af0ed6377c7e0947df55d08645382d4f5e36fd8a864"),
        ],
    },
    "librispeech": {
        "license": "CC-BY-4.0",
        "url": "https://www.openslr.org/12",
        "revision": "71cacbfb7e2354c4226d01e70d77d5fca3d04ba1",
        "repo": "openslr/librispeech_asr",
        "files": [
            ("all/test.clean/0000.parquet", "test_clean.parquet",
             "7113aa4c3cf963fb54697145719a7725f984c8836d1c494a554cbb9f1a017df0"),
            ("all/test.other/0000.parquet", "test_other.parquet",
             "38e0c86a8104585c577badd707ca4331e20fa2c645f46180af0b7bcdecff9249"),
        ],
    },
    "peoples_speech": {
        "license": "CC-BY / CC-BY-SA (per sample)",
        "url": "https://huggingface.co/datasets/MLCommons/peoples_speech",
        "revision": "f10597c5d3d3a63f8b6827701297c3afdf178272",
        "repo": "MLCommons/peoples_speech",
        "files": [("clean/test-00000-of-00009.parquet", None,
                   "6cae812dd9f6a1e027ae7f672d7cb7c756253078d25b5d9eb4ae6171eb68fdf0")],
    },
    "callhome": {
        "license": "CC-BY-NC-SA-4.0 (non-commercial; cite LDC 1997 / TalkBank doi:10.21415/T5KP54)",
        "url": "https://huggingface.co/datasets/talkbank/callhome",
        "revision": "17c8a153215aa7c50b805078fd6284ba81c2fc47",
        "repo": "talkbank/callhome",
        "gated": True,
        "files": [("eng/data-00000-of-00005.parquet", None,
                   "57dc4b2e93f5555c0a09189ce92252485124e0815b54fe3bb02a722ad5c5c2ed")],
    },
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def hf_token() -> str | None:
    path = Path.home() / ".cache" / "huggingface" / "token"
    return path.read_text(encoding="utf-8").strip() if path.is_file() else None


def download(url: str, target: Path, expected: str | None, token: str | None) -> str:
    if target.is_file() and (expected is None or sha256(target) == expected):
        return sha256(target)
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"} if token else {})
    partial = target.with_suffix(target.suffix + ".part")
    print(f"downloading {url}", flush=True)
    started = time.time()
    with urllib.request.urlopen(request, timeout=120) as response, partial.open("wb") as out:
        while chunk := response.read(1 << 20):
            out.write(chunk)
    actual = sha256(partial)
    if expected is not None and actual != expected:
        partial.unlink()
        raise SystemExit(f"{target.name}: SHA-256 {actual} does not match {expected}")
    partial.replace(target)
    print(f"  {target.stat().st_size / 1e6:.0f} MB in {time.time() - started:.0f} s", flush=True)
    return actual


def main(selected: list[str]) -> int:
    provenance_path = ROOT / "PROVENANCE.json"
    provenance = json.loads(provenance_path.read_text(encoding="utf-8")) if provenance_path.is_file() else {}
    for name, spec in SOURCES.items():
        if selected and name not in selected:
            continue
        token = hf_token() if spec.get("gated") else None
        if spec.get("gated") and token is None:
            print(f"skip {name}: no Hugging Face token in ~/.cache/huggingface/token", file=sys.stderr)
            continue
        folder = ROOT / name
        folder.mkdir(parents=True, exist_ok=True)
        files = {}
        for remote, local, expected in spec["files"]:
            url = remote if remote.startswith("https://") else f"{HF}/{spec['repo']}/resolve/{spec['revision']}/{remote}"
            target = folder / (local or Path(remote).name)
            files[target.name] = {"url": url, "sha256": download(url, target, expected, token),
                                  "bytes": target.stat().st_size}
        provenance[name] = {k: v for k, v in spec.items() if k not in ("files", "gated")} | {
            "files": files, "approved": "2026-12-08", "use": "STT WER evaluation only (E2)"}
        provenance_path.write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
        print(f"ok  {name}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
