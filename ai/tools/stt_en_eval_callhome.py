"""Thêm CallHome English vào bộ đánh giá E2: ghép audio Hugging Face (talkbank/callhome) với transcript TalkBank.

Bản trên Hugging Face không ghi mã cuộc gọi, nên mỗi dòng audio được ghép với file .cha của TalkBank có cùng nhịp đổi
lượt: thời điểm bắt đầu các lượt lời (trừ đi lượt đầu) phải trùng nhau. Chỉ nhận ghép khi ít nhất MATCH_RATIO số lượt
khớp trong vòng 50 ms; không khớp thì bỏ cuộc đó (không đoán).

Chạy trong container của AI service (cần pyarrow chỉ cho công cụ này):
    docker run --rm --user root -v "<ai>:/work" -w /work ivpds/ai:test \
        sh -c "pip install -q pyarrow==21.0.0 && python -m tools.stt_en_eval_callhome"

Văn bản chuẩn: bỏ ký hiệu CHAT (sự kiện &=..., mảnh từ &+..., chú thích [...], dấu kết thúc +...), bỏ hẳn câu có phần
nghe không rõ (xxx, yyy, www) hoặc nói chồng (⌈ ⌉ ⌊ ⌋, [<], [>]), vì khi đó văn bản chuẩn không khớp với âm thanh.
License: CC BY-NC-SA 4.0, chỉ dùng phi thương mại. Trích dẫn: Canavan, Graff & Zipperlen (1997), CALLHOME American
English Speech LDC97S42; TalkBank doi:10.21415/T5KP54.
"""

import json
import random
import re
import sys
import zipfile
from pathlib import Path

import numpy as np

from tools.stt_en_eval_build import OUT, RAW, SEED, SR, decode, write_wav

MATCH_RATIO = 0.8
TARGET_MINUTES = 10.0
PER_CONVERSATION_SECONDS = 60.0
_BULLET = re.compile(r"\x15?(\d+)_(\d+)\x15?")


def clean_chat(text: str) -> str | None:
    """Chuyển một câu CHAT thành văn bản thường; None nếu câu không dùng làm chuẩn được."""
    if re.search(r"\b(xxx|yyy|www)\b|[⌈⌉⌊⌋]|\[<\]|\[>\]", text):
        return None
    text = _BULLET.sub(" ", text)
    text = re.sub(r"\[[^\]]*\]", " ", text)          # chú thích [...]
    text = re.sub(r"&=\S+", " ", text)                 # sự kiện: &=laughs
    text = re.sub(r"&\+\S+", " ", text)               # mảnh từ: &+th
    text = re.sub(r"&-(\S+)", r"\1", text)             # từ đệm: &-um -> um
    text = re.sub(r"(^|\s)0\S+", " ", text)            # từ bị lược: 0is
    text = re.sub(r"\+[./!?\"^,<]*", " ", text)          # dấu kết thúc và nối: +... +/. +"
    text = re.sub(r"@\S+", "", text)                    # mã đuôi: word@l
    text = text.replace("_", " ").replace("<", " ").replace(">", " ")
    text = re.sub(r"\((\w+)\)", r"\1", text)           # (be)cause -> because
    text = re.sub(r"(?<=\w):(?=\w|\s|$)", "", text)     # kéo dài âm: so: -> so
    text = re.sub(r"[^\w' .,?!-]", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" .,?!")
    return text or None


def parse_cha(raw: str) -> list[dict]:
    """Các lượt lời có mốc thời gian: speaker, start, end (giây, theo bản ghi gốc), text (đã làm sạch hoặc None)."""
    turns = []
    for block in re.split(r"\n(?=[*%@])", raw):
        if not block.startswith("*"):
            continue
        speaker, _, body = block[1:].partition(":")
        body = body.replace("\n\t", " ")
        bullet = _BULLET.search(body)
        if not bullet:
            continue
        turns.append({"speaker": speaker.strip(), "start": int(bullet.group(1)) / 1000,
                      "end": int(bullet.group(2)) / 1000, "text": clean_chat(body)})
    return turns


