"""E5: dịch dữ liệu train tiếng Việt sang tiếng Anh (docs/PLAN_ENGLISH_SUPPORT.md, mục E5; D3: opus-mt-vi-en).

Chạy trong container AI service, model dịch tải trước bằng tools/translator_fetch.py (trên host) rồi gắn vào:
    docker run --rm -v "<ai>:/work" -v "<ai>/models/translate:/opt/models/translate:ro" -w /work ivpds/ai:test \
        python -m tools.dataset_translate_vi_en

Phạm vi (bảng E5): chỉ ivpds_generated_vi, ivpds_handwritten_vi, youtube_calls trong data/processed/train.jsonl và
validation.jsonl, giữ nguyên split và cluster. KHÔNG dịch adamtc, vlsp, các tập *_vi_context, test_real_calls.
Bỏ các dòng augmented (biến thể nhiễu tạo từ dòng gốc: lặp từ, bỏ từ, chèn câu ngoài lề): bản dịch của chúng không
thêm nội dung mới, còn nhiễu tiếng Việt dịch sang tiếng Anh thành lỗi khác hẳn; augmentation làm lại bằng tiếng Anh nếu cần.

Các bước cho mỗi hội thoại:
1. Tách lượt lời theo nhãn người nói (Người gọi/Bên gọi -> A, Người nghe/Bên nghe -> B, Người gọi 2/Bên gọi 2 -> C,
   A:/B:/C:).
2. Đổi số tiền VND (chữ hoặc số, có đơn vị nghìn/triệu/tỷ/đồng/k) sang đô la (bản địa hóa D4), dịch qua "số mốc"
   (xem SENTINELS) để model dịch không chép sai số.
3. Dịch từng câu (câu dài cắt thành đoạn <= 60 từ), beam 4.
   Áp phần "before_translation" của data/en_localization_map.json (địa danh, ngân hàng... viết tiếng Việt có dấu, vì
   model dịch sai các tên này, vd. "Hải Phòng" -> "Customs", "Viettel" -> "Otttel").
4. Áp phần "replacements" (tiếng Anh) của bảng bản địa hóa (thay nguyên từ).
5. Lọc tự động; dòng bị lọc ghi lý do vào báo cáo, không vào file đầu ra.

Đầu ra: data/synthetic/en_translated_from_vi.jsonl, data/synthetic/TRANSLATE_REPORT.json,
data/synthetic/en_translation_qa_sample.csv (100 mẫu cân bằng nguồn/nhãn để chấm chất lượng).
CHƯA được dùng để train cho tới khi QA đạt (tỉ lệ hỏng <= 10%).
"""

import csv
import hashlib
import json
import platform
import random
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

PROCESSED = Path("data/processed")
OUT = Path("data/synthetic")
MAP = Path("data/en_localization_map.json")
MODEL = Path("/opt/models/translate/opus-mt-vi-en")
CACHE = OUT / ".translation_cache.jsonl"   # câu nguồn -> bản dịch (cùng revision và cùng tham số), để chạy lại nhanh
SOURCES = ("ivpds_generated_vi", "ivpds_handwritten_vi", "youtube_calls")
NEVER = ("adamtc_scam_dialogues", "vlsp_ordinary_speech")
SEED = 20261208
MAX_CHUNK_WORDS = 60
VI_CHARS = re.compile(r"[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]", re.I)
SPEAKER = re.compile(r"(?:(?<=\s)|^)(Người gọi 2|Bên gọi 2|Người gọi|Bên gọi|Người nghe|Bên nghe|[ABC])\s*:\s*")
SPEAKER_CODE = {"Người gọi": "A", "Bên gọi": "A", "Người nghe": "B", "Bên nghe": "B", "Người gọi 2": "C", "Bên gọi 2": "C",
                "A": "A", "B": "B", "C": "C"}
SENTENCE = re.compile(r"(?<=[.!?])\s+")

# ------------------------------------------------------------------------------------------ money (D4)

DIGIT_WORDS = {"không": 0, "một": 1, "mốt": 1, "hai": 2, "ba": 3, "bốn": 4, "tư": 4, "năm": 5, "lăm": 5, "sáu": 6,
               "bảy": 7, "bẩy": 7, "tám": 8, "chín": 9, "mười": 10}
SCALES = {"nghìn": 1_000, "ngàn": 1_000, "k": 1_000, "triệu": 1_000_000, "củ": 1_000_000, "tỷ": 1_000_000_000,
          "tỉ": 1_000_000_000}
