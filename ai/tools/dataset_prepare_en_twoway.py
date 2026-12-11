"""T4 (docs/PLAN_EN_TWOWAY_DATA.md): ghép dữ liệu hai chiều thật (T3) vào dataset tiếng Anh mà KHÔNG chia lại dữ liệu cũ.

Không chạy lại tools/dataset_prepare_en.py: script đó đánh số cụm và xáo trộn trên toàn bộ dữ liệu, nên thêm mẫu mới sẽ làm
xê dịch split của dữ liệu cũ và hỏng phép so sánh với model E8. Ở đây:
- train_en.jsonl / validation_en.jsonl giữ nguyên từng byte (kiểm SHA-256 với AUDIT_en.json, dừng nếu lệch);
- train_en_r2.jsonl = train_en + phần train của dữ liệu mới + bản "viết thường, bỏ dấu câu" của một số cuộc NORMAL thật;
- validation_en_twoway_real.jsonl = phần validation của dữ liệu mới (không bao giờ vào train);
- AUDIT_en_twoway.json: số liệu, hash, danh sách cụm của validation, kiểm tra rò rỉ.

Chia theo cụm, seed 20261209:
- rivalcults: theo video, khoảng 20% số dòng vào validation;
- uci_beatscams: theo kịch bản (27); chọn kịch bản cho validation sao cho mỗi kiểu cớ (pretext 1-3) có ít nhất 1 kịch bản và
  tổng khoảng 20% số cuộc;
- sumitkant: theo cuộc; 2 cuộc PHISHING và 2 cuộc NORMAL vào validation.

Chạy từ thư mục ai: docker run --rm -v "$PWD:/work" -w /work ivpds/ai:dev python -m tools.dataset_prepare_en_twoway
    ... --verify   (đọc lại file đã ghi, so hash và số liệu với AUDIT_en_twoway.json)
"""

import hashlib
import json
import random
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

from tools.en_test_build import near_duplicate_pairs, sha256_text
from tools.en_twoway_clean import RAW, xlsx_rows

OUT = Path("data/processed")
NEW = RAW / "twoway_clean.jsonl"
MANIFEST = OUT / "MANIFEST_en_test.json"
AUDIT_OLD = OUT / "AUDIT_en.json"
AUDIT = OUT / "AUDIT_en_twoway.json"
TRAIN_OUT = OUT / "train_en_r2.jsonl"
VALID_OUT = OUT / "validation_en_twoway_real.jsonl"
SEED = 20261209
SHARE = 0.20
SUMITKANT_VALIDATION_CALLS = 2
# Nguồn NORMAL thật dùng để tạo bản viết thường (mục "chống mẹo" của T4).
LOWERCASE_SOURCES = ("aixblock_callcenter", "harper_valley", "natcs_dstc11")
FROZEN = ("test_real_calls_en.jsonl", "validation_en_context.jsonl", "test_en_context.jsonl", "test_en_native_synth.jsonl")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]


def check_inputs() -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    for name in FROZEN:
        if sha256_file(OUT / name) != manifest["files"][name]["sha256"]:
            raise SystemExit(f"{name}: SHA-256 does not match MANIFEST_en_test.json, stopping")
    old = json.loads(AUDIT_OLD.read_text(encoding="utf-8"))["files"]
    for name in ("train_en.jsonl", "validation_en.jsonl"):
        if sha256_file(OUT / name) != old[name]:
            raise SystemExit(f"{name}: SHA-256 does not match AUDIT_en.json (E6/E8 data changed), stopping")


def pick_share(clusters: dict[str, int], rng: random.Random) -> set[str]:
    """Chọn ngẫu nhiên các cụm tới khi đạt khoảng SHARE tổng số dòng."""
    order = sorted(clusters)
    rng.shuffle(order)
    total, taken, chosen = sum(clusters.values()), 0, set()
    for c in order:
        if taken >= SHARE * total:
            break
        chosen.add(c)
        taken += clusters[c]
    return chosen


def pick_uci(rows: list[dict], rng: random.Random) -> set[str]:
    root = next((RAW / "uci_beatscams" / "extracted").glob("study-*"))
    pretext = {r["Script Number"]: r["Pretext Number"] for r in xlsx_rows(root / "ScriptInfo.xlsx")}
    calls = Counter(r["cluster_key"] for r in rows)
    by_pretext = defaultdict(list)
    for cluster in sorted(calls):
        by_pretext[pretext[cluster.removeprefix("uci-script-")]].append(cluster)
    chosen = {rng.choice(by_pretext[p]) for p in sorted(by_pretext)}
    rest = sorted(set(calls) - chosen)
    rng.shuffle(rest)
    for cluster in rest:
        if sum(calls[c] for c in chosen) >= SHARE * sum(calls.values()):
            break
        chosen.add(cluster)
    return chosen


