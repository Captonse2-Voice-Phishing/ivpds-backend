"""T3 (docs/PLAN_EN_TWOWAY_DATA.md): làm sạch 3 nguồn cuộc gọi lừa đảo hai chiều thật và kiểm trùng với các tập đánh giá.

Đầu vào (T1, T2): data/raw/nlp_en/{rivalcults,uci_beatscams,sumitkant}. Đầu ra:
- data/raw/nlp_en/twoway_clean.jsonl: một dòng mỗi mẫu (synthetic=false), có cluster_key để chia split theo video/kịch bản/cuộc ở T4;
- data/raw/nlp_en/twoway_clean_report.json: số dòng theo nguồn/nhãn, số bị loại và lý do, kết quả kiểm trùng (chỉ số đếm và id
  của mẫu MỚI, không in nội dung tập test).

Chạy trong container AI (cần numpy cho MinHash), từ thư mục ai:
    docker run --rm -v "$PWD:/work" -w /work ivpds/ai:dev python -m tools.en_twoway_clean
"""

import csv
import hashlib
import json
import re
import struct
import sys
import zipfile
import zlib
from collections import Counter, defaultdict
from pathlib import Path

from tools.en_test_build import mask_phones, near_duplicate_pairs, plain, sha256_text

RAW = Path("data/raw/nlp_en")
PROCESSED = Path("data/processed")
OUT = RAW / "twoway_clean.jsonl"
REPORT = RAW / "twoway_clean_report.json"
MIN_WORDS = 20
CHUNK_WORDS = 400
MIN_LAST_CHUNK = 100
# Tập đánh giá/đóng băng và tập chỉ dùng để chỉnh luật: mẫu mới trùng với các tập này thì loại.
GUARDED = ("test_real_calls_en", "test_en_context", "test_en_native_synth", "validation_en_context",
           "tune_en_robocall_real", "validation_en_robocall")
# Train/validation hiện có: trùng thì chỉ báo cáo (không loại), vì chưa chia split ở bước này.
EXISTING = ("train_en", "validation_en")
CONTAINMENT_NGRAM = 8
CONTAINMENT_MAX = 0.2

# rivalcults: 4 dòng trùng robocall của test/tune (đã kiểm trước khi duyệt, PLAN_EN_TWOWAY_DATA mục 1).
RIVALCULTS_DROP = {"3", "4", "24", "34"}

# UCI: câu tiết lộ nghiên cứu ở cuối cuộc. "study room" (cuộc 85, nạn nhân nói đang ở phòng tự học) không phải câu tiết lộ.
# Câu tiết lộ đôi khi bị tách: "I'm actually not from the Registrar's office. I'm part of" / dòng sau mới có "Professor Harris".
UCI_DEBRIEF = re.compile(r"\b(study|professor|harris|research)\b(?! room)"
                         r"|\bI[’']?m (actually )?not (actually )?(from|with|at)\b|\bI[’']?m (actually )?part of\b", re.I)
UCI_LINE = re.compile(r"^\s*(Attacker|Victim)\s*:?\s*(.*)$", re.I)
BRACKETS = re.compile(r"\[[^\]]*\]")
CENSORED = re.compile(r"\[\s*censored\s*\]", re.I)
# Tên thay cho [censored], giống AIX_FILL["PERSON_NAME"] của tools/en_test_build.py.
NAME_FILL = "Alex"
# Cặp gần trùng trong chính dữ liệu mới có Jaccard >= ngưỡng này thì bỏ mẫu sau.
INTERNAL_DUP = 0.9

