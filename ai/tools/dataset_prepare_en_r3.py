"""R2–R3 của docs/PLAN_EN_R3.md: làm sạch SwDA + CallFriend, chia tập, kiểm rò rỉ, đóng băng test mới.

Không chia lại dữ liệu cũ:
- train_en_r2.jsonl, validation_en_twoway_real.jsonl và các tập test cũ giữ nguyên từng byte (kiểm SHA-256, lệch thì dừng);
- train_en_r3.jsonl = train_en_r2 + phần train của SwDA (cả cuộc gọi, nhãn NORMAL);
- validation_en_natural_normal.jsonl = phần validation của SwDA, chia THEO CHỦ ĐỀ (chủ đề của validation không có trong
  train, để model không được thưởng vì học "đúng chủ đề Switchboard = bình thường"). Mỗi cuộc lấy 250 từ đầu, giống cách
  CallHome được cắt trong test_real_calls_en (tools/en_test_build.py);
- test_en_callfriend.jsonl = CallFriend, CHỈ test, các đoạn 250 từ liên tiếp của mỗi cuộc (cụm = cuộc gọi). Đóng băng ngay
  bằng MANIFEST_en_test_r3.json.
- AUDIT_en_r3.json: số liệu, hash, chủ đề của validation, người nói trùng, kiểm rò rỉ.

SwDA giữ từ đệm (uh, um), nói lặp, câu bỏ dở: đó chính là văn phong cần dạy (PLAN_EN_R3 mục 0). Bỏ các ký hiệu chú thích.

Chạy từ thư mục ai: docker run --rm -v "$PWD:/work" -w /work ivpds/ai:dev python -m tools.dataset_prepare_en_r3
    ... --verify   (đọc lại file đã ghi, so hash với AUDIT_en_r3.json và MANIFEST_en_test_r3.json)
"""

import csv
import hashlib
import io
import json
import random
import re
import statistics
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from tools.en_test_build import EXCERPT_WORDS, mask_phones, near_duplicate_pairs, plain, sha256_text
from tools.en_twoway_clean import RAW, leakage
from tools.stt_en_eval_callhome import parse_cha

OUT = Path("data/processed")
MANIFEST_OLD = OUT / "MANIFEST_en_test.json"
AUDIT_TWOWAY = OUT / "AUDIT_en_twoway.json"
AUDIT = OUT / "AUDIT_en_r3.json"
MANIFEST = OUT / "MANIFEST_en_test_r3.json"
TRAIN_IN = OUT / "train_en_r2.jsonl"
TRAIN_OUT = OUT / "train_en_r3.jsonl"
VALID_OUT = OUT / "validation_en_natural_normal.jsonl"
TEST_OUT = OUT / "test_en_callfriend.jsonl"
FROZEN_OLD = ("test_real_calls_en.jsonl", "validation_en_context.jsonl", "test_en_context.jsonl", "test_en_native_synth.jsonl")
SEED = 20261210
SHARE = 0.20
MIN_WORDS = 40

# Ký hiệu chú thích SwDA (Meteer et al. 1995): {F uh, } từ đệm, {D well} dấu diễn ngôn, {C and}, {E I mean}, {A ...} chen
# ngang; [ A + B ] sửa lời; <laughter>, <<long pause>> sự kiện; ((...)) nghe không rõ; # nói chồng; / ranh giới câu.
SWDA_EVENT = re.compile(r"<<[^>]*>>|<[^>]*>")
SWDA_BRACE = re.compile(r"\{[FDCEA]\s*")
SWDA_PARTIAL = re.compile(r"(?<![\w'])[A-Za-z]+-(?=[\s,.?!]|$)")


def clean_swda(text: str) -> str:
    text = SWDA_EVENT.sub(" ", text)
    text = SWDA_BRACE.sub(" ", text)
    text = re.sub(r"[{}\[\]+#/]|\(\(|\)\)", " ", text)
    text = text.replace("--", " ").replace("-/", " ")
    text = SWDA_PARTIAL.sub(" ", text)             # từ bị cắt dở (s-, th-): Whisper không ghi ra
    text = re.sub(r"(?<!\w)-(?!\w)", " ", text)     # gạch ngang đứng riêng (câu bỏ dở)
    text = re.sub(r"\s+([,.?!])", r"\1", text)
    text = re.sub(r"([,.?!])(?:\s*[,.?!])+", r"\1", text)
    text = re.sub(r"\s+", " ", text).strip(" ,")
    return text if re.search(r"\w", text) else ""


