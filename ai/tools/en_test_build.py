"""E4: dựng và đóng băng các tập test tiếng Anh (docs/PLAN_ENGLISH_SUPPORT.md, mục E4).

Chạy trong container AI service (cần pyarrow chỉ cho công cụ này), từ thư mục ai:
    docker run --rm --user root -v "<ai>:/work" -w /work ivpds/ai:test \
        sh -c "pip install -q pyarrow==21.0.0 && python -m tools.en_test_build"
Trước đó: tools/nlp_en_fetch.py (tải nguồn), tools/en_test_robocall_select.py (chọn robocall),
tools/en_test_transcribe.py (Whisper tiếng Anh cho robocall).

Đầu ra (data/processed/, không vào git):
  test_real_calls_en.jsonl      cuộc gọi thật: scam (YouTube 20, robocall FTC) + bình thường (CallHome, AIxBlock giữ riêng)
  validation_en_context.jsonl   100 hội thoại viết tay (data/en_authored/validation_en_context.json)
  test_en_context.jsonl         50 hội thoại viết tay (data/en_authored/test_en_context.json)
  test_en_native_synth.jsonl    phần giữ riêng của BothBosu x3, shakeleoatmeal, Harper Valley, NatCS
  en_test_reserved.json         mọi thứ bị khóa cho test: E5+ PHẢI loại khỏi train (id nguồn, cụm trùng, hash văn bản)
  MANIFEST_en_test.json         SHA-256 từng file, số mẫu, phân bố nhãn, real/synthetic, độ dài
Các file test được đặt read-only. Chạy lại khi manifest đã có sẽ dừng (đóng băng), trừ khi có --force.
"""

import csv
import hashlib
import json
import random
import re
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

