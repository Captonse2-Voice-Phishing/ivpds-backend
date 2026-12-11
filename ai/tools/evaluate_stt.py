"""Chạy FFmpeg + Whisper trên các file audio thật và in ra bản ghi đánh giá cho từng file.

Cách dùng (chạy trong container của AI service):

    docker compose run --rm -v D:/duong-dan/toi/audio:/samples:ro ai python -m tools.evaluate_stt /samples

Với mỗi file audio, nếu có file văn bản cùng tên đuôi ``.txt`` (ví dụ ``cuoc-goi-1.m4a`` và
``cuoc-goi-1.txt``) chứa nội dung chuẩn do người nghe gõ lại, công cụ tính thêm tỉ lệ lỗi từ (WER).
Không có file ``.txt`` thì chỉ in transcript, không đưa ra con số chất lượng nào.

Chế độ thứ hai (bước E2 của docs/PLAN_ENGLISH_SUPPORT.md): đo một model trên một bộ đánh giá có manifest
(mỗi dòng JSON: id, source, audio, reference, durationSeconds):

    python -m tools.evaluate_stt --manifest data/stt_en/eval/manifest.jsonl --language en \
        --model /opt/models/stt/faster-distil-whisper-large-v3 [--phone] [--live] --out training/reports/stt-en/x.jsonl

* Văn bản chuẩn và kết quả đều qua cùng một bộ chuẩn hóa trước khi so: với tiếng Anh là EnglishTextNormalizer của
  Whisper (chữ thường, bỏ dấu câu, bỏ từ đệm um/uh, số viết thống nhất), giống bảng xếp hạng Open ASR.
* WER và CER được tính gộp trên cả bộ (tổng số lỗi / tổng số từ chuẩn), theo từng nguồn.
* ``--phone``: giả lập đường điện thoại trước khi nhận dạng (8 kHz, mã hóa G.711 mu-law, rồi chuẩn hóa lại 16 kHz).
* ``--live``: nhận dạng như chế độ trực tiếp (``transcribe_samples``: giải mã tham lam, chặn số token).
* RTF = thời gian nhận dạng / thời lượng audio, đo trên CPU của container; RAM = RSS lớn nhất của tiến trình.
"""

import argparse
import json
import resource
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

from app.audio import AudioProcessor
from app.config import get_settings
from app.errors import ApiError
from app.evaluation import word_error_rate
from app.stt import WhisperTranscriber

AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".webm", ".3gp", ".amr", ".flac"}


def main(folder: str) -> int:
    """Đánh giá mọi file audio trong thư mục; in mỗi file một dòng JSON và một dòng tổng kết."""
    settings = get_settings()
    files = sorted(p for p in Path(folder).iterdir() if p.suffix.lower() in AUDIO_EXTENSIONS)
    if not files:
        print(f"No audio files found in {folder}", file=sys.stderr)
        return 1

    audio = AudioProcessor(settings.audio_processing_timeout_seconds, settings.max_audio_seconds)
    transcriber = WhisperTranscriber(
        model=settings.whisper_model,
        compute_type=settings.whisper_compute_type,
        language=settings.whisper_language,
        beam_size=settings.whisper_beam_size,
        cpu_threads=settings.whisper_cpu_threads,
    )

    error_rates: list[float] = []
    with tempfile.TemporaryDirectory() as workdir:
        normalized = Path(workdir) / "normalized.wav"
        for path in files:
            record: dict[str, object] = {"file": path.name, "whisperModel": transcriber.name}
            try:
                source = audio.probe(path)
                info = audio.normalize(path, normalized)
                started = time.perf_counter()
                transcript = transcriber.transcribe(normalized)
                record |= {
                    "audioFormat": f"{source.container} / {source.codec}",
                    "sampleRate": source.sample_rate,
                    "channels": source.channels,
                    "durationSeconds": round(info.duration_seconds, 2),
                    "language": transcript.language,
                    "processingSeconds": round(time.perf_counter() - started, 2),
                    "transcript": transcript.text,
                }
                reference_file = path.with_suffix(".txt")
                if reference_file.exists():
                    reference = reference_file.read_text(encoding="utf-8")
                    wer = word_error_rate(reference, transcript.text)
                    error_rates.append(wer)
                    record |= {"reference": reference.strip(), "wer": round(wer, 4)}
            except ApiError as error:
                record |= {"error": error.code, "message": error.message}
            print(json.dumps(record, ensure_ascii=False))

    summary: dict[str, object] = {"files": len(files), "filesWithReference": len(error_rates)}
    if error_rates:
        summary["meanWer"] = round(sum(error_rates) / len(error_rates), 4)
    print(json.dumps({"summary": summary}, ensure_ascii=False))
    return 0


def _edit_distance(reference: list, hypothesis: list) -> int:
    """Số phép thay thế + xóa + chèn ít nhất để biến ``hypothesis`` thành ``reference``."""
    previous = list(range(len(hypothesis) + 1))
    for i, ref_item in enumerate(reference, start=1):
        current = [i] + [0] * len(hypothesis)
        for j, hyp_item in enumerate(hypothesis, start=1):
            current[j] = min(previous[j - 1] + (ref_item != hyp_item), previous[j] + 1, current[j - 1] + 1)
        previous = current
    return previous[len(hypothesis)]