def swda_calls() -> tuple[list[dict], dict]:
    archive = zipfile.ZipFile(RAW / "swda" / "swda.zip")
    meta = {r["conversation_no"]: r for r in csv.DictReader(io.StringIO(
        archive.read("swda/swda-metadata.csv").decode("utf-8")))}
    calls = []
    for name in sorted(n for n in archive.namelist() if n.startswith("swda/") and n.endswith(".utt.csv")):
        utterances = list(csv.DictReader(io.StringIO(archive.read(name).decode("utf-8"))))
        number = utterances[0]["conversation_no"]
        turns: list[list[str]] = []
        for u in utterances:
            text = clean_swda(u["text"])
            if not text:
                continue
            if turns and turns[-1][0] == u["caller"]:
                turns[-1][1] += " " + text
            else:
                turns.append([u["caller"], text])
        m = meta[number]
        calls.append({"conversation": number, "topic": m["topic_description"].strip(),
                      "callers": (m["from_caller"], m["to_caller"]),
                      "text": "\n".join(f"{speaker}: {text}" for speaker, text in turns)})
    return calls, {"conversations": len(calls), "metadata_rows": len(meta)}


# CallFriend dùng ký hiệu CA (Jefferson) dày đặc hơn CallHome: nói chồng ⌈⌉⌊⌋ (clean_chat bỏ cả câu nếu gặp), ngắt nghỉ
# (0.4), kéo dài âm scree::n, hơi thở hhh, ngữ điệu → ↗ ° ∆. Bỏ ký hiệu, giữ lời, rồi mới đưa vào parse_cha / clean_chat.
CA_MARKS = re.compile(r"[⌈⌉⌊⌋°≈∆↗↘↑↓→∙☺▔▁⁎◉∇≋⇗♋⍨“”]")


def ca_normalize(raw: str) -> str:
    raw = re.sub(r"(?<=[\w:])(?:" + CA_MARKS.pattern + r")+(?=[\w:])", "", raw)   # ký hiệu giữa một từ: yea⌈h -> yeah
    raw = CA_MARKS.sub(" ", raw)
    raw = re.sub(r"\((?:\d*\.\d*|\.)\)", " ", raw)          # ngắt nghỉ (0.4), (.)
    raw = re.sub(r"(?<=[A-Za-z]):+(?!\t)", "", raw)          # kéo dài âm; giữ dấu ':' sau tên người nói (*DEB:\t)
    return re.sub(r"(?<![\w'])i?[hH]{2,}(?![\w'])", " ", raw)  # hơi thở hhh, hít vào ihhh


def callfriend_calls() -> list[dict]:
    calls = []
    for dialect in ("eng-n", "eng-s"):
        archive = zipfile.ZipFile(RAW / "callfriend_talkbank" / f"{dialect}.zip")
        for name in sorted(n for n in archive.namelist() if n.endswith(".cha")):
            turns = [t["text"] for t in parse_cha(ca_normalize(archive.read(name).decode("utf-8", "ignore"))) if t["text"]]
            calls.append({"dialect": dialect, "call": Path(name).stem, "text": " ".join(turns)})
    return calls


def base_row(id_: str, source: str, type_: str, text: str, cluster: str, transcript: str, meta: dict) -> dict:
    text, masked = mask_phones(re.sub(r"[ \t]+", " ", text).strip())
    return {"id": id_, "source": source, "domain": "call", "type": type_, "label": 0, "label_name": "NORMAL",
            "synthetic": False, "rule_tuned": False, "language": "en", "text": text, "text_plain": plain(text),
            "phones_masked": masked, "cluster": cluster, "split_from_vi": None, "transcript": transcript,
            "source_meta": meta}


def excerpt(text: str, start: int = 0) -> str:
    return " ".join(text.split()[start:start + EXCERPT_WORDS])


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]


