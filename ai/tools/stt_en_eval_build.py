"""Dựng bộ đánh giá nhận dạng tiếng Anh (bước E2) từ dữ liệu thô đã tải bằng tools/stt_en_eval_fetch.py.

Chạy trong container của AI service, cần thêm pyarrow chỉ cho công cụ này (không thêm vào service):

    docker run --rm --user root -v "<ai>:/work" -w /work ivpds/ai:test \
        sh -c "pip install -q pyarrow==22.0.0 && python -m tools.stt_en_eval_build"

Mỗi nguồn lấy khoảng TARGET_MINUTES phút, chọn ngẫu nhiên theo cuộc hội thoại (seed cố định), mỗi cuộc tối đa
PER_CONVERSATION_SECONDS giây, để bộ đo có nhiều người nói và nhiều cuộc khác nhau. Mỗi mẫu dài 1,5 đến 30 giây.
Kết quả: data/stt_en/eval/<nguồn>/<id>.wav (16 kHz, mono, PCM 16 bit) và data/stt_en/eval/manifest.jsonl.
Văn bản chuẩn giữ nguyên như nguồn công bố; chuẩn hóa chỉ làm lúc tính WER.
"""

import io
import json
import random
import re
import sys
import wave
import zipfile
from collections import defaultdict
from pathlib import Path

import numpy as np

RAW = Path("data/raw/stt_en")
OUT = Path("data/stt_en/eval")
SEED = 20261208
SR = 16_000
TARGET_MINUTES = 10.0
PER_CONVERSATION_SECONDS = 90.0
MIN_SECONDS, MAX_SECONDS = 1.5, 30.0
MIN_WORDS = 3


def decode(data: bytes) -> np.ndarray:
    from faster_whisper.audio import decode_audio

    return decode_audio(io.BytesIO(data), sampling_rate=SR)