CURRENCY = {"đồng", "vnđ", "vnd", "đ"}
NUMBER_TOKEN = re.compile(r"^\d+(?:[.,]\d+)*$")


def _number(token: str) -> float | None:
    if NUMBER_TOKEN.match(token):
        if re.match(r"^\d{1,3}(?:\.\d{3})+$", token):        # 500.000 (dấu chấm ngăn nghìn)
            return float(token.replace(".", ""))
        return float(token.replace(",", "."))                  # 2,5 (dấu phẩy thập phân)
    return None


def parse_vnd(tokens: list[str]) -> float | None:
    """Giá trị của một cụm số tiền tiếng Việt (vd. 'ba triệu rưỡi', '2,5 tỷ', '500.000 đồng'); None nếu không phải."""
    total, group, last_scale, digit, seen_scale, any_number = 0.0, 0.0, 0, None, False, False
    for token in tokens:
        lower = token.lower()
        value = _number(token)
        if value is not None or lower in DIGIT_WORDS:
            value = value if value is not None else DIGIT_WORDS[lower]
            any_number = True
            if digit is not None and lower not in ("mươi",):
                group += digit
            digit = value
        elif lower in ("mươi", "chục"):
            digit = (digit or 1) * 10
        elif lower == "trăm":
            group += (digit or 1) * 100
            digit = None
        elif lower in ("linh", "lẻ"):
            continue
        elif lower in SCALES:
            scale = SCALES[lower]
            group += digit or 0
            total += (group or 1) * scale
            group, digit, last_scale, seen_scale = 0.0, None, scale, True
        elif lower == "rưỡi" and last_scale:
            total += last_scale / 2
        elif lower in CURRENCY:
            continue
        else:
            return None
    if not any_number:
        return None
    if digit is not None:
        # "một triệu hai" = 1,2 triệu; "500.000 đồng" = 500000
        total += digit * last_scale / 10 if seen_scale and digit < 10 else digit
    total += group
    has_currency = any(t.lower() in CURRENCY for t in tokens)
    return total if (seen_scale or has_currency) and total >= 1000 else None


def usd(amount_vnd: float, rate: int) -> int:
    """Số đô la (đã làm tròn) tương ứng một số tiền VND."""
    value = amount_vnd / rate
    step = 1 if value < 100 else 10 if value < 1_000 else 50 if value < 10_000 else 500
    return int(max(1, round(value / step) * step))


def dollars(value: int) -> str:
    return f"${value:,}"


MONEY_WORD = r"(?:\d+(?:[.,]\d+)*|không|một|mốt|hai|ba|bốn|tư|năm|lăm|sáu|bảy|bẩy|tám|chín|mười|mươi|chục|trăm|linh|lẻ)"
MONEY_RUN = re.compile(rf"\b{MONEY_WORD}(?:\s+(?:{MONEY_WORD}|nghìn|ngàn|triệu|củ|tỷ|tỉ|rưỡi))*(?:\s*(?:k|nghìn|ngàn|triệu|củ|tỷ|tỉ)\b(?:\s+rưỡi)?)?(?:\s+(?:đồng|VNĐ|VND|vnđ)|đ\b)?", re.I)
MARK_OPEN, MARK_CLOSE = "\ue000", "\ue001"   # ký tự dùng riêng (Private Use Area), không có trong dữ liệu
MARK = re.compile(MARK_OPEN + r"(\d+)" + MARK_CLOSE)


def mark_money(text: str, rate: int) -> tuple[str, list[int]]:
    """Thay mỗi số tiền VND bằng một dấu (MARK) và trả về số đô la tương ứng; số không có đơn vị tiền giữ nguyên."""
    values: list[int] = []

    def replace(match: re.Match) -> str:
        raw = match.group(0)
        value = parse_vnd(re.findall(r"\d+(?:[.,]\d+)*|k\b|đ\b|[^\W\d_]+", raw, re.I))
        if value is None:
            return raw
        values.append(usd(value, rate))
        return f"{MARK_OPEN}{len(values) - 1}{MARK_CLOSE}"

    return MONEY_RUN.sub(replace, text), values


def convert_money(text: str, rate: int) -> tuple[str, int]:
    """Đổi các số tiền VND trong câu tiếng Việt sang đô la (vd. 'năm triệu đồng' -> '$200'), để đọc và để test."""
    marked, values = mark_money(text, rate)
    return MARK.sub(lambda m: dollars(values[int(m.group(1))]), marked), len(values)