def write(path: Path, rows: list[dict]) -> str:
    path.write_bytes("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode("utf-8"))
    return sha256_file(path)


def check_inputs() -> None:
    manifest = json.loads(MANIFEST_OLD.read_text(encoding="utf-8"))
    for name in FROZEN_OLD:
        if sha256_file(OUT / name) != manifest["files"][name]["sha256"]:
            raise SystemExit(f"{name}: SHA-256 does not match MANIFEST_en_test.json, stopping")
    twoway = json.loads(AUDIT_TWOWAY.read_text(encoding="utf-8"))["files"]
    for name in ("train_en_r2.jsonl", "validation_en_twoway_real.jsonl"):
        if sha256_file(OUT / name) != twoway[name]:
            raise SystemExit(f"{name}: SHA-256 does not match AUDIT_en_twoway.json, stopping")


def describe(rows: list[dict]) -> dict:
    words = sorted(len(r["text_plain"].split()) for r in rows)
    synthetic = sum(r["synthetic"] for r in rows)
    return {"total": len(rows), "real": len(rows) - synthetic, "synthetic": synthetic,
            "synthetic_percent": round(100 * synthetic / max(1, len(rows)), 1),
            "labels": dict(sorted(Counter(r["label_name"] for r in rows).items())),
            "by_source_label": {f"{s}/{l}": n for (s, l), n in
                                sorted(Counter((r["source"], r["label_name"]) for r in rows).items())},
            "words": {"min": words[0], "median": statistics.median(words), "max": words[-1]} if words else {},
            "clusters": len({r["cluster"] for r in rows})}


def build() -> dict:
    check_inputs()
    rng = random.Random(SEED)
    calls, swda_info = swda_calls()
    dropped = Counter()

    # Chia SwDA theo chủ đề.
    by_topic = defaultdict(list)
    for call in calls:
        by_topic[call["topic"]].append(call)
    topics = sorted(by_topic)
    rng.shuffle(topics)
    valid_topics, taken = set(), 0
    for topic in topics:
        if taken >= SHARE * len(calls):
            break
        valid_topics.add(topic)
        taken += len(by_topic[topic])

    swda_train, swda_valid = [], []
    for call in calls:
        meta = {"conversation_no": call["conversation"], "topic": call["topic"], "callers": list(call["callers"])}
        cluster = "r3-swda-topic-" + re.sub(r"\W+", "_", call["topic"].lower()).strip("_")
        if call["topic"] in valid_topics:
            text = excerpt(plain(call["text"]))
            if len(text.split()) < MIN_WORDS:
                dropped["swda validation: < 40 words"] += 1
                continue
            swda_valid.append(base_row(f"swda-{call['conversation']}-x", "swda", "natural phone conversation (excerpt)",
                                       text, cluster, "human (SwDA, markup removed)", meta))
        else:
            if len(plain(call["text"]).split()) < MIN_WORDS:
                dropped["swda train: < 40 words"] += 1
                continue
            swda_train.append(base_row(f"swda-{call['conversation']}", "swda", "natural phone conversation",
                                       call["text"], cluster, "human (SwDA, markup removed)", meta))

    test = []
    for call in callfriend_calls():
        words = call["text"].split()
        for k, start in enumerate(range(0, len(words), EXCERPT_WORDS)):
            text = excerpt(call["text"], start)
            if len(text.split()) < MIN_WORDS:
                dropped["callfriend: excerpt < 40 words"] += 1
                continue
            test.append(base_row(f"cf-{call['dialect']}-{call['call']}-{k:02d}", "callfriend_talkbank",
                                 "personal call", text, f"cf-{call['dialect']}-{call['call']}",
                                 "human (TalkBank CHAT, cleaned)", {"dialect": call["dialect"], "call": call["call"],
                                                                     "excerpt_index": k}))

    # Trùng chính xác / gần trùng trong dữ liệu mới.
    seen, unique = set(), []
    for r in swda_train + swda_valid + test:
        key = sha256_text(r["text_plain"].lower())
        if key in seen:
            dropped["exact duplicate inside new data"] += 1
            continue
        seen.add(key)
        unique.append(r)
    internal = [(unique[i]["id"], unique[j]["id"], s)
                for i, j, s in near_duplicate_pairs([r["text_plain"] for r in unique])]
    # Rò rỉ sang các tập đánh giá cũ (GUARDED: loại) và train/validation cũ (chỉ báo cáo).
    leak_rows = [{"id": r["id"], "text_plain": r["text_plain"]} for r in unique]
    flagged, leak = leakage(leak_rows)
    dropped["near-duplicate / contained in a guarded evaluation set"] += len(flagged)
    keep = {r["id"] for r in unique} - flagged
    swda_train = [r for r in swda_train if r["id"] in keep]
    swda_valid = [r for r in swda_valid if r["id"] in keep]
    test = [r for r in test if r["id"] in keep]

    train_ids = {c for r in swda_train for c in r["source_meta"]["callers"]}
    valid_ids = {c for r in swda_valid for c in r["source_meta"]["callers"]}
    old_train = read(TRAIN_IN)
    train = old_train + swda_train
    if len({r["id"] for r in train} | {r["id"] for r in swda_valid} | {r["id"] for r in test}) != \
            len(train) + len(swda_valid) + len(test):
        raise SystemExit("duplicate ids across train_en_r3 / validation_en_natural_normal / test_en_callfriend")

    files = {"train_en_r3.jsonl": write(TRAIN_OUT, train),
             "validation_en_natural_normal.jsonl": write(VALID_OUT, swda_valid),
             "test_en_callfriend.jsonl": write(TEST_OUT, test)}
    MANIFEST.write_text(json.dumps({
        "note": "Frozen R3 test (PLAN_EN_R3). Written BEFORE any R3 training; score once, after the R4 selection decision.",
        "files": {"test_en_callfriend.jsonl": {"sha256": files["test_en_callfriend.jsonl"], "rows": len(test),
                                               "calls": len({r["cluster"] for r in test})}}}, indent=2) + "\n",
        encoding="utf-8")
    audit = {
        "plan": "docs/PLAN_EN_R3.md R2-R3", "seed": SEED, "validation_share": SHARE, "excerpt_words": EXCERPT_WORDS,
        "inputs": {"train_en_r2.jsonl": sha256_file(TRAIN_IN), "swda": swda_info},
        "files": files,
        "splits": {"train_en_r3": describe(train), "swda_added_to_train": describe(swda_train),
                   "validation_en_natural_normal": describe(swda_valid), "test_en_callfriend": describe(test)},
        "validation_topics": sorted(valid_topics),
        "train_topics": len({r["source_meta"]["topic"] for r in swda_train}),
        "swda_speakers": {"train": len(train_ids), "validation": len(valid_ids),
                          "in_both": len(train_ids & valid_ids)},
        "dropped": dict(sorted(dropped.items())),
        "near_duplicates_inside_new_data": internal,
        "leakage": {split: value if isinstance(value, str) else
                    {"rows": value["rows"], "near_duplicate_new_ids": value["near_duplicate_new_ids"],
                     "contained_new_ids": value["contained_new_ids"]} for split, value in leak.items()},
    }
    AUDIT.write_text(json.dumps(audit, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return audit


def verify() -> int:
    audit = json.loads(AUDIT.read_text(encoding="utf-8"))
    for name, digest in audit["files"].items():
        if sha256_file(OUT / name) != digest:
            raise SystemExit(f"{name}: SHA-256 does not match AUDIT_en_r3.json")
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))["files"]
    if sha256_file(TEST_OUT) != manifest["test_en_callfriend.jsonl"]["sha256"]:
        raise SystemExit("test_en_callfriend.jsonl does not match MANIFEST_en_test_r3.json")
    check_inputs()
    print("verify ok")
    return 0


def main() -> int:
    if "--verify" in sys.argv:
        return verify()
    audit = build()
    print(json.dumps({k: audit[k] for k in ("splits", "swda_speakers", "dropped", "train_topics")}, indent=1))
    print("validation topics:", audit["validation_topics"])
    print("internal near-duplicates:", len(audit["near_duplicates_inside_new_data"]))
    for split, value in audit["leakage"].items():
        print(split, value if isinstance(value, str) else
              {"rows": value["rows"], "near": len(value["near_duplicate_new_ids"]),
               "contained": len(value["contained_new_ids"])})
    return 0


if __name__ == "__main__":
    sys.exit(main())