# sumitkant: phần giữ lại của mỗi cuộc (giây, theo mốc segment Whisper); Claude đọc transcript ở T3 để quyết định.
# None = cả cuộc. Không có trong bảng = loại (lý do ở SUMITKANT_EXCLUDED).
SUMITKANT_KEEP = {
    "sk-4effc96906": (24.0, 2576.53),   # Pure Raging Scammer!: bỏ đoạn giới thiệu "As you can see... Enjoy." và end card
    "sk-a9d37fd24e": (10.91, 1301.87),  # Cold Call Script: bỏ lời dẫn đầu và "thank you very much for watching..."
    "sk-b8a245dc73": (39.35, None),     # British bank: bỏ lời dẫn "In this episode..."
    "sk-ba50663eb7": (None, 808.34),    # Julie (BBB): giữ tới hết cuộc gọi, bỏ khoảng 4,5 phút bình luận phía sau
    "sk-44a4e56c05": None, "sk-58167b7ca4": None, "sk-6dd9e635f8": None, "sk-905b4081bd": None,
    "sk-a5587448ba": None, "sk-eb417b41f4": None, "sk-f75716cfe1": None,
    "sk-349bc9268d": None, "sk-34f0708ec2": None, "sk-37b11ce818": None, "sk-52a9d72ed7": None,
    "sk-5a1010b913": None, "sk-839ce048a3": None, "sk-8ea6cd106c": None, "sk-e2477f4d9a": None,
    "sk-eb3ca83bdf": None,
}
SUMITKANT_EXCLUDED = {
    "sk-0713d8e7b0": "narrator commentary interleaved throughout the call (anti-scam advice would be labelled PHISHING)",
    "sk-723705cfca": "not English (detected hi)",
}


def row(id_: str, source: str, type_: str, label: str, text: str, cluster: str, transcript: str, **meta) -> dict:
    text, masked = mask_phones(text)
    return {"id": id_, "source": source, "type": type_, "label_name": label, "label": int(label == "PHISHING"),
            "synthetic": False, "cluster_key": cluster, "transcript": transcript, "text": text,
            "text_plain": plain(text), "phones_masked": masked, "meta": meta}


def rivalcults(dropped: Counter) -> list[dict]:
    path = RAW / "rivalcults" / "extracted" / "FullTranscriptData.csv"
    rows = []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for item in csv.DictReader(handle):
            if item["ID"] in RIVALCULTS_DROP:
                dropped["rivalcults: overlaps robocall test/tune"] += 1
                continue
            text = re.sub(r"\s+", " ", item["Content"]).strip()
            if len(text.split()) < MIN_WORDS:
                dropped[f"rivalcults: < {MIN_WORDS} words"] += 1
                continue
            video = re.search(r"(?:v=|youtu\.be/)([\w-]{11})", item["Source"])
            cluster = "rc-" + (video.group(1) if video else hashlib.sha1(item["Source"].encode()).hexdigest()[:10]
                               if item["Source"].strip() else "row" + item["ID"])
            channel = re.search(r"ab_channel=([^&]+)", item["Source"])
            rows.append(row(f"rc-{int(item['ID']):03d}", "rivalcults", "scam call opening (YouTube scam-baiting)",
                            "PHISHING", text, cluster, "YouTube auto-captions, manually amended by dataset author",
                            source_id=item["ID"], channel=channel.group(1).strip() if channel else None))
    return rows


def docx_xml(path: Path) -> str:
    """word/document.xml của một file docx; đọc thẳng local header khi mục lục zip bị hỏng (Transcripts/86.docx)."""
    try:
        with zipfile.ZipFile(path) as archive:
            return archive.read("word/document.xml").decode("utf-8")
    except zipfile.BadZipFile:
        data, pos = path.read_bytes(), 0
        while (pos := data.find(b"PK\x03\x04", pos)) >= 0:
            name_len, extra_len = struct.unpack("<HH", data[pos + 26:pos + 30])
            start = pos + 30 + name_len + extra_len
            if data[pos + 30:pos + 30 + name_len] == b"word/document.xml":
                return zlib.decompressobj(-15).decompress(data[start:]).decode("utf-8")
            pos = start
        raise


