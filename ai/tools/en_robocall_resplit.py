"""Chia lại robocall thật theo kịch bản (user duyệt 2026-12-08, sau bước E7).

Trước đây (E4) cả 243 kịch bản robocall đều nằm trong test_real_calls_en.jsonl (mỗi kịch bản một cuộc), còn 1.135 cuộc
khác là bản sao cùng kịch bản nên không dùng được để chỉnh luật. Script này:

1. gom lại kịch bản đúng như tools/en_test_robocall_select.py (Jaccard 5-gram >= 0.5, tham lam theo metadata.csv);
2. chia các kịch bản đã gán nhãn P/N (bỏ X) làm hai nửa theo seed cố định, phân tầng theo loại (type) của nhãn:
   nửa "tune" (mọi cuộc của kịch bản đó) -> data/processed/tune_en_robocall_real.jsonl (chỉ để chỉnh luật / chọn model,
   KHÔNG train); nửa "test" giữ lại trong test_real_calls_en.jsonl;
3. bỏ mọi cuộc ở phần tune giống >= 0.5 (Jaccard 5-gram) với bất kỳ robocall nào còn ở test;
4. lưu bản test cũ vào data/processed/archive/, ghi SHA-256 mới và lịch sử thay đổi vào MANIFEST_en_test.json.

Chạy một lần, từ thư mục ai:  python -m tools.en_robocall_resplit   (--force để chạy lại khi đã chia)
Script ghi test_real_calls_en.jsonl.new; sau đó trên host bỏ thuộc tính chỉ-đọc của file test, thay bằng file .new rồi
đặt lại chỉ-đọc (MANIFEST đã ghi SHA-256 của nội dung mới).
"""

import csv
import hashlib
import json
import random
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

from tools.en_test_build import mask_phones
from tools.en_test_robocall_select import clusters, shingles

RAW = Path("data/raw/nlp_en/robocall")
OUT = Path("data/processed")
TEST = OUT / "test_real_calls_en.jsonl"
TUNE = OUT / "tune_en_robocall_real.jsonl"
MANIFEST = OUT / "MANIFEST_en_test.json"
SEED = 20261209
SIMILAR = 0.5


def jaccard(a: set, b: set) -> float:
    return len(a & b) / max(1, len(a | b))