def english_normalizer():
    """Bộ chuẩn hóa tiếng Anh của Whisper (đi kèm transformers). Không có bảng đổi chính tả Anh-Anh sang Anh-Mỹ."""
    from transformers.models.whisper.english_normalizer import EnglishTextNormalizer

    return EnglishTextNormalizer({})


def _rss_mb() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


def _phone_line(source: Path, target: Path) -> None:
    """Giả lập đường điện thoại: 8 kHz, G.711 mu-law (FFmpeg)."""
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(source), "-ac", "1", "-ar", "8000",
                    "-c:a", "pcm_mulaw", str(target)], check=True, capture_output=True, timeout=120)


def evaluate_manifest(args: argparse.Namespace) -> int:
    """Đo một model trên bộ đánh giá; ghi từng mẫu ra --out và in tổng kết JSON."""
    from faster_whisper.audio import decode_audio

    settings = get_settings()
    normalize = english_normalizer() if args.language == "en" else None
    if normalize is None:
        from app.evaluation import normalize_words

        def normalize(text: str) -> str:
            return " ".join(normalize_words(text))

    rows = [json.loads(line) for line in Path(args.manifest).read_text(encoding="utf-8").splitlines() if line.strip()]
    if args.limit:
        rows = rows[:args.limit]
    base = Path(args.manifest).parent
    audio = AudioProcessor(settings.audio_processing_timeout_seconds, settings.max_audio_seconds)
    rss_before = _rss_mb()
    started = time.perf_counter()
    transcriber = WhisperTranscriber(model=args.model, compute_type=args.compute_type, language=args.language,
                                     beam_size=settings.whisper_beam_size, cpu_threads=settings.whisper_cpu_threads)
    load_seconds = time.perf_counter() - started
    totals = defaultdict(lambda: defaultdict(float))
    out = Path(args.out).open("w", encoding="utf-8") if args.out else None
    with tempfile.TemporaryDirectory() as workdir:
        phone, normalized = Path(workdir) / "phone.wav", Path(workdir) / "normalized.wav"
        for index, row in enumerate(rows, start=1):
            path = base / row["audio"]
            if args.phone:
                _phone_line(path, phone)
                path = phone
            info = audio.normalize(path, normalized)
            started = time.perf_counter()
            if args.live:
                hypothesis = transcriber.transcribe_samples(decode_audio(str(normalized), sampling_rate=16_000)).text
            else:
                hypothesis = transcriber.transcribe(normalized).text
            seconds = time.perf_counter() - started
            ref_norm, hyp_norm = normalize(row["reference"]), normalize(hypothesis)
            ref_words, hyp_words = ref_norm.split(), hyp_norm.split()
            word_errors = _edit_distance(ref_words, hyp_words)
            char_errors = _edit_distance(list(ref_norm.replace(" ", "")), list(hyp_norm.replace(" ", "")))
            for key in (row["source"], "ALL"):
                bucket = totals[key]
                bucket["samples"] += 1
                bucket["refWords"] += len(ref_words)
                bucket["wordErrors"] += word_errors
                bucket["refChars"] += len(ref_norm.replace(" ", ""))
                bucket["charErrors"] += char_errors
                bucket["audioSeconds"] += info.duration_seconds
                bucket["sttSeconds"] += seconds
            if out:
                out.write(json.dumps({"id": row["id"], "source": row["source"], "reference": row["reference"],
                                      "hypothesis": hypothesis, "refNorm": ref_norm, "hypNorm": hyp_norm,
                                      "refWords": len(ref_words), "wordErrors": word_errors,
                                      "audioSeconds": round(info.duration_seconds, 3), "sttSeconds": round(seconds, 3)},
                                     ensure_ascii=False) + "\n")
            if index % 50 == 0:
                print(f"{index}/{len(rows)}", file=sys.stderr, flush=True)
    if out:
        out.close()
    summary = {
        "model": transcriber.name, "language": args.language, "phone": args.phone, "live": args.live,
        "loadSeconds": round(load_seconds, 1), "peakRssMb": round(_rss_mb(), 0),
        "rssBeforeLoadMb": round(rss_before, 0), "manifest": args.manifest,
        "bySource": {
            key: {"samples": int(b["samples"]), "audioMinutes": round(b["audioSeconds"] / 60, 2),
                  "refWords": int(b["refWords"]),
                  "wer": round(b["wordErrors"] / b["refWords"], 4) if b["refWords"] else None,
                  "cer": round(b["charErrors"] / b["refChars"], 4) if b["refChars"] else None,
                  "rtf": round(b["sttSeconds"] / b["audioSeconds"], 3) if b["audioSeconds"] else None}
            for key, b in sorted(totals.items())
        },
    }
    print(json.dumps({"summary": summary}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1].startswith("--"):
        parser = argparse.ArgumentParser(description="Measure one speech-to-text model on a manifest.")
        parser.add_argument("--manifest", required=True)
        parser.add_argument("--model", required=True)
        parser.add_argument("--language", default="en")
        parser.add_argument("--compute-type", default="int8")
        parser.add_argument("--phone", action="store_true")
        parser.add_argument("--live", action="store_true")
        parser.add_argument("--limit", type=int, default=0)
        parser.add_argument("--out")
        sys.exit(evaluate_manifest(parser.parse_args()))
    if len(sys.argv) != 2:
        print("Usage: python -m tools.evaluate_stt <folder with audio files>", file=sys.stderr)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