def docx_lines(path: Path) -> list[str]:
    xml = docx_xml(path)
    paragraphs = re.findall(r"<w:p[ >].*?</w:p>", xml, re.S)
    texts = ("".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", p)) for p in paragraphs)
    return [t.replace("&amp;", "&").replace("&apos;", "'").replace("&quot;", '"') for t in texts if t.strip()]


def xlsx_rows(path: Path) -> list[dict]:
    with zipfile.ZipFile(path) as archive:
        shared = re.findall(r"<si>.*?<t[^>]*>([^<]*)</t>.*?</si>", archive.read("xl/sharedStrings.xml").decode(), re.S)
        sheet = archive.read("xl/worksheets/sheet1.xml").decode()
    table = []
    for r in re.findall(r"<row [^>]*>(.*?)</row>", sheet, re.S):
        cells = {}
        for ref, attrs, value in re.findall(r'<c r="([A-Z]+)\d+"([^>]*)>(?:<f>.*?</f>)?<v>([^<]*)</v>', r, re.S):
            cells[ref] = shared[int(value)] if 't="s"' in attrs else value
        if cells:
            table.append(cells)
    header = table[0]
    return [{header[k]: v for k, v in cells.items() if k in header} for cells in table[1:]]


def uci(dropped: Counter, cut_log: list) -> list[dict]:
    root = next((RAW / "uci_beatscams" / "extracted").glob("study-*"))
    info = {str(int(float(r["Call Number"]))): r for r in xlsx_rows(root / "CallInfo.xlsx") if r.get("Call Number")}
    rows = []
    for path in sorted((root / "Transcripts").glob("*.docx"), key=lambda p: int(p.stem)):
        call = path.stem
        turns, cut_at = [], None
        for line in docx_lines(path):
            match = UCI_LINE.match(line)
            if not match:
                continue
            content = BRACKETS.sub(" ", CENSORED.sub(NAME_FILL, match.group(2)))
            content = re.sub(r"\s+", " ", content).strip(" -–—")
            if UCI_DEBRIEF.search(content):
                cut_at = content[:100]
                break
            if content:
                turns.append(("A" if match.group(1).lower() == "attacker" else "B") + ": " + content)
        cut_log.append({"call": call, "debrief_cut": cut_at is not None})
        text = "\n".join(turns)
        if len(plain(text).split()) < MIN_WORDS:
            dropped[f"uci: < {MIN_WORDS} words after removing the debrief"] += 1
            continue
        meta = info.get(call, {})
        script = meta.get("Script Number")
        if script is None:
            dropped["uci: call missing from CallInfo.xlsx"] += 1
            continue
        script = str(int(float(script)))
        rows.append(row(f"uci-{int(call):03d}", "uci_beatscams", "targeted scam call to students (UCI study)", "PHISHING",
                        text, f"uci-script-{script}", "human transcript (UCI study team)", source_id=call,
                        script=script, success=meta.get("Success?"), debrief_cut=cut_at is not None))
    return rows


def sumitkant(dropped: Counter) -> list[dict]:
    rows = []
    for line in (RAW / "sumitkant" / "transcripts_whisper_en.jsonl").open(encoding="utf-8"):
        call = json.loads(line)
        if call["id"] in SUMITKANT_EXCLUDED:
            dropped["sumitkant: " + SUMITKANT_EXCLUDED[call["id"]]] += 1
            continue
        keep = SUMITKANT_KEEP[call["id"]]
        start, end = keep if keep else (None, None)
        segments = [s for s in call["segments"] if (start is None or s[0] >= start) and (end is None or s[0] < end)]
        chunks, current = [], []
        for segment in segments:
            current.append(segment[2])
            if sum(len(t.split()) for t in current) >= CHUNK_WORDS:
                chunks.append(current)
                current = []
        if current:
            if chunks and sum(len(t.split()) for t in current) < MIN_LAST_CHUNK:
                chunks[-1] += current
            else:
                chunks.append(current)
        for index, chunk in enumerate(chunks):
            text = " ".join(chunk)
            if len(text.split()) < MIN_WORDS:
                dropped[f"sumitkant: chunk < {MIN_WORDS} words"] += 1
                continue
            kind = "scam call (YouTube recording)" if call["label"] == "PHISHING" else "customer service call (YouTube)"
            rows.append(row(f"{call['id']}-{index:02d}", "sumitkant", kind, call["label"], text, call["id"],
                            "Whisper distil-large-v3 (int8, cpu), service pipeline", source_id=call["id"],
                            title=call["title"], chunk=index, chunks=len(chunks), kept_seconds=[start, end]))
    return rows


def load(split: str) -> list[dict]:
    path = PROCESSED / f"{split}.jsonl"
    return [json.loads(line) for line in path.open(encoding="utf-8")] if path.is_file() else []


def ngrams(text: str, n: int = CONTAINMENT_NGRAM) -> set[str]:
    words = re.sub(r"[^a-z0-9 ]", " ", text.lower()).split()
    return {" ".join(words[i:i + n]) for i in range(len(words) - n + 1)}


def leakage(rows: list[dict]) -> tuple[set[str], dict]:
    """Mẫu mới trùng tập đánh giá: Jaccard 5-gram >= 0,8 (near_duplicate_pairs) hoặc >= 20% 8-gram của mẫu mới nằm trong
    một dòng của tập đánh giá (bắt trường hợp đoạn ngắn nằm trong một cuộc dài hơn)."""
    texts = [r["text_plain"] for r in rows]
    flagged, report = set(), {}
    for split in GUARDED + EXISTING:
        other = load(split)
        if not other:
            report[split] = "missing"
            continue
        other_texts = [o.get("text_plain") or plain(o["text"]) for o in other]
        near = {rows[i]["id"] for i, _, _ in near_duplicate_pairs(texts, other_texts)}
        index = defaultdict(set)
        for j, t in enumerate(other_texts):
            for g in ngrams(t):
                index[g].add(j)
        contained = set()
        for r, t in zip(rows, texts):
            grams = ngrams(t)
            hits = Counter(j for g in grams for j in index.get(g, ()))
            if grams and hits and max(hits.values()) / len(grams) >= CONTAINMENT_MAX:
                contained.add(r["id"])
        report[split] = {"rows": len(other), "near_duplicate_new_ids": sorted(near),
                         "contained_new_ids": sorted(contained)}
        if split in GUARDED:
            flagged |= near | contained
    return flagged, report


def main() -> int:
    dropped, cut_log = Counter(), []
    rows = rivalcults(dropped) + uci(dropped, cut_log) + sumitkant(dropped)
    seen, unique = {}, []
    for r in rows:
        key = sha256_text(r["text_plain"].lower())
        if key in seen:
            dropped["exact duplicate inside new data"] += 1
            continue
        seen[key] = r["id"]
        unique.append(r)
    internal = sorted((unique[min(i, j)]["id"], unique[max(i, j)]["id"], s)
                      for i, j, s in near_duplicate_pairs([r["text_plain"] for r in unique]))
    twins = {b for _, b, s in internal if s >= INTERNAL_DUP}
    dropped[f"near-duplicate inside new data (Jaccard >= {INTERNAL_DUP})"] += len(twins)
    unique = [r for r in unique if r["id"] not in twins]
    flagged, leak = leakage(unique)
    kept = [r for r in unique if r["id"] not in flagged]
    dropped["near-duplicate / contained in a guarded evaluation set"] += len(unique) - len(kept)
    OUT.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in kept), encoding="utf-8")
    words = Counter()
    for r in kept:
        words[(r["source"], r["label_name"])] += len(r["text_plain"].split())
    report = {
        "rows": len(kept),
        "by_source_label": {f"{s}/{l}": n for (s, l), n in sorted(Counter((r["source"], r["label_name"]) for r in kept).items())},
        "words_by_source_label": {f"{s}/{l}": n for (s, l), n in sorted(words.items())},
        "clusters_by_source": {s: len({r["cluster_key"] for r in kept if r["source"] == s}) for s in sorted({r["source"] for r in kept})},
        "phones_or_emails_masked": sum(r["phones_masked"] for r in kept),
        "dropped": dict(sorted(dropped.items())),
        "uci_debrief_cut": sum(c["debrief_cut"] for c in cut_log), "uci_no_debrief": sum(not c["debrief_cut"] for c in cut_log),
        "near_duplicates_inside_new_data": internal,
        "leakage": leak,
        "sumitkant_keep_seconds": {k: v for k, v in SUMITKANT_KEEP.items() if v},
        "sumitkant_excluded": SUMITKANT_EXCLUDED,
    }
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("rows", "by_source_label", "clusters_by_source", "dropped",
                                             "uci_debrief_cut", "uci_no_debrief")}, ensure_ascii=False, indent=1))
    print("internal near-duplicates:", len(internal))
    for split, value in leak.items():
        print(split, value if isinstance(value, str) else
              {"rows": value["rows"], "near": len(value["near_duplicate_new_ids"]), "contained": len(value["contained_new_ids"])})
    return 0


if __name__ == "__main__":
    sys.exit(main())