def pick_sumitkant(rows: list[dict], rng: random.Random) -> set[str]:
    chosen = set()
    for label in ("PHISHING", "NORMAL"):
        calls = sorted({r["cluster_key"] for r in rows if r["label_name"] == label})
        chosen |= set(rng.sample(calls, SUMITKANT_VALIDATION_CALLS))
    return chosen


def to_row(r: dict) -> dict:
    """Cùng dạng với các dòng của train_en (tools/dataset_prepare_en.py: make_row + finalize)."""
    return {"id": r["id"], "source": r["source"], "domain": "call", "type": r["type"], "label": r["label"],
            "label_name": r["label_name"], "synthetic": False, "rule_tuned": False, "language": "en",
            "text": r["text"], "text_plain": r["text_plain"], "phones_masked": r["phones_masked"],
            "cluster": "tw-" + r["cluster_key"], "split_from_vi": None, "transcript": r["transcript"],
            "source_meta": r["meta"]}


def lowercase_copy(row: dict) -> dict:
    """Bản viết thường, bỏ dấu câu (giống kiểu chữ của rivalcults). Cùng cụm với bản gốc nên luôn cùng split."""
    def flatten(text: str) -> str:
        return re.sub(r"\s+", " ", re.sub(r"[^\w\s']", " ", text.lower())).strip()
    return row | {"id": row["id"] + "-lc", "text": flatten(row["text_plain"]), "text_plain": flatten(row["text_plain"]),
                  "augmentation": "lowercase_no_punctuation", "augmented_from": row["id"]}


def describe(rows: list[dict]) -> dict:
    words = sorted(len(r["text_plain"].split()) for r in rows)
    synthetic = sum(r["synthetic"] for r in rows)
    real_phishing = sum(1 for r in rows if not r["synthetic"] and r["label"] == 1)
    return {
        "total": len(rows), "real": len(rows) - synthetic, "synthetic": synthetic,
        "synthetic_percent": round(100 * synthetic / max(1, len(rows)), 1),
        "augmented_lowercase": sum(1 for r in rows if r.get("augmentation")),
        "labels": dict(sorted(Counter(r["label_name"] for r in rows).items())),
        "real_phishing": real_phishing,
        "phishing_synthetic_percent": round(100 * sum(1 for r in rows if r["synthetic"] and r["label"] == 1)
                                            / max(1, sum(r["label"] for r in rows)), 1),
        "by_source_label": {f"{s}/{l}": n for (s, l), n in sorted(Counter((r["source"], r["label_name"]) for r in rows).items())},
        "words": {"min": words[0], "median": statistics.median(words), "p95": words[int(0.95 * (len(words) - 1))],
                  "max": words[-1]} if words else {},
        "clusters": len({r["cluster"] for r in rows}),
    }


