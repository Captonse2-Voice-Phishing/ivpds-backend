"""Tải / ghi nguồn gốc dữ liệu R3 (docs/PLAN_EN_R3.md, bước R1): cuộc gọi BÌNH THƯỜNG tự nhiên.

Chạy trên máy host, từ thư mục ``ai``:  py -3 tools/nlp_en_r3_fetch.py

- swda: Switchboard Dialog Act Corpus, tải ``swda.zip`` từ GitHub cgpotts/swda theo commit cố định. Train + validation.
- callfriend_talkbank: CallFriend English (eng-n, eng-s), user tải tay từ TalkBank (cần đăng nhập) vào
  data/raw/nlp_en/. Công cụ chuyển vào data/raw/nlp_en/callfriend_talkbank/ rồi ghi SHA-256. CHỈ làm test.

User duyệt cả hai ngày 2026-12-10 (``APPROVE 1 + 2``). Dữ liệu không vào git, không phát tán.
"""

import json
import shutil
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tools.nlp_en_fetch import PROVENANCE, ROOT, download, sha256  # noqa: E402

APPROVED = "2026-12-10"
SWDA_COMMIT = "3baa1fe49ebfa0fdb340eb6f69ee770836901cd9"


def zip_summary(path: Path) -> dict:
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
    return {"members": len(names), "transcripts": sum(name.endswith((".cha", ".utt.csv")) for name in names)}


def main() -> int:
    provenance = json.loads(PROVENANCE.read_text(encoding="utf-8"))

    folder = ROOT / "swda"
    folder.mkdir(parents=True, exist_ok=True)
    url = f"https://github.com/cgpotts/swda/raw/{SWDA_COMMIT}/swda.zip"
    target = folder / "swda.zip"
    digest = download(url, target, None)
    provenance["swda"] = {
        "url": "https://github.com/cgpotts/swda", "revision": SWDA_COMMIT,
        "license": "CC BY-NC-SA 3.0 (data, per dataset card / HF cgpotts/swda); repository code GPL-2.0",
        "source": "Switchboard-1 Telephone Speech Corpus Release 2 (LDC97S62), Switchboard Dialog Act Corpus (Jurafsky, "
                  "Shriberg, Biasca 1997; Potts)",
        "transcript": "human transcripts with disfluency markup", "synthetic": False, "role": "train+validation",
        "label_mapping": "all conversations NORMAL (consenting volunteers, assigned everyday topics)",
        "files": {"swda.zip": {"url": url, "sha256": digest, "bytes": target.stat().st_size, **zip_summary(target)}},
        "approved": APPROVED, "use": "English NLP model R3: natural NORMAL phone conversations (PLAN_EN_R3 R1)",
    }

    folder = ROOT / "callfriend_talkbank"
    folder.mkdir(parents=True, exist_ok=True)
    files = {}
    for name in ("eng-n.zip", "eng-s.zip"):
        target = folder / name
        if not target.is_file():
            source = ROOT / name
            if not source.is_file():
                raise SystemExit(f"missing {name}: download https://talkbank.org/data/ca/CallFriend/{name[:-4]}?f=zip "
                                 f"(TalkBank login) to {folder}")
            shutil.move(source, target)
        files[name] = {"url": f"https://talkbank.org/data/ca/CallFriend/{name[:-4]}?f=zip", "sha256": sha256(target),
                       "bytes": target.stat().st_size, "downloadedBy": "user (TalkBank login)", **zip_summary(target)}
    provenance["callfriend_talkbank"] = {
        "url": "https://talkbank.org/ca/access/CallFriend/", "license":
            "TalkBank (Creative Commons; cite doi:10.21415/T5B61M, doi:10.21415/T5S880, LDC96S46, LDC96S47)",
        "transcript": "human CA-CHAT transcripts", "synthetic": False, "role": "test only (never train)",
        "label_mapping": "all calls NORMAL (personal calls to family/friends)",
        "files": files, "approved": APPROVED,
        "use": "English NLP model R3: new frozen test of real personal calls (PLAN_EN_R3 R1)",
    }
    PROVENANCE.write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: provenance[key]["files"] for key in ("swda", "callfriend_talkbank")}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
