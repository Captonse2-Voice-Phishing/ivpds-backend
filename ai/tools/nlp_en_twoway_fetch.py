"""Tải 3 nguồn cuộc gọi lừa đảo hai chiều thật cho NLP Model tiếng Anh (bước T1, docs/PLAN_EN_TWOWAY_DATA.md).

Chạy trên máy host, từ thư mục ``ai``:  py -3 tools/nlp_en_twoway_fetch.py [tên nguồn ...]

Chỉ dùng thư viện chuẩn, dùng lại ``download``/``sha256`` của tools/nlp_en_fetch.py. Kết quả ở data/raw/nlp_en/<nguồn>/
(không vào git) và thêm mục vào data/raw/PROVENANCE_en.json. User duyệt ngày 2026-12-09 (CLAUDE.md §15).

- rivalcults: Kaggle, version 2 cố định (``datasetVersionNumber=2``). Kaggle nén zip lúc tải nên SHA-256 của zip được ghi
  lúc tải; SHA-256 của từng file CSV bên trong cũng được ghi.
- sumitkant: Hugging Face, commit cố định, kiểm SHA-256 LFS công bố.
- uci_beatscams: GitLab, commit cố định; tải archive zip của đúng commit đó.

Giải nén chỉ nhận đường dẫn nằm trong thư mục nguồn (chặn ``..`` và đường dẫn tuyệt đối).
"""

import hashlib
import json
import sys
import tarfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tools.nlp_en_fetch import PROVENANCE, ROOT, download, sha256  # noqa: E402

APPROVED = "2026-12-09"
LOCAL_ONLY = "local-only, non-commercial, no redistribution; user accepted license UNKNOWN on 2026-12-09"

SOURCES = {
    "rivalcults": {
        "role": "train", "synthetic": False, "license": "CC0: Public Domain (Kaggle)",
        "url": "https://www.kaggle.com/datasets/rivalcults/youtube-scam-phone-call-transcripts", "revision": "version 2",
        "transcript": "YouTube auto-captions, manually verified and amended by the dataset author",
        "note": "243 openings of scam calls from YouTube scam-baiting videos; PII removed by author",
        "files": [("https://www.kaggle.com/api/v1/datasets/download/rivalcults/youtube-scam-phone-call-transcripts"
                   "?datasetVersionNumber=2", None, "rivalcults_v2.zip")],
        "extract": "rivalcults_v2.zip",
    },
    "sumitkant": {
        "role": "train", "synthetic": False, "license": "UNKNOWN (no license, no dataset card)", "user_decision": LOCAL_ONLY,
        "repo": "sumitkant/scam-nonscam-youtube-calls", "revision": "3fc2cfac7b16e3f71fda66c7f0df997dc7af1e40",
        "transcript": "none (audio only); transcribed in T2 with the service STT",
        "files": [("NONSCAM.tar.gz", "ed90ec96c1e9bf8bd374ee282f909ffd534becefe821bc2a15f666438b42d7d6"),
                  ("SCAM.tar.gz", "e3d3bbbd82794a2be5a0e13ba7762d0d788f66702538b5fd7b5d048de328315d")],
        "extract": ("NONSCAM.tar.gz", "SCAM.tar.gz"),
    },
    "uci_beatscams": {
        "role": "train", "synthetic": False,
        "license": "UNKNOWN (no license file; README asks to cite Harris, Derakhshan, Carlsson, STAST 2021)",
        "user_decision": LOCAL_ONLY,
        "url": "https://gitlab.com/beatscams/study-on-scam-calls", "revision": "d28e016701b5a27305a5fc5a47f1ed0a3b43bd40",
        "transcript": "human transcripts (docx) by the study team",
        "note": "UCI study, NSF award #1813858: 27 attack scripts, live attackers calling students who consented "
                "to be attacked within 3 months; calls end with a study debrief that must be cut",
        "files": [("https://gitlab.com/api/v4/projects/beatscams%2Fstudy-on-scam-calls/repository/archive.zip"
                   "?sha=d28e016701b5a27305a5fc5a47f1ed0a3b43bd40", None, "uci_beatscams_d28e0167.zip")],
        "extract": "uci_beatscams_d28e0167.zip",
    },
}
HF = "https://huggingface.co/datasets"


def safe_target(folder: Path, member: str) -> Path:
    target = (folder / member).resolve()
    if not target.is_relative_to(folder.resolve()):
        raise SystemExit(f"refusing to extract outside {folder}: {member}")
    return target


def extract(archive: Path, folder: Path) -> list[str]:
    """Giải nén vào folder/extracted; trả về danh sách thư mục con cấp 2 của archive.

    Với sumitkant, SCAM.tar.gz và NONSCAM.tar.gz cùng giải nén vào my_folder/, nên nhãn của một cuộc gọi phải lấy từ
    archive chứa nó (danh sách này), không lấy từ tên thư mục.
    """
    out = folder / "extracted"
    marker = out / f".done-{archive.name}"
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as zf:
            members = zf.namelist()
            for member in members:
                safe_target(out, member)
            if not marker.is_file():
                out.mkdir(exist_ok=True)
                zf.extractall(out)
    else:
        with tarfile.open(archive) as tf:
            infos = tf.getmembers()
            members = [m.name for m in infos]
            for member in members:
                safe_target(out, member)
            if not marker.is_file():
                out.mkdir(exist_ok=True)
                tf.extractall(out, filter="data")
    marker.write_text("ok\n", encoding="utf-8")
    parts = (m.rstrip("/").split("/") for m in members)
    return sorted({"/".join(p[:2]) for p in parts if len(p) >= 2})


def text_hashes(folder: Path) -> dict[str, str]:
    """SHA-256 của các file dữ liệu dạng văn bản (csv, xlsx, md, docx) sau khi giải nén."""
    out = folder / "extracted"
    return {str(p.relative_to(out)).replace("\\", "/"): sha256(p) for p in sorted(out.rglob("*"))
            if p.is_file() and p.suffix.lower() in {".csv", ".xlsx", ".md", ".docx"}}


def main(selected: list[str]) -> int:
    provenance = json.loads(PROVENANCE.read_text(encoding="utf-8")) if PROVENANCE.is_file() else {}
    for name, spec in SOURCES.items():
        if selected and name not in selected:
            continue
        folder = ROOT / name
        folder.mkdir(parents=True, exist_ok=True)
        files = {}
        for entry in spec["files"]:
            if "repo" in spec:
                remote, expected = entry
                url, target = f"{HF}/{spec['repo']}/resolve/{spec['revision']}/{remote}", folder / remote
            else:
                url, expected, local = entry
                target = folder / local
            files[target.name] = {"url": url, "sha256": download(url, target, expected), "bytes": target.stat().st_size}
        archives = spec["extract"] if isinstance(spec["extract"], tuple) else (spec["extract"],)
        folders = {archive: extract(folder / archive, folder) for archive in archives}
        provenance[name] = {k: v for k, v in spec.items() if k not in ("files", "extract")} | {
            "files": files, "archive_folders": folders, "extracted_text_sha256": text_hashes(folder),
            "approved": APPROVED,
            "use": "English NLP model, two-way real scam calls (PLAN_EN_TWOWAY_DATA T1); role=" + spec["role"]}
        PROVENANCE.write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
        print(f"ok  {name}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