# Số tiền được dịch qua "số mốc": opus-mt-vi-en hay chép sai số tiền bất kỳ ("$36" -> "$336", "320 USD" -> "$220",
# "48000 USD" -> "$4850"; thử 2026-12-08), nhưng giữ đúng các số tròn trăm (9-11/12 câu thử). Mỗi số tiền trong một
# câu được thay bằng một số mốc "<mốc> USD" trước khi dịch, rồi số mốc trong bản dịch ($500, 500 dollars, 500 bucks,
# five hundred dollars...) được thay lại bằng số thật. Không tìm thấy số mốc -> loại dòng (money_lost).
SENTINELS = {500: ("five hundred", "năm trăm"), 300: ("three hundred", "ba trăm"), 200: ("two hundred", "hai trăm"),
             700: ("seven hundred", "bảy trăm"), 900: ("nine hundred", "chín trăm"), 400: ("four hundred", "bốn trăm"),
             600: ("six hundred", "sáu trăm"), 800: ("eight hundred", "tám trăm")}


def protect(chunk: str, values: list[int]) -> tuple[str, list[tuple[int, int]]] | None:
    """Thay các dấu tiền trong một câu bằng số mốc chưa xuất hiện trong câu; None nếu không đủ số mốc."""
    free = [s for s, (_, vi) in SENTINELS.items() if not re.search(rf"\b{s}\b|{vi}", chunk, re.I)]
    if len(MARK.findall(chunk)) > len(free):
        return None
    mapping: list[tuple[int, int]] = []

    def replace(match: re.Match) -> str:
        sentinel = free[len(mapping)]
        mapping.append((sentinel, values[int(match.group(1))]))
        return f"{sentinel} USD"

    return MARK.sub(replace, chunk), mapping


def restore(english: str, mapping: list[tuple[int, int]]) -> str | None:
    """Thay số mốc trong bản dịch bằng số tiền thật; None nếu một số mốc bị mất."""
    for sentinel, value in mapping:
        words = SENTINELS[sentinel][0]
        pattern = (rf"(?:\$\s?{sentinel}(?!\d|[,.]\d)(?:\.00)?(?:\s*\(U\.S\.\))?"
                   rf"|\b{sentinel}\s*(?:-\s*)?(?:USD|dollars?|bucks)\b"
                   rf"|\b(?:an?\s+)?{words}\s*(?:-\s*)?(?:dollars?|bucks)\b)")
        english, found = re.subn(pattern, dollars(value), english, flags=re.I)
        if not found:
            return None
    return english


# ------------------------------------------------------------------------------------------- dialogue


def turns_of(text: str) -> list[tuple[str | None, str]]:
    """[(mã người nói hoặc None, lời)]; hội thoại không có nhãn trả về một lượt với mã None."""
    parts = SPEAKER.split(text)
    if len(parts) == 1:
        return [(None, text.strip())]
    turns = [(None, parts[0].strip())] if parts[0].strip() else []
    for code, words in zip(parts[1::2], parts[2::2]):
        if words.strip():
            turns.append((SPEAKER_CODE[code], words.strip()))
    return turns


def chunks_of(turn: str) -> list[str]:
    """Câu (và đoạn <= MAX_CHUNK_WORDS từ cho câu quá dài, như transcript ASR ít dấu câu) để dịch."""
    out = []
    for sentence in SENTENCE.split(turn):
        words = sentence.split()
        for start in range(0, len(words), MAX_CHUNK_WORDS):
            piece = " ".join(words[start:start + MAX_CHUNK_WORDS])
            if piece:
                out.append(piece)
    return out


def localize(text: str, replacements: dict[str, str]) -> tuple[str, int]:
    """Thay nguyên từ theo bảng (dùng cho cả bảng tiếng Việt trước khi dịch và bảng tiếng Anh sau khi dịch)."""
    count = 0
    for source in sorted(replacements, key=len, reverse=True):
        text, n = re.subn(rf"(?<![\w&]){re.escape(source)}(?![\w&])", replacements[source], text)
        count += n
    return text, count


# --------------------------------------------------------------------------------------------- filters