def write_wav(path: Path, samples: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(SR)
        out.writeframes(pcm.tobytes())


class Candidate:
    """Một mẫu có thể chọn; âm thanh chỉ được giải mã khi được chọn."""

    def __init__(self, source, conversation, sample_id, reference, loader, seconds=None, extra=None):
        self.source, self.conversation, self.id = source, conversation, sample_id
        self.reference, self.loader, self.seconds, self.extra = reference, loader, seconds, extra or {}


def pick(candidates: list[Candidate], source: str) -> list[dict]:
    """Chọn theo cuộc hội thoại tới khi đủ thời lượng; trả về các dòng manifest."""
    rng = random.Random(f"{SEED}-{source}")
    by_conversation = defaultdict(list)
    for item in candidates:
        if len(item.reference.split()) >= MIN_WORDS and "<" not in item.reference:
            by_conversation[item.conversation].append(item)
    conversations = sorted(by_conversation)
    rng.shuffle(conversations)
    rows, total = [], 0.0
    for conversation in conversations:
        items = by_conversation[conversation]
        rng.shuffle(items)
        used = 0.0
        for item in items:
            if total >= TARGET_MINUTES * 60 or used >= PER_CONVERSATION_SECONDS:
                break
            if item.seconds is not None and not MIN_SECONDS <= item.seconds <= MAX_SECONDS:
                continue
            samples = item.loader()
            seconds = len(samples) / SR
            if not MIN_SECONDS <= seconds <= MAX_SECONDS:
                continue
            safe = re.sub(r"[^A-Za-z0-9_.-]", "_", item.id)[:120]
            relative = f"{source}/{safe}.wav"
            write_wav(OUT / relative, samples)
            rows.append({"id": f"{source}/{safe}", "source": source, "conversation": str(conversation),
                         "audio": relative, "reference": item.reference.strip(),
                         "durationSeconds": round(seconds, 3)} | item.extra)
            used += seconds
            total += seconds
        if total >= TARGET_MINUTES * 60:
            break
    print(f"{source}: {len(rows)} samples, {total / 60:.1f} min, {len({r['conversation'] for r in rows})} conversations",
          flush=True)
    return rows


# ----------------------------------------------------------------------------------------- sources


def parquet_rows(path: Path):
    import pyarrow.parquet as pq

    table = pq.read_table(path)
    return table.to_pylist()


def harper_valley() -> list[Candidate]:
    archive = zipfile.ZipFile(RAW / "harper_valley" / "harper_valley.zip")
    names = archive.namelist()
    root = names[0].split("/")[0]
    cache: dict[str, np.ndarray] = {}

    def channel(sid: str, role: str) -> np.ndarray:
        key = f"{sid}/{role}"
        if key not in cache:
            cache.clear()
            cache[key] = decode(archive.read(f"{root}/data/audio/{role}/{sid}.wav"))
        return cache[key]

    candidates = []
    for name in sorted(n for n in names if "/data/transcript/" in n and n.endswith(".json")):
        sid = Path(name).stem
        segments = json.loads(archive.read(name))
        # Ghép các đoạn liền nhau của cùng một người (cách nhau dưới 1,5 s) thành câu dài hơn, tối đa 25 s.
        merged = []
        for seg in sorted(segments, key=lambda s: (s["speaker_role"], s["offset_ms"])):
            text = (seg.get("human_transcript") or "").strip()
            if not text:
                continue
            start, end = seg["offset_ms"], seg["offset_ms"] + seg["duration_ms"]
            last = merged[-1] if merged else None
            if (last and last["role"] == seg["speaker_role"] and start - last["end"] < 1500
                    and end - last["start"] <= 25_000):
                last["end"], last["text"] = end, f"{last['text']} {text}"
            else:
                merged.append({"role": seg["speaker_role"], "start": start, "end": end, "text": text})
        for index, seg in enumerate(merged):
            def load(sid=sid, seg=seg):
                audio = channel(sid, seg["role"])
                return audio[int(seg["start"] * SR / 1000):int(seg["end"] * SR / 1000)]
            candidates.append(Candidate("harper_valley", sid, f"{sid}_{seg['role']}_{index:03d}", seg["text"], load,
                                        (seg["end"] - seg["start"]) / 1000, {"speakerRole": seg["role"]}))
    return candidates


def from_parquet(source: str, files: list[str], conversation, text_key: str, seconds=None, extra=None):
    candidates = []
    for file_name in files:
        for row in parquet_rows(RAW / file_name):
            audio = row["audio"]
            data = audio["bytes"]
            candidates.append(Candidate(source, conversation(row), row.get("id") or row.get("segment_id")
                                        or row.get("audio_id") or audio.get("path"), row[text_key] or "",
                                        lambda data=data: decode(data), seconds(row) if seconds else None,
                                        extra(row) if extra else None))
    return candidates


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    rows += pick(harper_valley(), "harper_valley")
    rows += pick(from_parquet("earnings22", [f"earnings22/{p.name}" for p in sorted((RAW / "earnings22").glob("*.parquet"))],
                              lambda r: r["file_id"], "transcription",
                              lambda r: r["end_ts"] - r["start_ts"]), "earnings22")
    for mic in ("ihm", "sdm"):
        rows += pick(from_parquet(f"ami_{mic}", [f"ami/{mic}-test-00000-of-00004.parquet"],
                                  lambda r: r["meeting_id"], "text", lambda r: r["end_time"] - r["begin_time"]),
                     f"ami_{mic}")
    for split in ("test_clean", "test_other"):
        rows += pick(from_parquet(f"librispeech_{split}", [f"librispeech/{split}.parquet"],
                                  lambda r: f"{r['speaker_id']}-{r['chapter_id']}", "text"), f"librispeech_{split}")
    rows += pick(from_parquet("peoples_speech", [f"peoples_speech/{p.name}"
                                                 for p in sorted((RAW / "peoples_speech").glob("*.parquet"))],
                              lambda r: r["id"].rsplit("_", 1)[0], "text", lambda r: r["duration_ms"] / 1000),
                 "peoples_speech")
    manifest = OUT / "manifest.jsonl"
    manifest.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(f"manifest: {len(rows)} samples, {sum(r['durationSeconds'] for r in rows) / 60:.1f} min -> {manifest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