def build() -> dict:
    check_inputs()
    rng = random.Random(SEED)
    new = read(NEW)
    by_source = defaultdict(list)
    for r in new:
        by_source[r["source"]].append(r)
    validation_clusters = {
        "rivalcults": pick_share(Counter(r["cluster_key"] for r in by_source["rivalcults"]), rng),
        "uci_beatscams": pick_uci(by_source["uci_beatscams"], rng),
        "sumitkant": pick_sumitkant(by_source["sumitkant"], rng),
    }
    chosen = set().union(*validation_clusters.values())
    new_train = [to_row(r) for r in new if r["cluster_key"] not in chosen]
    new_valid = [to_row(r) for r in new if r["cluster_key"] in chosen]

    # Cặp gần trùng nằm ở hai phía (khác cụm): chuyển mẫu validation sang train để không rò rỉ.
    cross = near_duplicate_pairs([r["text_plain"] for r in new_train], [r["text_plain"] for r in new_valid])
    moved_ids = sorted({new_valid[j]["id"] for _, j, _ in cross})
    moved_clusters = {r["cluster"] for r in new_valid if r["id"] in moved_ids}
    new_train += [r for r in new_valid if r["cluster"] in moved_clusters]
    new_valid = [r for r in new_valid if r["cluster"] not in moved_clusters]

    old_train = read(OUT / "train_en.jsonl")
    old_valid = read(OUT / "validation_en.jsonl")
    # Bản viết thường: số lượng bằng số dòng rivalcults trong phần train mới, lấy từ NORMAL thật của train cũ.
    n_lower = sum(1 for r in new_train if r["source"] == "rivalcults")
    pool = sorted((r for r in old_train if r["source"] in LOWERCASE_SOURCES and r["label"] == 0 and not r["synthetic"]),
                  key=lambda r: r["id"])
    lowered = [lowercase_copy(r) for r in rng.sample(pool, n_lower)]

    train = sorted(old_train + new_train + lowered, key=lambda r: r["id"])
    valid = sorted(new_valid, key=lambda r: r["id"])
    ids = [r["id"] for r in train + valid + old_valid]
    if len(ids) != len(set(ids)):
        raise SystemExit("duplicate ids across train_en_r2 / validation_en_twoway_real / validation_en")
    shared = {r["cluster"] for r in train} & {r["cluster"] for r in valid}
    if shared:
        raise SystemExit(f"clusters in both train_en_r2 and validation_en_twoway_real: {len(shared)}")

    TRAIN_OUT.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in train), encoding="utf-8")
    VALID_OUT.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in valid), encoding="utf-8")

    # Rò rỉ: các tập đóng băng / chỉnh luật với phần dữ liệu mới, và validation mới với toàn bộ train_en_r2.
    guarded = []
    for name in FROZEN + ("tune_en_robocall_real.jsonl", "validation_en_robocall.jsonl", "validation_en.jsonl"):
        guarded += [r["text_plain"] for r in read(OUT / name)]
    new_texts = [r["text_plain"] for r in new_train + new_valid]
    leak_guarded = len(near_duplicate_pairs(guarded, new_texts))
    leak_valid_train = len(near_duplicate_pairs([r["text_plain"] for r in valid], [r["text_plain"] for r in train]))
    exact_valid_train = len({sha256_text(r["text_plain"].lower()) for r in valid}
                            & {sha256_text(r["text_plain"].lower()) for r in train})
    audit = {
        "created": "2026-12-09", "tool": "tools/dataset_prepare_en_twoway.py", "seed": SEED,
        "inputs": {"twoway_clean.jsonl": sha256_file(NEW), "train_en.jsonl": sha256_file(OUT / "train_en.jsonl"),
                   "validation_en.jsonl (unchanged, not written)": sha256_file(OUT / "validation_en.jsonl"),
                   "frozen_test_sha256_checked": True},
        "files": {TRAIN_OUT.name: sha256_file(TRAIN_OUT), VALID_OUT.name: sha256_file(VALID_OUT)},
        "validation_clusters": {k: sorted(v) for k, v in validation_clusters.items()},
        "moved_to_train_cross_split_near_duplicate": moved_ids,
        "lowercase_copies": {"count": len(lowered), "sources": LOWERCASE_SOURCES,
                             "from_ids": sorted(r["augmented_from"] for r in lowered)},
        "splits": {"train_en_r2": describe(train), "validation_en_twoway_real": describe(valid),
                   "new_rows_in_train": describe(new_train), "train_en (E8, unchanged)": describe(old_train)},
        "checks": {"near_duplicate_new_vs_guarded_sets": leak_guarded,
                   "near_duplicate_validation_twoway_vs_train_r2": leak_valid_train,
                   "exact_duplicate_validation_twoway_vs_train_r2": exact_valid_train,
                   "clusters_shared_train_r2_validation_twoway": 0},
    }
    AUDIT.write_text(json.dumps(audit, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return audit


def verify() -> int:
    audit = json.loads(AUDIT.read_text(encoding="utf-8"))
    problems = [f"{name}: SHA-256 changed" for name, digest in audit["files"].items() if sha256_file(OUT / name) != digest]
    check_inputs()
    for name, key in ((TRAIN_OUT, "train_en_r2"), (VALID_OUT, "validation_en_twoway_real")):
        again = describe(read(name))
        for field in ("total", "real", "synthetic", "labels", "by_source_label", "clusters"):
            if again[field] != audit["splits"][key][field]:
                problems.append(f"{key}.{field}: {again[field]} != {audit['splits'][key][field]}")
    print(json.dumps({"verified": not problems, "problems": problems}))
    return 1 if problems else 0


def main(argv: list[str]) -> int:
    if "--verify" in argv:
        return verify()
    audit = build()
    show = {k: audit["splits"][k] for k in audit["splits"]}
    print(json.dumps({"splits": show, "checks": audit["checks"], "validation_clusters": audit["validation_clusters"],
                      "moved": audit["moved_to_train_cross_split_near_duplicate"],
                      "lowercase_copies": audit["lowercase_copies"]["count"]}, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
