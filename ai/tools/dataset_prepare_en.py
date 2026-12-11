"""E6: chuẩn bị dataset tiếng Anh cho NLP Model (docs/PLAN_ENGLISH_SUPPORT.md, mục E6).

Chạy từ thư mục ai (cần pyarrow cho parquet của shakeleoatmeal):
    docker run --rm --user root -v "<ai>:/work" -w /work ivpds/ai:test \
        sh -c "pip install -q pyarrow==21.0.0 && python -m tools.dataset_prepare_en"
    ... python -m tools.dataset_prepare_en --verify     (đọc lại file đã ghi, tính lại số liệu và so với AUDIT_en.json)

Đầu vào (chỉ các nguồn user duyệt ở E3 cho train: 1-5 + Harper Valley + NatCS):
* BothBosu scam-dialogue / single-agent / multi-agent, shakeleoatmeal: hội thoại synthetic (LLM sinh), có nhãn.
* AIxBlock call-center (ASR cuộc gọi tổng đài thật, NORMAL): lấy mẫu AIX_PER_ZIP cuộc mỗi file zip, cả cuộc gọi
  (tối đa FULL_CALL_MAX_WORDS từ). Trước đây chỉ lấy 250 từ đầu, làm cuộc gọi bình thường ngắn hơn hẳn cuộc gọi lừa đảo
  (model có thể học nhầm "dài = lừa đảo").
* Harper Valley, NatCS: hội thoại nhập vai (role-play) ngân hàng / chăm sóc khách hàng, NORMAL, cả cuộc gọi.
* data/en_authored/long_train_*.json: hội thoại dài 300-700 từ do Claude viết (synthetic), cả hai nhãn, để train có cuộc
  gọi lừa đảo dài (bản dịch từ tiếng Việt chỉ khoảng 40 từ).
* data/en_authored/robocall_tune_*.json: tin nhắn tự động do Claude viết, KHÔNG vào train: ghi riêng thành
  validation_en_robocall.jsonl để chỉnh luật và chọn model (robocall thật chỉ có trong test).
* data/synthetic/en_translated_from_vi.jsonl (E5): giữ nguyên split của bản gốc tiếng Việt; bỏ nguồn youtube_calls
  (QA E5: 4/4 bản dịch hỏng).
KHÔNG dùng: youtube_scam, robocall, CallHome (chỉ test), và mọi thứ trong data/processed/en_test_reserved.json.

Các bước: kiểm SHA-256 các tập test đóng băng (dừng nếu lệch) -> nạp -> làm sạch (khoảng trắng, nhãn người nói thống nhất
A:/B:, che số điện thoại/email) -> bỏ rỗng / quá ngắn / không phải tiếng Anh / lỗi mã hóa -> bỏ trùng hoàn toàn ->
bỏ mọi mẫu gần trùng test EN -> gom cụm gần trùng (MinHash, Jaccard >= 0.8 trên 5-gram từ) -> chia theo cụm
(mẫu dịch giữ split gốc) -> kiểm tra cụm không nằm ở hai split -> ghi train_en.jsonl, validation_en.jsonl, AUDIT_en.json.
"""

import hashlib
import json
import random
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

from tools.en_test_build import (EMAIL, PHONE, aixblock_calls, fill_aix, first_words, harper_conversations, mask_phones,
                                 natcs_dialogues, near_duplicate_pairs, plain, sha256_text, synthetic_sources)