def filter_reason(vi: str, en: str) -> str | None:
    """Lý do loại một bản dịch, hoặc None nếu đạt."""
    words_en, words_vi = en.split(), vi.split()
    if not words_en:
        return "empty"
    if VI_CHARS.search(en):
        return "vietnamese_left"
    if re.search(r"\b(\w+)(?:\W+\1\b){4,}", en, re.I):
        return "repetition"
    lowered = [w.lower().strip(".,!?") for w in words_en]
    grams = Counter(tuple(lowered[i:i + 3]) for i in range(len(lowered) - 2))
    if grams and grams.most_common(1)[0][1] >= 5 and grams.most_common(1)[0][1] / max(1, len(lowered)) > 0.08:
        return "repetition"
    ratio = len(words_en) / max(1, len(words_vi))
    if ratio < 0.45 or ratio > 2.2:
        return "length_ratio"
    if re.search(r"\b(VND|dong|dongs|VNĐ|USD)\b", en):
        return "unconverted_money"
    return None


# ---------------------------------------------------------------------------------------------- translate


class Translator:
    def __init__(self, path: Path):
        import torch
        from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

        self.torch = torch
        self.tokenizer = AutoTokenizer.from_pretrained(path)
        self.model = AutoModelForSeq2SeqLM.from_pretrained(path).eval()

    def __call__(self, all_sentences: list[str], batch_size: int = 48, cache: dict[str, str] | None = None) -> list[str]:
        # Dữ liệu sinh theo mẫu lặp lại nhiều câu giống hệt: chỉ dịch mỗi câu khác nhau một lần (và chưa có trong cache).
        cache = {} if cache is None else cache
        sentences = sorted(set(all_sentences) - set(cache))
        print(f"{len(all_sentences)} sentences, {len(set(all_sentences))} distinct, {len(sentences)} not cached", flush=True)
        order = sorted(range(len(sentences)), key=lambda i: len(sentences[i]))
        result = [""] * len(sentences)
        started = time.time()
        for start in range(0, len(order), batch_size):
            batch = order[start:start + batch_size]
            encoded = self.tokenizer([sentences[i] for i in batch], return_tensors="pt", padding=True, truncation=True,
                                     max_length=256)
            with self.torch.inference_mode():
                output = self.model.generate(**encoded, max_new_tokens=256, max_length=None, num_beams=4)
            for index, text in zip(batch, self.tokenizer.batch_decode(output, skip_special_tokens=True)):
                result[index] = text.strip()
            if (start // batch_size) % 50 == 0:
                done = start + len(batch)
                print(f"translated {done}/{len(order)} sentences, {done / max(1e-9, time.time() - started):.1f}/s", flush=True)
        cache.update(zip(sentences, result))
        return [cache[s] for s in all_sentences]


def load_rows() -> list[dict]:
    rows = []
    for split in ("train", "validation"):
        for line in (PROCESSED / f"{split}.jsonl").open(encoding="utf-8"):
            r = json.loads(line)
            r["split"] = split
            rows.append(r)
    return rows


def main(argv: list[str]) -> int:
    localization = json.loads(MAP.read_text(encoding="utf-8"))
    rate = localization["vnd_per_usd"]
    rows = load_rows()
    input_counts = Counter((r["split"], r["source"], r["label_name"]) for r in rows if r["source"] in SOURCES)
    chosen = [r for r in rows if r["source"] in SOURCES and not r.get("augmented")]
    assert not any(r["source"] in NEVER for r in chosen)
    limit = next((int(a.split("=")[1]) for a in argv if a.startswith("--limit=")), None)
    if limit:
        chosen = chosen[:limit]

    plan, pieces, mappings, money, pre_localized = [], [], [], 0, 0
    for r in chosen:
        turns = []
        for code, words in turns_of(r["text"]):
            words, values = mark_money(words, rate)
            money += len(values)
            words, pre = localize(words, localization["before_translation"])
            pre_localized += pre
            chunks = chunks_of(words)
            parts = [protect(chunk, values) for chunk in chunks]
            turns.append((code, len(pieces), len(chunks)))
            pieces += [part[0] if part else MARK.sub("", chunk) for part, chunk in zip(parts, chunks)]
            mappings += [part[1] if part else None for part in parts]
        plan.append(turns)
    print(f"{len(chosen)} dialogues, {len(pieces)} sentences to translate, {money} money amounts converted", flush=True)
    revision = json.loads((MODEL.parent / "PROVENANCE.json").read_text(encoding="utf-8"))["opus-mt-vi-en"]["revision"]
    cache_key = f"{revision} beams=4 max_new_tokens=256"
    cache = {}
    if CACHE.is_file():
        lines = CACHE.read_text(encoding="utf-8").splitlines()
        if lines and json.loads(lines[0]).get("key") == cache_key:
            cache = {item["vi"]: item["en"] for item in map(json.loads, lines[1:])}
    started = time.time()
    raw = Translator(MODEL)(pieces, cache=cache)
    seconds = time.time() - started
    translated = [restore(en, mapping) if mapping is not None else None for en, mapping in zip(raw, mappings)]
    OUT.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps({"key": cache_key}) + "\n" + "".join(
        json.dumps({"vi": vi, "en": en}, ensure_ascii=False) + "\n" for vi, en in sorted(cache.items())), encoding="utf-8")
    output, reasons, localized_total = [], Counter(), 0
    rejected = defaultdict(list)
    for r, turns in zip(chosen, plan):
        en_turns = []
        if any(translated[start + i] is None for _, start, count in turns for i in range(count)):
            reasons["money_lost"] += 1
            rejected["money_lost"].append(r["id"])
            continue
        for code, start, count in turns:
            words = " ".join(translated[start:start + count])
            en_turns.append(f"{code}: {words}" if code else words)
        text, localized = localize(" ".join(en_turns), localization["replacements"])
        localized_total += localized
        plain = re.sub(r"(?:(?<=\s)|^)[ABC]:\s*", "", text).strip()
        reason = filter_reason(r["text_plain"], plain)
        if reason:
            reasons[reason] += 1
            rejected[reason].append(r["id"])
            continue
        output.append({"id": f"en-tr-{r['id']}", "language": "en", "synthetic": True,
                       "source": f"translated_from_vi:{r['source']}", "translated_from_id": r["id"],
                       "translator": "Helsinki-NLP/opus-mt-vi-en", "translator_revision": revision,
                       "localized": localized > 0, "localization_map_version": localization["version"],
                       "split": r["split"], "domain": r["domain"], "type": r["type"], "cluster": r["cluster"],
                       "label": r["label"], "label_name": r["label_name"], "speakers": r.get("speakers"),
                       "short": r.get("short"), "real_source": not r["synthetic"], "text": text, "text_plain": plain})
    OUT.mkdir(parents=True, exist_ok=True)
    out_path = OUT / "en_translated_from_vi.jsonl"
    out_path.write_text("".join(json.dumps(o, ensure_ascii=False) + "\n" for o in output), encoding="utf-8")

    report = {
        "created": time.strftime("%Y-%m-%d %H:%M:%S"), "translator": "Helsinki-NLP/opus-mt-vi-en", "revision": revision,
        "localization_map_version": localization["version"], "vnd_per_usd": rate,
        "input_rows_in_scope": {"/".join(k): v for k, v in sorted(input_counts.items())},
        "skipped_augmented": sum(1 for r in rows if r["source"] in SOURCES and r.get("augmented")),
        "translated_dialogues": len(chosen), "sentences": len(pieces), "money_amounts_converted": money,
        "localization_before_translation": pre_localized, "localization_replacements": localized_total, "kept": len(output), "filtered": dict(reasons),
        "filtered_ids": {k: v[:50] for k, v in rejected.items()},
        "kept_by_source_label": {f"{s}/{l}": n for (s, l), n in sorted(Counter((o["source"], o["label_name"]) for o in output).items())},
        "kept_by_split": dict(Counter(o["split"] for o in output)),
        "translate_seconds": round(seconds, 1), "translate_seconds_note": "only sentences not already in .translation_cache.jsonl; full run without cache: 2520 s (2026-12-08)", "hardware": f"{platform.processor() or platform.machine()} CPU, torch threads",
        "output_sha256": hashlib.sha256(out_path.read_bytes()).hexdigest(),
        "status": "NOT FOR TRAINING until QA (en_translation_qa_sample.csv) passes: broken <= 10%",
    }
    (OUT / "TRANSLATE_REPORT.json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    by_original = {r["id"]: r for r in chosen}
    rng = random.Random(SEED)
    strata = defaultdict(list)
    for o in output:
        strata[(o["source"], o["label_name"])].append(o)
    sample, keys = [], sorted(strata)
    while len(sample) < 100 and any(strata.values()):
        for key in keys:
            if strata[key] and len(sample) < 100:
                sample.append(strata[key].pop(rng.randrange(len(strata[key]))))
    with (OUT / "en_translation_qa_sample.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "source", "label_name", "type", "vietnamese", "english", "rating (good/usable/broken)",
                         "label_still_correct (yes/no)", "note", "reviewer"])
        for o in sample:
            writer.writerow([o["id"], o["source"], o["label_name"], o["type"], by_original[o["translated_from_id"]]["text"],
                             o["text"], "", "", "", ""])
    print(json.dumps({k: report[k] for k in ("translated_dialogues", "sentences", "kept", "filtered", "translate_seconds")}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