RAW = Path("data/raw/nlp_en")
AUTHORED = Path("data/en_authored")
OUT = Path("data/processed")
SEED = 20261208
EXCERPT_WORDS = 250
HELDOUT_FRACTION = 0.10
AIX_PER_ZIP = 20
NEAR_DUP = 0.8
SPEAKER_TAG = re.compile(r"(?:(?<=\s)|^)(?:[A-E]|caller|receiver|Suspect|Innocent|Person [AB]|Agent|Customer):\s*", re.I)
PHONE = re.compile(r"(?<!\d)(?:\+?1[-. ]?)?(?:\(?\d{3}\)?[-. ]?){1,2}\d{3,4}[-. ]?\d{3,4}(?!\d)|(?<!\d)(?:\d[- ]){6,}\d(?!\d)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
AIX_FILL = {"PERSON_NAME": "Alex", "LOCATION": "Springfield", "MONEY_AMOUNT": "50", "DATE": "Monday",
            "PHONE_NUMBER": "555-0100", "ORGANIZATION": "Acme", "PERSON_AGE": "sixty", "TIME": "ten",
            "NUMBER_SEQUENCE": "one", "EMAIL_ADDRESS": "an email address", "OCCUPATION": "a teacher",
            "DURATION": "a week", "DATE_INTERVAL": "a few months", "MEDICAL_CONDITION": "a condition",
            "DRUG": "a medication", "MEDICAL_PROCESS": "a procedure", "INJURY": "an injury", "EVENT": "the event",
            "NATIONALITY": "American", "LANGUAGE": "English", "STATISTICS": "some", "ACCOUNT_NUMBER": "1234",
            "DATE_OF_BIRTH": "May first", "US_SOCIAL_SECURITY_NUMBER": "the number", "CREDIT_CARD_NUMBER": "the number"}


# ----------------------------------------------------------------------------------------------- helpers


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def plain(text: str) -> str:
    """Bỏ nhãn người nói: đầu vào thật của model là transcript Whisper, không có nhãn A:/B:."""
    return re.sub(r"\s+", " ", SPEAKER_TAG.sub(" ", text)).strip()


def mask_phones(text: str) -> tuple[str, int]:
    """Thay số điện thoại thật (số gọi lại của robocall) bằng số giả 555-0100, và email thật bằng cụm từ chung."""
    text, phones = PHONE.subn("555-0100", text)
    text, emails = EMAIL.subn("an email address", text)
    return text, phones + emails


def first_words(text: str, count: int = EXCERPT_WORDS) -> str:
    return " ".join(text.split()[:count])


def fill_aix(text: str) -> str:
    """Thay chỗ PII đã che ([PERSON_NAME]...) bằng giá trị trung tính, để model không học dấu [..] = bình thường."""
    return re.sub(r"\[([A-Z_]+)\]", lambda m: AIX_FILL.get(m.group(1), "that"), text)


def row(id_, source, type_, label, text, synthetic, **extra) -> dict:
    text = re.sub(r"\s+", " ", text).strip()
    return {"id": id_, "source": source, "domain": "call", "type": type_, "label": int(label == "PHISHING"),
            "label_name": label, "synthetic": synthetic, "rule_tuned": False, "cluster": extra.pop("cluster", f"{source}-{id_}"),
            "text": text, "text_plain": plain(text), "language": "en"} | extra


def speakers(text: str) -> int:
    return len(set(re.findall(r"(?:^|\s)([A-E]):", text))) or 1


# --------------------------------------------------------------------------------------- near-duplicates


class MinHash:
    """MinHash trên 5-gram từ (128 hàm băm, LSH 16 dải x 8) để tìm cặp gần trùng, rồi tính Jaccard chính xác.

    Với 16 dải x 8 hàng, cặp có Jaccard 0,8 được đưa vào kiểm tra với xác suất khoảng 95%, cặp 0,9 gần 100%."""

    def __init__(self, perms: int = 128, seed: int = 7):
        rng = np.random.default_rng(seed)
        self.a = rng.integers(1, (1 << 61) - 1, perms, dtype=np.uint64)
        self.b = rng.integers(0, (1 << 61) - 1, perms, dtype=np.uint64)

    @staticmethod
    def shingles(text: str) -> set[int]:
        words = re.sub(r"[^a-z0-9 ]", " ", text.lower()).split()
        grams = {" ".join(words[i:i + 5]) for i in range(max(1, len(words) - 4))}
        return {int.from_bytes(hashlib.blake2b(g.encode(), digest_size=8).digest(), "little") for g in grams}

    def signature(self, shingles: set[int]) -> np.ndarray:
        values = np.fromiter(shingles, dtype=np.uint64, count=len(shingles)) if shingles else np.zeros(1, np.uint64)
        with np.errstate(over="ignore"):
            return ((np.outer(values, self.a) + self.b) % np.uint64((1 << 61) - 1)).min(axis=0)


def near_duplicate_pairs(texts_a: list[str], texts_b: list[str] | None = None, threshold: float = NEAR_DUP):
    """Cặp (i, j, jaccard) có Jaccard 5-gram >= threshold, trong một tập (texts_b=None) hoặc giữa hai tập."""
    mh = MinHash()
    sh_a = [MinHash.shingles(t) for t in texts_a]
    sh_b = sh_a if texts_b is None else [MinHash.shingles(t) for t in texts_b]
    buckets = defaultdict(list)
    for side, shingle_sets in (("a", sh_a),) if texts_b is None else (("a", sh_a), ("b", sh_b)):
        for index, shingle_set in enumerate(shingle_sets):
            sig = mh.signature(shingle_set)
            for band in range(16):
                buckets[(band, sig[band * 8:(band + 1) * 8].tobytes())].append((side, index))
    pairs = set()
    for members in buckets.values():
        if len(members) < 2:
            continue
        a_side = [i for s, i in members if s == "a"]
        b_side = a_side if texts_b is None else [i for s, i in members if s == "b"]
        for i in a_side:
            for j in b_side:
                if (texts_b is None and i >= j) or (i, j) in pairs:
                    continue
                pairs.add((i, j))
    result = []
    for i, j in pairs:
        union = len(sh_a[i] | sh_b[j])
        score = len(sh_a[i] & sh_b[j]) / union if union else 0.0
        if score >= threshold:
            result.append((i, j, round(score, 3)))
    return result


def clusters_of(texts: list[str]) -> list[int]:
    """Gán số cụm: các văn bản gần trùng (Jaccard >= 0.8) chung một cụm (union-find)."""
    parent = list(range(len(texts)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i, j, _ in near_duplicate_pairs(texts):
        parent[find(i)] = find(j)
    roots = {}
    return [roots.setdefault(find(i), len(roots)) for i in range(len(texts))]


# ----------------------------------------------------------------------------------------------- sources


def read_csv(path: Path) -> list[dict]:
    csv.field_size_limit(10 ** 9)
    with path.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def synthetic_sources() -> list[dict]:
    """Mọi hội thoại synthetic (BothBosu x3 cả hai split, shakeleoatmeal cả ba split) với id nguồn ổn định."""
    import pyarrow.parquet as pq

    items = []
    for source, prefix in (("bothbosu_scam_dialogue", "scam-dialogue"), ("bothbosu_single_agent", "single-agent-scam-dialogue"),
                           ("bothbosu_multi_agent", "agent_conversation")):
        for split in ("train", "test"):
            for number, r in enumerate(read_csv(RAW / source / f"{prefix}_{split}.csv")):
                label = r.get("label", r.get("labels"))
                items.append({"source": source, "source_id": f"{source}/{split}/{number}", "text": r["dialogue"],
                              "type": r["type"], "label": "PHISHING" if str(label) == "1" else "NORMAL"})
    for split in ("train", "validation", "test"):
        path = next((RAW / "shakeleoatmeal").glob(f"{split}-*.parquet"))
        for number, r in enumerate(pq.read_table(path).to_pylist()):
            items.append({"source": "shakeleoatmeal", "source_id": f"shakeleoatmeal/{split}/{number}", "text": r["dialogue"],
                          "type": r["type"], "label": "PHISHING" if int(r["label"]) == 1 else "NORMAL"})
    return items


def harper_conversations() -> list[dict]:
    archive = zipfile.ZipFile(RAW / "harper_valley" / "harper_valley.zip")
    out = []
    for name in sorted(n for n in archive.namelist() if "/data/transcript/" in n and n.endswith(".json")):
        segments = sorted(json.loads(archive.read(name)), key=lambda s: s["offset_ms"])
        text = " ".join((s.get("human_transcript") or "").strip() for s in segments)
        out.append({"source": "harper_valley", "source_id": f"harper_valley/{Path(name).stem}", "text": text})
    return out


def natcs_dialogues() -> list[dict]:
    out = []
    for path in sorted((RAW / "natcs_dstc11").glob("*-dialogues.jsonl")):
        for line in path.open(encoding="utf-8"):
            d = json.loads(line)
            out.append({"source": "natcs_dstc11", "source_id": f"natcs_dstc11/{d['dialogue_id']}",
                        "text": " ".join(t["utterance"] for t in d["turns"])})
    return out


def aixblock_calls() -> list[dict]:
    out, seen = [], set()
    for path in sorted((RAW / "aixblock_callcenter").glob("*.zip")):
        archive = zipfile.ZipFile(path)
        for name in sorted(archive.namelist()):
            if not name.endswith(".json") or "__MACOSX" in name:
                continue
            try:
                text = json.loads(archive.read(name)).get("text") or ""
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            digest = sha256_text(text)
            if not text.strip() or digest in seen:
                continue
            seen.add(digest)
            out.append({"source": "aixblock_callcenter", "zip": path.name, "source_id": f"aixblock/{path.name}/{name}",
                        "text": text, "text_sha256": digest})
    return out


def callhome_calls() -> list[dict]:
    from tools.stt_en_eval_callhome import parse_cha

    archive = zipfile.ZipFile(RAW / "callhome_talkbank" / "eng.zip")
    out = []
    for name in sorted(n for n in archive.namelist() if n.endswith(".cha")):
        turns = [t["text"] for t in parse_cha(archive.read(name).decode("utf-8", "ignore")) if t["text"]]
        out.append({"source": "callhome_talkbank", "source_id": f"callhome/{Path(name).stem}", "text": " ".join(turns)})
    return out


# ------------------------------------------------------------------------------------------------- build


def build() -> dict:
    rng = random.Random(SEED)
    reserved = {"note": "Everything here is test-only. E5+ must drop these from training (by source_id, cluster or text_sha256).",
                "source_ids": [], "synthetic_clusters": {}, "text_sha256": []}
    files: dict[str, list[dict]] = {}

    # 1) Cuộc gọi thật.
    real = []
    for number, r in enumerate(read_csv(RAW / "youtube_scam" / "youtube_scam_conversations.csv")):
        text, masked = mask_phones(plain(r["dialogue"]))
        real.append(row(f"yt-en-{number:02d}", "youtube_scam", r["type"], "PHISHING", text, False,
                        transcript="human (dataset)", channel=r["channel"], url=r["link"], phones_masked=masked))
        reserved["source_ids"].append(f"youtube_scam/{number}")
    labels = {l["id"]: l for l in json.loads((RAW / "robocall" / "labels_claude.json").read_text(encoding="utf-8"))["labels"]}
    stt = {json.loads(l)["id"]: json.loads(l) for l in (RAW / "robocall" / "transcripts_whisper_en.jsonl").open(encoding="utf-8")}
    for item in json.loads((RAW / "robocall" / "selected.json").read_text(encoding="utf-8")):
        label = labels[item["id"]]
        if label["label"] == "X":
            continue
        if item["id"] not in stt:
            raise SystemExit(f"missing Whisper transcript for {item['id']}: run tools.en_test_transcribe first")
        text, masked = mask_phones(stt[item["id"]]["text"])
        real.append(row(item["id"], "robocall", label["type"], "PHISHING" if label["label"] == "P" else "NORMAL", text,
                        False, transcript=stt[item["id"]]["model"], label_annotator="claude (not human)",
                        cluster_size=item["cluster_size"], phones_masked=masked, monologue=True))
        reserved["source_ids"].append(f"robocall/{item['file_name']}")
    for call in callhome_calls():
        text, masked = mask_phones(first_words(call["text"]))
        if len(text.split()) < 40:
            continue
        real.append(row(call["source_id"].replace("/", "-"), "callhome_talkbank", "personal call", "NORMAL", text, False,
                        transcript="human (TalkBank CHAT, cleaned)", phones_masked=masked))
        reserved["source_ids"].append(call["source_id"])
    aix = aixblock_calls()
    by_zip = defaultdict(list)
    for call in aix:
        by_zip[call["zip"]].append(call)
    aix_held = []
    for zip_name in sorted(by_zip):
        aix_held += rng.sample(by_zip[zip_name], min(AIX_PER_ZIP, len(by_zip[zip_name])))
    for call in aix_held:
        text, masked = mask_phones(fill_aix(first_words(call["text"])))
        real.append(row("aix-" + hashlib.sha1(call["source_id"].encode()).hexdigest()[:12], "aixblock_callcenter",
                        call["zip"].removesuffix(".zip"), "NORMAL", text, False, transcript="ASR (AssemblyAI, dataset)",
                        phones_masked=masked))
        reserved["source_ids"].append(call["source_id"])
        reserved["text_sha256"].append(call["text_sha256"])
    files["test_real_calls_en.jsonl"] = real

    # 2) Hội thoại viết tay.
    for name, src in (("validation_en_context.jsonl", "validation_en_context.json"), ("test_en_context.jsonl", "test_en_context.json")):
        data = json.loads((AUTHORED / src).read_text(encoding="utf-8"))
        files[name] = [row(d["id"], "ivpds_authored_en", d["type"], d["label_name"], d["text"], True,
                           speakers=speakers(d["text"]), author=data["author"], qa_reviewer=data["qa_reviewer"])
                       for d in data["dialogues"]]

    # 3) Phần giữ riêng của các nguồn tiếng Anh gốc (synthetic: theo cụm gần trùng chung cho cả 4 bộ).
    synth = synthetic_sources()
    # Gom cụm trên văn bản đã bỏ nhãn người nói: scam-dialogue và single-agent chứa cùng hội thoại, chỉ khác nhãn.
    cluster_ids = clusters_of([plain(s["text"]) for s in synth])
    members = defaultdict(list)
    for item, cluster in zip(synth, cluster_ids):
        members[cluster].append(item)
    by_source = defaultdict(list)
    for cluster, items in sorted(members.items()):
        by_source[items[0]["source"]].append(cluster)
    native = []
    for source in sorted(by_source):
        clusters = by_source[source]
        held = rng.sample(clusters, round(len(clusters) * HELDOUT_FRACTION))
        for cluster in sorted(held):
            item = members[cluster][0]
            native.append(row(item["source_id"].replace("/", "-"), source, item["type"], item["label"], item["text"], True,
                              cluster=f"synthetic-{cluster}", cluster_members=len(members[cluster])))
            reserved["synthetic_clusters"][str(cluster)] = [m["source_id"] for m in members[cluster]]
            reserved["source_ids"] += [m["source_id"] for m in members[cluster]]
    for loader in (harper_conversations, natcs_dialogues):
        items = loader()
        groups = defaultdict(list)
        for item, cluster in zip(items, clusters_of([first_words(i["text"]) for i in items])):
            groups[cluster].append(item)
        for cluster in sorted(rng.sample(sorted(groups), round(len(groups) * HELDOUT_FRACTION))):
            item = groups[cluster][0]
            native.append(row(item["source_id"].replace("/", "-"), item["source"],
                              "bank call (role-play)" if item["source"] == "harper_valley" else "customer service (role-play)",
                              "NORMAL", first_words(item["text"]), False, roleplay=True,
                              cluster=f"{item['source']}-{cluster}", cluster_members=len(groups[cluster])))
            reserved["source_ids"] += [m["source_id"] for m in groups[cluster]]
    files["test_en_native_synth.jsonl"] = native

    # 4) Trong mỗi file test, bỏ mẫu sau của mỗi cặp gần trùng (vd. hai robocall cùng kịch bản), ghi lại.
    dropped = []
    for name, rows in files.items():
        drop = {j for i, j, _ in near_duplicate_pairs([r["text_plain"] for r in rows])}
        dropped += [[name, rows[j]["id"]] for j in sorted(drop)]
        files[name] = [r for k, r in enumerate(rows) if k not in drop]

    # 5) Rò rỉ: gần trùng giữa các tập test, và giữa test với mọi nguồn dự kiến dùng train.
    reserved_ids = set(reserved["source_ids"])
    train_pool = [s for s in synth if s["source_id"] not in reserved_ids]
    for loader in (harper_conversations, natcs_dialogues):
        train_pool += [i | {"text": first_words(i["text"])} for i in loader() if i["source_id"] not in reserved_ids]
    train_pool += [c | {"text": fill_aix(first_words(c["text"]))} for c in aix if c["source_id"] not in reserved_ids]
    all_test = [(name, r) for name, rows in files.items() for r in rows]
    test_texts = [r["text_plain"] for _, r in all_test]
    within = near_duplicate_pairs(test_texts)
    cross = near_duplicate_pairs(test_texts, [plain(t["text"]) for t in train_pool])
    leakage = {
        "threshold": NEAR_DUP, "method": "MinHash LSH + exact Jaccard on word 5-grams (text_plain)",
        "train_pool_size": len(train_pool), "dropped_within_file_duplicates": dropped,
        "within_test_pairs": [[all_test[i][0], all_test[i][1]["id"], all_test[j][0], all_test[j][1]["id"], s]
                              for i, j, s in within],
        "test_vs_train_pairs": [[all_test[i][0], all_test[i][1]["id"], train_pool[j]["source_id"], s] for i, j, s in cross],
    }
    # Cặp test-train còn sót: chuyển mục train đó vào danh sách khóa (không xóa mẫu test).
    for _, _, source_id, _ in leakage["test_vs_train_pairs"]:
        reserved["source_ids"].append(source_id)
    reserved["source_ids"] = sorted(set(reserved["source_ids"]))
    reserved["text_sha256"] = sorted(set(reserved["text_sha256"]))
    return {"files": files, "reserved": reserved, "leakage": leakage}


def summary(rows: list[dict]) -> dict:
    return {"samples": len(rows), "labels": dict(Counter(r["label_name"] for r in rows)),
            "synthetic": sum(r["synthetic"] for r in rows), "real": sum(not r["synthetic"] for r in rows),
            "by_source": {s: dict(Counter(r["label_name"] for r in rows if r["source"] == s))
                          for s in sorted({r["source"] for r in rows})},
            "mean_words": round(sum(len(r["text_plain"].split()) for r in rows) / max(1, len(rows)), 1),
            "phones_masked": sum(r.get("phones_masked", 0) for r in rows)}


def main(argv: list[str]) -> int:
    manifest_path = OUT / "MANIFEST_en_test.json"
    if manifest_path.is_file() and "--force" not in argv:
        raise SystemExit(f"{manifest_path} exists: the English test sets are frozen (use --force only with user approval)")
    result = build()
    manifest = {"created": "2026-12-08", "seed": SEED, "frozen": True,
                "rule": "Read-only. Every later step must check these SHA-256 values and stop on mismatch.",
                "files": {}, "leakage": result["leakage"]}
    for name, rows in result["files"].items():
        path = OUT / name
        if path.exists():
            path.chmod(0o644)
        path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        path.chmod(0o444)
        manifest["files"][name] = {"sha256": hashlib.sha256(path.read_bytes()).hexdigest()} | summary(rows)
    reserved_path = OUT / "en_test_reserved.json"
    if reserved_path.exists():
        reserved_path.chmod(0o644)
    reserved_path.write_text(json.dumps(result["reserved"], indent=1) + "\n", encoding="utf-8")
    reserved_path.chmod(0o444)
    manifest["reserved"] = {"file": reserved_path.name, "sha256": hashlib.sha256(reserved_path.read_bytes()).hexdigest(),
                            "source_ids": len(result["reserved"]["source_ids"])}
    manifest_path.write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "sha256"} for k, v in manifest["files"].items()}, indent=1))
    print("within-test near-duplicates:", len(result["leakage"]["within_test_pairs"]),
          "| test-vs-train near-duplicates:", len(result["leakage"]["test_vs_train_pairs"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