def match(hf_starts: list[float], cha_turns: list[dict]) -> tuple[float, float]:
    """Độ khớp và độ lệch thời gian (giây) giữa nhịp đổi lượt của audio HF và một file .cha."""
    if not hf_starts or not cha_turns:
        return 0.0, 0.0
    best = (0.0, 0.0)
    cha_starts = np.array([t["start"] for t in cha_turns])
    # Thử ghép lượt đầu của HF với từng lượt trong 20 lượt đầu của .cha (đoạn trên HF có thể bắt đầu muộn hơn).
    for anchor in cha_starts[:20]:
        shift = anchor - hf_starts[0]
        hits = sum(bool(np.any(np.abs(cha_starts - (s + shift)) < 0.05)) for s in hf_starts[:60])
        ratio = hits / min(len(hf_starts), 60)
        if ratio > best[0]:
            best = (ratio, float(shift))
    return best


def main() -> int:
    import pyarrow.parquet as pq

    archive = zipfile.ZipFile(RAW / "callhome_talkbank" / "eng.zip")
    chats = {Path(n).stem: parse_cha(archive.read(n).decode("utf-8", "ignore"))
             for n in archive.namelist() if n.endswith(".cha")}
    rows = []
    for parquet in sorted((RAW / "callhome").glob("*.parquet")):
        rows += pq.read_table(parquet).to_pylist()
    matched = []
    for index, row in enumerate(rows):
        scores = sorted(((match(row["timestamps_start"], turns), call) for call, turns in chats.items()), reverse=True)
        (ratio, shift), call = scores[0]
        runner_up = scores[1][0][0] if len(scores) > 1 else 0.0
        status = "matched" if ratio >= MATCH_RATIO and ratio - runner_up >= 0.3 else "rejected"
        print(f"row {index}: best {call} ratio {ratio:.2f} (next {runner_up:.2f}) shift {shift:.2f}s -> {status}",
              flush=True)
        if status == "matched":
            matched.append((index, call, shift))
    rng = random.Random(f"{SEED}-callhome")
    rng.shuffle(matched)
    out_rows, total = [], 0.0
    for index, call, shift in matched:
        if total >= TARGET_MINUTES * 60:
            break
        audio = decode(rows[index]["audio"]["bytes"])
        usable = [t for t in chats[call] if t["text"] and len(t["text"].split()) >= 3]
        # Ghép các lượt liền nhau của cùng người nói (cách nhau dưới 1 s), tối đa 20 s.
        merged = []
        for turn in usable:
            last = merged[-1] if merged else None
            if last and last["speaker"] == turn["speaker"] and turn["start"] - last["end"] < 1.0 \
                    and turn["end"] - last["start"] <= 20:
                last["end"], last["text"] = turn["end"], f"{last['text']} {turn['text']}"
            else:
                merged.append(dict(turn))
        rng.shuffle(merged)
        used = 0.0
        for number, turn in enumerate(merged):
            if used >= PER_CONVERSATION_SECONDS or total >= TARGET_MINUTES * 60:
                break
            start, end = turn["start"] - shift, turn["end"] - shift
            seconds = end - start
            if start < 0 or end * SR > len(audio) or not 1.5 <= seconds <= 30:
                continue
            relative = f"callhome/{call}_{number:03d}.wav"
            write_wav(OUT / relative, audio[int(start * SR):int(end * SR)])
            out_rows.append({"id": f"callhome/{call}_{number:03d}", "source": "callhome", "conversation": call,
                             "audio": relative, "reference": turn["text"], "durationSeconds": round(seconds, 3),
                             "speaker": turn["speaker"]})
            used += seconds
            total += seconds
    path = OUT / "manifest_callhome.jsonl"
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out_rows), encoding="utf-8")
    print(f"callhome: {len(matched)}/{len(rows)} rows matched; {len(out_rows)} samples, {total / 60:.1f} min, "
          f"{len({r['conversation'] for r in out_rows})} conversations -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
