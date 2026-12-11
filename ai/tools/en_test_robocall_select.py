"""E4: chọn robocall đại diện (một cuộc mỗi nhóm nội dung) từ Robocall Audio Dataset và tải audio của chúng.

Chạy trên host, từ thư mục ai:  py -3 tools/en_test_robocall_select.py
Nhóm: Jaccard trên 5-gram từ của transcript (transcript của tác giả dataset, Whisper medium) >= 0.5, gom tham lam
theo thứ tự trong metadata.csv. Mỗi nhóm lấy cuộc đầu tiên. Kết quả: data/raw/nlp_en/robocall/selected.json và
data/raw/nlp_en/robocall/audio/<file>.wav (SHA-256 ghi trong selected.json).
"""

import csv
import hashlib
import json
import re
import sys
import urllib.request
from pathlib import Path

RAW = Path(__file__).resolve().parent.parent / "data" / "raw" / "nlp_en" / "robocall"
REV = "5aa6f3bfa8563ce8c1c75ebf8a2271e6ff6b4272"
BASE = f"https://raw.githubusercontent.com/wspr-ncsu/robocall-audio-dataset/{REV}/"


def shingles(text: str, n: int = 5) -> set[str]:
    words = re.sub(r"[^a-z ]", " ", text.lower()).split()
    return {" ".join(words[i:i + n]) for i in range(max(1, len(words) - n + 1))}


def clusters(rows: list[dict]) -> list[list[int]]:
    sets = [shingles(r["transcript"]) for r in rows]
    groups: list[list[int]] = []
    for index, current in enumerate(sets):
        for group in groups:
            first = sets[group[0]]
            if len(current & first) / max(1, len(current | first)) >= 0.5:
                group.append(index)
                break
        else:
            groups.append([index])
    return groups


def main() -> int:
    csv.field_size_limit(10 ** 9)
    rows = [r for r in csv.DictReader(open(RAW / "metadata.csv", encoding="utf-8")) if r["language"] == "en"]
    selected = []
    (RAW / "audio").mkdir(exist_ok=True)
    for number, group in enumerate(clusters(rows)):
        row = rows[group[0]]
        target = RAW / "audio" / Path(row["file_name"]).name
        if not target.is_file():
            with urllib.request.urlopen(BASE + urllib.request.quote(row["file_name"]), timeout=120) as response:
                target.write_bytes(response.read())
        selected.append({"id": f"robocall-{Path(row['file_name']).stem}", "cluster": number,
                         "cluster_size": len(group), "file_name": row["file_name"],
                         "audio_sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                         "transcript_dataset": row["transcript"].strip(), "case_details": row["case_details"]})
    (RAW / "selected.json").write_text(json.dumps(selected, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(rows)} English calls -> {len(selected)} clusters")
    return 0


if __name__ == "__main__":
    sys.exit(main())