def main(argv: list[str]) -> int:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if any(r.get("change") == "robocall_resplit" for r in manifest.get("revisions", [])) and "--force" not in argv:
        raise SystemExit("robocall split already done (see MANIFEST revisions); use --force to redo")
    if hashlib.sha256(TEST.read_bytes()).hexdigest() != manifest["files"][TEST.name]["sha256"]:
        raise SystemExit("test_real_calls_en.jsonl does not match the manifest, stopping")

    csv.field_size_limit(10 ** 9)
    rows = [r for r in csv.DictReader(open(RAW / "metadata.csv", encoding="utf-8")) if r["language"] == "en"]
    groups = clusters(rows)
    selected = json.loads((RAW / "selected.json").read_text(encoding="utf-8"))
    labels = {l["id"]: l for l in json.loads((RAW / "labels_claude.json").read_text(encoding="utf-8"))["labels"]}
    stt = {json.loads(l)["id"]: json.loads(l) for l in (RAW / "transcripts_whisper_en.jsonl").open(encoding="utf-8")}
    if len(groups) != len(selected):
        raise SystemExit(f"cluster count {len(groups)} != selected.json {len(selected)}: metadata or method changed")

    # Phân tầng theo loại kịch bản, rồi xen kẽ tune/test trong mỗi loại sau khi xáo theo seed.
    rng = random.Random(SEED)
    by_type = defaultdict(list)
    for number, item in enumerate(selected):
        label = labels[item["id"]]
        if label["label"] != "X":
            by_type[(label["label"], label["type"])].append(number)
    part = {}
    flip = 0
    for key in sorted(by_type):
        numbers = sorted(by_type[key])
        rng.shuffle(numbers)
        for number in numbers:
            part[number] = "tune" if flip % 2 == 0 else "test"
            flip += 1

    test_rows = [json.loads(l) for l in TEST.read_text(encoding="utf-8").splitlines() if l.strip()]
    id_to_cluster = {item["id"]: number for number, item in enumerate(selected)}
    kept = [r for r in test_rows if r["source"] != "robocall" or part[id_to_cluster[r["id"]]] == "test"]
    test_robocall = [r for r in kept if r["source"] == "robocall"]
    test_shingles = [shingles(r["text_plain"]) for r in test_robocall]
    test_shingles += [shingles(selected[id_to_cluster[r["id"]]]["transcript_dataset"]) for r in test_robocall]

    tune, dropped = [], Counter()
    for number, members in enumerate(groups):
        if part.get(number) != "tune":
            continue
        label = labels[selected[number]["id"]]
        for index in members:
            source = rows[index]
            call_id = f"robocall-{Path(source['file_name']).stem}"
            is_representative = index == members[0]
            text = stt[call_id]["text"] if is_representative and call_id in stt else source["transcript"].strip()
            text, masked = mask_phones(" ".join(text.split()))
            if len(text.split()) < 5:
                dropped["too_short"] += 1
                continue
            own = shingles(text)
            if any(jaccard(own, other) >= SIMILAR for other in test_shingles):
                dropped["similar_to_test_robocall"] += 1
                continue
            tune.append({"id": call_id, "source": "robocall", "domain": "call", "type": label["type"],
                         "label": int(label["label"] == "P"), "label_name": "PHISHING" if label["label"] == "P" else "NORMAL",
                         "synthetic": False, "rule_tuned": True, "language": "en", "cluster": f"robocall-campaign-{number}",
                         "text": text, "text_plain": text, "phones_masked": masked, "monologue": True,
                         "transcript": stt[call_id]["model"] if is_representative and call_id in stt
                         else "Whisper medium (dataset authors)",
                         "label_annotator": "claude (not human); variants inherit the campaign label",
                         "use": "rule tuning and model selection only; never training"})
    seen = set()
    tune = [r for r in tune if not (r["text_plain"].lower() in seen or seen.add(r["text_plain"].lower()))]

    archive = OUT / "archive"
    archive.mkdir(exist_ok=True)
    for source, target in ((TEST, archive / "test_real_calls_en.v1.jsonl"), (MANIFEST, archive / "MANIFEST_en_test.v1.json")):
        # Bản lưu đã có (lần chạy trước bị dừng) thì phải giống hệt bản hiện tại; không ghi đè.
        if target.exists():
            if target.read_bytes() != source.read_bytes():
                raise SystemExit(f"{target} exists and differs from {source}, stopping")
        else:
            shutil.copyfile(source, target)
    # Tập test đóng băng mang thuộc tính chỉ-đọc: ghi ra file .new, bước thay file làm trên host (xem docstring).
    new_test = TEST.with_name(TEST.name + ".new")
    new_test.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in kept), encoding="utf-8")
    TUNE.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in sorted(tune, key=lambda r: r["id"])),
                    encoding="utf-8")

    entry = manifest["files"][TEST.name]
    entry.update({"sha256": hashlib.sha256(new_test.read_bytes()).hexdigest(), "samples": len(kept),
                  "labels": dict(Counter(r["label_name"] for r in kept))})
    by_source = defaultdict(Counter)
    for r in kept:
        by_source[r["source"]][r["label_name"]] += 1
    entry["by_source"] = {s: dict(c) for s, c in sorted(by_source.items())}
    entry["mean_words"] = round(sum(len(r["text_plain"].split()) for r in kept) / len(kept), 1)
    campaigns = Counter(part.values())
    manifest.setdefault("revisions", []).append({
        "date": "2026-12-08", "change": "robocall_resplit", "approved_by": "user (2026-12-08, chose 'split the campaigns')",
        "reason": "rule-engine recall on real robocalls was low and no real robocall outside the test set could be used "
                  "without leakage (all 243 campaigns were in the test set)",
        "seed": SEED, "campaigns": {"tune": campaigns["tune"], "test": campaigns["test"]},
        "tune_file": TUNE.name, "tune_sha256": hashlib.sha256(TUNE.read_bytes()).hexdigest(), "tune_rows": len(tune),
        "tune_dropped": dict(dropped), "similarity_check": f"Jaccard on word 5-grams >= {SIMILAR} with any test robocall",
        "archived": ["archive/test_real_calls_en.v1.jsonl", "archive/MANIFEST_en_test.v1.json"],
        "note": "Results on test_real_calls_en before this date (rule_eval_en_test*.json) are on the old file and are not "
                "directly comparable. Claude had read 10 sampled errors of the old test set before the split."})
    MANIFEST.write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"campaigns": dict(campaigns), "test_rows": len(kept), "test_robocall": len(test_robocall),
                      "tune_rows": len(tune), "tune_labels": dict(Counter(r["label_name"] for r in tune)),
                      "tune_campaigns": len({r["cluster"] for r in tune}), "dropped": dict(dropped)}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