OUT = Path("data/processed")
TRANSLATED = Path("data/synthetic/en_translated_from_vi.jsonl")
MANIFEST = OUT / "MANIFEST_en_test.json"
RESERVED = OUT / "en_test_reserved.json"
TEST_FILES = ("test_real_calls_en.jsonl", "validation_en_context.jsonl", "test_en_context.jsonl", "test_en_native_synth.jsonl")
SEED = 20261208
AIX_PER_ZIP = 250
# Giới hạn trên cho một cuộc gọi (khoảng 10 phút nói); chỉ để tránh vài transcript bất thường quá dài.
FULL_CALL_MAX_WORDS = 1500
AUTHORED = Path("data/en_authored")
VALIDATION_SHARE = 0.15
MIN_WORDS = 5
EXCLUDED_TRANSLATED_SOURCES = {"translated_from_vi:youtube_calls"}
SPEAKER_MAP = {"caller": "A", "suspect": "A", "agent": "A", "person a": "A", "a": "A",
               "receiver": "B", "innocent": "B", "customer": "B", "person b": "B", "b": "B", "c": "C"}
SPEAKER = re.compile(r"(?:(?<=\s)|^)(caller|receiver|suspect|innocent|agent|customer|person [ab]|[abc])\s*:\s*", re.I)
ENGLISH_STOPWORDS = set("""the a an and or but to of in on at for with is are was were be been it this that you your i me my
we our they he she him her his not no yes do does did have has had will would can could just so if what how
there here from by about as all""".split())
# Chỉ các dấu riêng của tiếng Việt (bỏ é, à, ô... vì tên riêng châu Âu như "Gérard" có trong NatCS).
VI_MARKS = re.compile(r"[ăđơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", re.I)
MOJIBAKE = re.compile(chr(0xFFFD) + "|Ã[\x80-\xbf]|â€")


# --------------------------------------------------------------------------------------------- cleaning


def repair_mojibake(text: str) -> tuple[str, bool]:
    """Sửa lỗi mã hóa đã gặp trong dữ liệu: BothBosu có 16 hội thoại mà dấu gạch dài "—" (3 byte UTF-8) đã bị thay bằng
    3 ký tự U+FFFD; và chuỗi UTF-8 bị đọc nhầm thành cp1252 (vd. "donâ€™t"). Trả về (văn bản, có sửa không)."""
    if not MOJIBAKE.search(text):
        return text, False
    fixed = re.sub(chr(0xFFFD) + "{1,3}", "—", text)
    try:
        fixed = re.sub(r"(?:â€.|Ã.)+", lambda m: m.group(0).encode("cp1252").decode("utf-8"), fixed)
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass
    return fixed, fixed != text


def unify_speakers(text: str) -> str:
    """caller/Suspect/Agent -> A:, receiver/Innocent/Customer -> B: (model chỉ đọc text_plain; đây để file dễ đọc)."""
    return SPEAKER.sub(lambda m: SPEAKER_MAP[m.group(1).lower()] + ": ", text)


def english_ratio(text: str) -> float:
    """Tỉ lệ từ chức năng tiếng Anh thông dụng trên tổng số từ (văn bản tiếng Anh thường >= 0.3)."""
    words = re.findall(r"[a-z']+", text.lower())
    return sum(w in ENGLISH_STOPWORDS for w in words) / max(1, len(re.findall(r"\S+", text)))


def problem_of(text_plain: str) -> str | None:
    """Lý do loại một mẫu khi làm sạch, hoặc None."""
    words = text_plain.split()
    if not words:
        return "empty"
    if len(words) < MIN_WORDS:
        return "too_short"
    if MOJIBAKE.search(text_plain):
        return "encoding"
    # Tỉ lệ từ chức năng chỉ đáng tin với đoạn đủ dài; câu ngắn chỉ xét dấu tiếng Việt.
    if VI_MARKS.search(text_plain) or (len(words) >= 20 and english_ratio(text_plain) < 0.12):
        return "not_english"
    return None


def make_row(id_: str, source: str, type_: str, label: str, text: str, *, synthetic: bool, cluster_key: str,
             split: str | None = None, **extra) -> dict:
    text, repaired = repair_mojibake(text)
    text = unify_speakers(re.sub(r"\s+", " ", text).strip())
    text, phones = mask_phones(text)
    if repaired:
        extra["encoding_repaired"] = True
    return {"id": id_, "source": source, "domain": "call", "type": type_, "label": int(label == "PHISHING"),
            "label_name": label, "synthetic": synthetic, "rule_tuned": False, "language": "en",
            "cluster_key": cluster_key, "fixed_split": split, "text": text, "text_plain": plain(text),
            "phones_masked": phones} | extra


# ------------------------------------------------------------------------------------------------ loading


def check_frozen_tests() -> list[dict]:
    """Kiểm SHA-256 của các tập test đóng băng (E4) theo manifest; dừng nếu lệch. Trả về mọi dòng test."""
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    rows = []
    for name in TEST_FILES:
        data = (OUT / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != manifest["files"][name]["sha256"]:
            raise SystemExit(f"{name}: SHA-256 does not match MANIFEST_en_test.json - frozen test set changed, stopping")
        rows += [json.loads(line) | {"_file": name} for line in data.decode("utf-8").splitlines() if line.strip()]
    reserved_hash = (manifest.get("reserved") or {}).get("sha256")
    if reserved_hash and hashlib.sha256(RESERVED.read_bytes()).hexdigest() != reserved_hash:
        raise SystemExit("en_test_reserved.json: SHA-256 does not match the manifest, stopping")
    return rows


def load_candidates(rng: random.Random) -> tuple[list[dict], Counter]:
    reserved = json.loads(RESERVED.read_text(encoding="utf-8"))
    reserved_ids, reserved_sha = set(reserved["source_ids"]), set(reserved["text_sha256"])
    skipped = Counter()
    rows = []
    for item in synthetic_sources():
        if item["source_id"] in reserved_ids:
            skipped["reserved_for_test"] += 1
            continue
        rows.append(make_row(item["source_id"].replace("/", "-"), item["source"], item["type"], item["label"], item["text"],
                             synthetic=True, cluster_key=item["source_id"], source_id=item["source_id"]))
    for loader, type_ in ((harper_conversations, "bank call (role-play)"), (natcs_dialogues, "customer service (role-play)")):
        for item in loader():
            if item["source_id"] in reserved_ids:
                skipped["reserved_for_test"] += 1
                continue
            rows.append(make_row(item["source_id"].replace("/", "-"), item["source"], type_, "NORMAL",
                                 first_words(item["text"], FULL_CALL_MAX_WORDS),
                                 synthetic=False, roleplay=True, cluster_key=item["source_id"], source_id=item["source_id"]))
    by_zip = defaultdict(list)
    for call in aixblock_calls():
        if call["source_id"] in reserved_ids or call["text_sha256"] in reserved_sha:
            skipped["reserved_for_test"] += 1
            continue
        by_zip[call["zip"]].append(call)
    for zip_name in sorted(by_zip):
        pool = by_zip[zip_name]
        skipped["aixblock_not_sampled"] += max(0, len(pool) - AIX_PER_ZIP)
        for call in rng.sample(pool, min(AIX_PER_ZIP, len(pool))):
            rows.append(make_row("aix-" + hashlib.sha1(call["source_id"].encode()).hexdigest()[:12], "aixblock_callcenter",
                                 zip_name.removesuffix(".zip"), "NORMAL", fill_aix(first_words(call["text"], FULL_CALL_MAX_WORDS)), synthetic=False,
                                 transcript="ASR (AssemblyAI, dataset)", cluster_key=call["source_id"], source_id=call["source_id"]))
    for line in TRANSLATED.open(encoding="utf-8"):
        t = json.loads(line)
        if t["source"] in EXCLUDED_TRANSLATED_SOURCES:
            skipped["translated_excluded_source"] += 1
            continue
        rows.append(make_row(t["id"], t["source"], t["type"], t["label_name"], t["text"], synthetic=True,
                             cluster_key="vi:" + t["cluster"], split=t["split"], translated_from_id=t["translated_from_id"],
                             translator=t["translator"], translator_revision=t["translator_revision"],
                             localization_map_version=t["localization_map_version"]))
    for path in sorted(AUTHORED.glob("long_train_*.json")):
        for d in authored_dialogues(path):
            rows.append(make_row(d["id"], "ivpds_authored_long_en", d["type"], d["label_name"], d["text"], synthetic=True,
                                 cluster_key="authored:" + d["id"], author="claude", qa_reviewer="claude (not human)"))
    return rows, skipped


def authored_dialogues(path: Path) -> list[dict]:
    """Hội thoại do Claude viết: kiểm tra trường bắt buộc và nhãn, dừng nếu file sai định dạng."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("synthetic") is not True:
        raise SystemExit(f"{path}: authored data must be marked synthetic")
    items = data["dialogues"]
    for d in items:
        if d.get("label_name") not in ("PHISHING", "NORMAL") or not d.get("text") or not d.get("id"):
            raise SystemExit(f"{path}: bad dialogue {d.get('id')!r}")
    return items


def write_robocall_validation(tests: list[dict], train_texts: list[str]) -> dict:
    """Tin nhắn tự động do Claude viết -> validation_en_robocall.jsonl (không vào train). Bỏ mẫu trùng / gần trùng
    với test EN đóng băng hoặc với train, và gom cụm gần trùng trong chính nó."""
    rows = [make_row(d["id"], "ivpds_authored_robocall_en", d["type"], d["label_name"], d["text"], synthetic=True,
                     cluster_key=d["id"], author="claude", qa_reviewer="claude (not human)")
            for path in sorted(AUTHORED.glob("robocall_tune_*.json")) for d in authored_dialogues(path)]
    removed = Counter()
    rows = [r for r in rows if not problem_of(r["text_plain"]) or removed.update([problem_of(r["text_plain"])])]
    leak = {j for _, j, _ in near_duplicate_pairs([t["text_plain"] for t in tests] + train_texts,
                                                   [r["text_plain"] for r in rows])}
    removed["near_duplicate_of_test_or_train"] = len(leak)
    rows = [r for k, r in enumerate(rows) if k not in leak]
    comp = components(rows, near_duplicate_pairs([r["text_plain"] for r in rows]))
    for k, r in enumerate(rows):
        r["cluster"] = f"enr-{comp[k]}"
    rows.sort(key=lambda r: r["id"])
    path = OUT / "validation_en_robocall.jsonl"
    path.write_text("".join(json.dumps(finalize(r), ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return {"file": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "removed": dict(removed),
            "summary": describe(rows), "use": "rule tuning and model selection only; never training"}


# ------------------------------------------------------------------------------------------------- split


class UnionFind:
    def __init__(self, n: int):
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        self.parent[self.find(a)] = self.find(b)


def components(rows: list[dict], pairs: list[tuple[int, int, float]]) -> list[int]:
    """Cụm = các mẫu cùng cluster_key (vd. cùng cluster tiếng Việt gốc) hoặc nối nhau qua cặp gần trùng."""
    uf = UnionFind(len(rows))
    first: dict[str, int] = {}
    for i, r in enumerate(rows):
        if r["cluster_key"] in first:
            uf.union(i, first[r["cluster_key"]])
        first.setdefault(r["cluster_key"], i)
    for i, j, _ in pairs:
        uf.union(i, j)
    return [uf.find(i) for i in range(len(rows))]


def assign_splits(rows: list[dict], comp: list[int], rng: random.Random) -> tuple[dict[int, str], list[int]]:
    """Split cho từng cụm. Cụm có mẫu dịch theo split gốc của chúng. Cụm có mẫu dịch ở cả train lẫn validation (bị nối
    qua cặp gần trùng) vào train, và các mẫu dịch thuộc validation của cụm đó bị bỏ (trả về chỉ số bị bỏ).
    Cụm không có mẫu dịch: chia ngẫu nhiên khoảng VALIDATION_SHARE số mẫu vào validation, theo từng (nguồn, nhãn)."""
    members = defaultdict(list)
    for i, c in enumerate(comp):
        members[c].append(i)
    split, dropped = {}, []
    free = defaultdict(list)
    for c, idx in members.items():
        fixed = {rows[i]["fixed_split"] for i in idx if rows[i]["fixed_split"]}
        if len(fixed) == 1:
            split[c] = fixed.pop()
        elif len(fixed) > 1:
            split[c] = "train"
            dropped += [i for i in idx if rows[i]["fixed_split"] == "validation"]
        else:
            free[(rows[idx[0]]["source"], rows[idx[0]]["label_name"])].append(c)
    for key in sorted(free):
        clusters = sorted(free[key])
        rng.shuffle(clusters)
        total, taken = sum(len(members[c]) for c in clusters), 0
        for c in clusters:
            if taken < VALIDATION_SHARE * total:
                split[c] = "validation"
                taken += len(members[c])
            else:
                split[c] = "train"
    return split, dropped


# ------------------------------------------------------------------------------------------------- audit


def describe(rows: list[dict]) -> dict:
    words = sorted(len(r["text_plain"].split()) for r in rows)
    synthetic = sum(r["synthetic"] for r in rows)
    roleplay = sum(bool(r.get("roleplay")) for r in rows)
    return {
        "total": len(rows), "real": len(rows) - synthetic, "synthetic": synthetic,
        "synthetic_percent": round(100 * synthetic / max(1, len(rows)), 1),
        "real_of_which_roleplay": roleplay, "real_not_roleplay": len(rows) - synthetic - roleplay,
        "labels": dict(sorted(Counter(r["label_name"] for r in rows).items())),
        "by_source_label": {f"{s}/{l}": n for (s, l), n in sorted(Counter((r["source"], r["label_name"]) for r in rows).items())},
        "by_label_kind": {f"{l}/{'synthetic' if s else 'real'}": n
                          for (l, s), n in sorted(Counter((r["label_name"], r["synthetic"]) for r in rows).items())},
        "words": {"min": words[0] if words else 0, "median": statistics.median(words) if words else 0,
                  "p95": words[int(0.95 * (len(words) - 1))] if words else 0, "max": words[-1] if words else 0},
        "clusters": len({r["cluster"] for r in rows}),
        "phones_or_emails_masked": sum(r.get("phones_masked", 0) for r in rows),
    }


def pii_left(rows: list[dict]) -> dict:
    return {"phone_like": sum(bool(PHONE.search(r["text"].replace("555-0100", ""))) for r in rows),
            "email_like": sum(bool(EMAIL.search(r["text"])) for r in rows)}


def finalize(row: dict) -> dict:
    return {k: v for k, v in row.items() if k not in ("cluster_key", "fixed_split")} | {"split_from_vi": row["fixed_split"]}


def verify() -> int:
    """Đọc lại train_en / validation_en, tính lại các số liệu chính và so với AUDIT_en.json."""
    audit = json.loads((OUT / "AUDIT_en.json").read_text(encoding="utf-8"))
    splits = {name: [json.loads(l) for l in (OUT / f"{name}_en.jsonl").open(encoding="utf-8")] for name in ("train", "validation")}
    problems = []
    for name, rows in splits.items():
        again = describe(rows)
        for key in ("total", "real", "synthetic", "synthetic_percent", "labels", "by_source_label", "clusters"):
            if again[key] != audit["splits"][name][key]:
                problems.append(f"{name}.{key}: file {again[key]} != audit {audit['splits'][name][key]}")
        if hashlib.sha256((OUT / f"{name}_en.jsonl").read_bytes()).hexdigest() != audit["files"][f"{name}_en.jsonl"]:
            problems.append(f"{name}_en.jsonl: SHA-256 differs from AUDIT_en.json")
        wrong = sum(1 for r in rows if r.get("split_from_vi") and r["split_from_vi"] != name)
        if wrong:
            problems.append(f"{name}: {wrong} translated rows outside the split of their Vietnamese original")
    shared = {r["cluster"] for r in splits["train"]} & {r["cluster"] for r in splits["validation"]}
    if shared:
        problems.append(f"{len(shared)} clusters in both splits")
    texts = [r["text_plain"] for r in splits["train"] + splits["validation"]]
    leaks = near_duplicate_pairs([r["text_plain"] for r in check_frozen_tests()], texts)
    if leaks:
        problems.append(f"{len(leaks)} near-duplicate pairs with the frozen EN test sets")
    print(json.dumps({"verified": not problems, "problems": problems, "clusters_shared": len(shared), "test_leaks": len(leaks),
                      "train": describe(splits["train"])["total"], "validation": describe(splits["validation"])["total"]}))
    return 1 if problems else 0


# --------------------------------------------------------------------------------------------------- main


def main(argv: list[str]) -> int:
    if "--verify" in argv:
        return verify()
    rng = random.Random(SEED)
    tests = check_frozen_tests()
    rows, skipped = load_candidates(rng)
    loaded, loaded_by_source = len(rows), Counter(r["source"] for r in rows)
    removed = Counter(skipped)
    examples = defaultdict(list)

    kept = []
    for r in rows:
        reason = problem_of(r["text_plain"])
        if reason:
            removed[reason] += 1
            examples[reason].append(r["id"])
        else:
            kept.append(r)
    rows = kept

    # Trùng hoàn toàn (sau chuẩn hóa, không phân biệt hoa thường). Cùng văn bản mà khác nhãn: bỏ cả nhóm.
    by_text = defaultdict(list)
    for r in rows:
        by_text[sha256_text(r["text_plain"].lower())].append(r)
    kept = []
    for group in by_text.values():
        if len({r["label"] for r in group}) > 1:
            removed["exact_duplicate_label_conflict"] += len(group)
            examples["exact_duplicate_label_conflict"] += [r["id"] for r in group]
            continue
        if len({r["fixed_split"] for r in group if r["fixed_split"]}) > 1:
            group = [r for r in group if r["fixed_split"] != "validation"] or group
        kept.append(([r for r in group if r["fixed_split"]] or group)[0])
        removed["exact_duplicate"] += len(by_text[sha256_text(group[0]["text_plain"].lower())]) - 1
    rows = kept

    # Rò rỉ với các tập test EN đóng băng: bỏ mọi mẫu gần trùng.
    leak_pairs = near_duplicate_pairs([t["text_plain"] for t in tests], [r["text_plain"] for r in rows])
    leaking = {j for _, j, _ in leak_pairs}
    removed["near_duplicate_of_frozen_test"] = len(leaking)
    examples["near_duplicate_of_frozen_test"] = [[tests[i]["_file"], tests[i]["id"], rows[j]["id"], round(s, 3)]
                                                 for i, j, s in leak_pairs]
    rows = [r for k, r in enumerate(rows) if k not in leaking]

    # Gần trùng trong dữ liệu train: giữ nhưng gom chung cụm. Cặp gần trùng khác nhãn được ghi lại.
    pairs = near_duplicate_pairs([r["text_plain"] for r in rows])
    comp = components(rows, pairs)
    label_conflicts = [[rows[i]["id"], rows[j]["id"], round(s, 3)] for i, j, s in pairs if rows[i]["label"] != rows[j]["label"]]
    split, dropped = assign_splits(rows, comp, rng)
    removed["translated_validation_in_mixed_cluster"] = len(dropped)
    drop = set(dropped)
    out = {"train": [], "validation": []}
    for k, r in enumerate(rows):
        if k not in drop:
            r["cluster"] = f"en-{comp[k]}"
            out[split[comp[k]]].append(r)

    shared = {r["cluster"] for r in out["train"]} & {r["cluster"] for r in out["validation"]}
    moved = sum(1 for name, items in out.items() for r in items if r["fixed_split"] and r["fixed_split"] != name)
    if shared or moved:
        raise SystemExit(f"split error: {len(shared)} shared clusters, {moved} translated rows outside their original split")

    files = {}
    for name, items in out.items():
        items.sort(key=lambda r: r["id"])
        path = OUT / f"{name}_en.jsonl"
        path.write_text("".join(json.dumps(finalize(r), ensure_ascii=False) + "\n" for r in items), encoding="utf-8")
        files[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()

    everything = out["train"] + out["validation"]
    robocall = write_robocall_validation(tests, [r["text_plain"] for r in everything])
    files[robocall["file"]] = robocall["sha256"]
    audit = {
        "created": "2026-12-08", "seed": SEED, "tool": "tools/dataset_prepare_en.py", "frozen_test_sha256_checked": True,
        "files": files,
        "inputs": {"loaded_candidates": loaded, "by_source": dict(sorted(loaded_by_source.items())),
                   "aixblock_calls_per_zip": AIX_PER_ZIP, "max_words_aix_harper_natcs": FULL_CALL_MAX_WORDS,
                   "translated_sources_excluded": sorted(EXCLUDED_TRANSLATED_SOURCES),
                   "not_used_test_only": ["youtube_scam", "robocall", "callhome_talkbank"]},
        "removed": dict(removed), "removed_examples": {k: v[:20] for k, v in examples.items() if v},
        "checks": {
            "missing_fields": sum(1 for r in everything for k in ("id", "label_name", "text_plain", "source", "cluster")
                                  if r.get(k) in (None, "")),
            "empty_text": sum(1 for r in everything if not r["text_plain"].strip()),
            "duplicate_ids": len(everything) - len({r["id"] for r in everything}),
            "exact_duplicate_texts_left": len(everything) - len({sha256_text(r["text_plain"].lower()) for r in everything}),
            "near_duplicate_pairs_kept_same_cluster": len(pairs),
            "near_duplicate_pairs_with_different_labels": len(label_conflicts),
            "near_duplicate_label_conflict_examples": label_conflicts[:20],
            "pii_left_after_masking": pii_left(everything),
            "clusters_in_both_splits": len(shared),
            "translated_rows_outside_original_split": moved,
            "near_duplicate_method": "MinHash LSH (128 perm, 16x8) + exact Jaccard >= 0.8 on word 5-grams of text_plain",
            "phishing_share": {name: round(sum(r["label"] for r in items) / max(1, len(items)), 3) for name, items in out.items()},
        },
        "splits": {name: describe(items) for name, items in out.items()},
        "robocall_validation": robocall,
        "limitations": [
            "PHISHING is 100% synthetic (LLM-generated English dialogues + machine translation of Vietnamese synthetic dialogues); no real English scam call is in train.",
            "Real NORMAL data is call-center ASR (AIxBlock) and role-play (Harper Valley, NatCS); there are no real personal calls in train (CallHome is test-only).",
            "Source and label are correlated (all real/role-play rows are NORMAL), so a model can learn 'synthetic style = scam'; E8 must report errors by source.",
            "Translated rows (E5) read as machine translation; QA (Claude, not human) found 7% broken, mainly reversed requests caused by Vietnamese pronouns.",
            "Labels of the synthetic sources come from their generation scripts; nobody reviewed them by hand.",
        ],
    }
    (OUT / "AUDIT_en.json").write_text(json.dumps(audit, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"removed": audit["removed"], "splits": {k: {x: v[x] for x in ("total", "real", "synthetic", "synthetic_percent", "labels")}
                                                                for k, v in audit["splits"].items()},
                      "checks": {k: v for k, v in audit["checks"].items() if not isinstance(v, list)}}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
