"""T2 (docs/PLAN_EN_TWOWAY_DATA.md): chép lời audio sumitkant bằng đúng pipeline nhận dạng tiếng Anh của AI service.

Pipeline giống tools/en_test_transcribe.py: FFmpeg chuẩn hóa (AudioProcessor) rồi distil-large-v3 (int8, CPU, beam 5,
VAD bật) qua WhisperTranscriber. Khác service ở một điểm: giới hạn độ dài audio được nới (cuộc gọi dài tới khoảng 130
phút, service chỉ nhận 10 phút). Trước khi chép lời, mỗi cuộc được đoán ngôn ngữ bằng WhisperLanguageDetector của
service (faster-whisper-base); cuộc không phải tiếng Anh thì không chép lời, chỉ ghi lại.

Nguồn audio của một cuộc:
- SCAM: file gốc trong my_folder/downloads_originals/ (trọn cuộc), không dùng các đoạn đã cắt vì trùng nội dung.
- NONSCAM: không có file gốc; ghép các đoạn segmentN*.wav theo N tăng dần (FFmpeg concat) rồi chép lời.
Nhãn lấy theo archive_folders trong PROVENANCE_en.json (archive chứa thư mục đó), không theo tên thư mục.

Chạy song song N tiến trình (mỗi tiến trình 4 luồng CPU), mỗi tiến trình một file kết quả riêng, chạy lại thì bỏ qua
cuộc đã xong. Từ thư mục ai (Git Bash cần MSYS_NO_PATHCONV=1):
    docker run --rm -e AI_API_KEY=evaluation-only-not-a-secret -v "$PWD:/work" \
        -v "$PWD/models/stt:/opt/models/stt:ro" -w /work ivpds/ai:dev \
        python -m tools.en_twoway_transcribe --worker 0 --workers 4
    python -m tools.en_twoway_transcribe --list     # in danh sách cuộc và cách chia việc, không chép lời
    python -m tools.en_twoway_transcribe --merge    # gộp kết quả các tiến trình thành transcripts_whisper_en.jsonl
"""

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

RAW = Path("data/raw/nlp_en/sumitkant")
FOLDER = RAW / "extracted" / "my_folder"
ORIGINALS = FOLDER / "downloads_originals"
OUT = RAW / "transcripts_whisper_en.jsonl"
PROVENANCE = Path("data/raw/PROVENANCE_en.json")
SEGMENT = re.compile(r"^segment(\d+)(?:_\d+)?\.wav$")
CPU_THREADS = 4
MAX_SECONDS = 4 * 3600
TIMEOUT_SECONDS = 1800


def key(name: str) -> str:
    """Tên thư mục đoạn = tên file gốc bỏ khoảng trắng và đuôi file."""
    return re.sub(r"\s+", "", Path(name).stem if name.lower().endswith((".mp3", ".wav", ".m4a")) else name)


def calls() -> list[dict]:
    """Danh sách cuộc gọi với nhãn và nguồn audio, sắp theo id."""
    archives = json.loads(PROVENANCE.read_text(encoding="utf-8"))["sumitkant"]["archive_folders"]
    label_of = {path.split("/", 1)[1]: ("PHISHING" if archive.startswith("SCAM") else "NORMAL")
                for archive, paths in archives.items() for path in paths}
    items, covered = [], set()
    for original in sorted(ORIGINALS.iterdir()):
        folder = key(original.name)
        items.append({"title": original.stem, "label": label_of["downloads_originals"], "kind": "original",
                      "files": [str(original)], "segment_folder": folder if (FOLDER / folder).is_dir() else None})
        covered.add(folder)
    for folder in sorted(p for p in FOLDER.iterdir() if p.is_dir() and p.name != ORIGINALS.name):
        if folder.name in covered:
            continue
        segments = sorted((int(m.group(1)), p) for p in folder.iterdir() if (m := SEGMENT.match(p.name)))
        numbers = [n for n, _ in segments]
        items.append({"title": folder.name, "label": label_of[folder.name], "kind": "segments",
                      "files": [str(p) for _, p in segments],
                      "segment_gaps": sorted(set(range(numbers[0], numbers[-1] + 1)) - set(numbers))})
    for item in items:
        item["id"] = "sk-" + hashlib.sha1(item["title"].encode("utf-8")).hexdigest()[:10]
        item["bytes"] = sum(Path(f).stat().st_size for f in item["files"])
        # Ước lượng độ dài để chia việc: WAV 16 kHz 16-bit = 32 kB/s; file gốc mp3 thì dùng thư mục đoạn tương ứng,
        # không có thì coi như mp3 khoảng 16 kB/s.
        wav_bytes = (sum(p.stat().st_size for p in (FOLDER / item["segment_folder"]).iterdir())
                     if item.get("segment_folder") else item["bytes"] * (2 if item["kind"] == "original" else 1))
        item["est_minutes"] = round(wav_bytes / 32_000 / 60, 1)
    return sorted(items, key=lambda i: i["id"])


def assign(items: list[dict], workers: int) -> dict[str, int]:
    """Chia việc tham lam theo độ dài ước lượng (cuộc dài trước) để các tiến trình xong gần cùng lúc."""
    load, owner = [0.0] * workers, {}
    for item in sorted(items, key=lambda i: (-i["est_minutes"], i["id"])):
        worker = load.index(min(load))
        owner[item["id"]] = worker
        load[worker] += item["est_minutes"]
    return owner


def concat(files: list[str], target: Path) -> None:
    listing = target.with_suffix(".txt")
    # Cú pháp danh sách của FFmpeg concat: đường dẫn trong nháy đơn, dấu nháy đơn bên trong viết thành '\''.
    quoted = (Path(f).resolve().as_posix().replace("'", "'\\''") for f in files)
    listing.write_text("".join(f"file '{path}'\n" for path in quoted), encoding="utf-8")
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
                    "-c", "copy", str(target)], check=True, timeout=TIMEOUT_SECONDS)


def run(worker: int, workers: int) -> int:
    from app.audio import AudioProcessor
    from app.config import Settings
    from app.language import WhisperLanguageDetector
    from app.stt import WhisperTranscriber

    settings = Settings()
    audio = AudioProcessor(TIMEOUT_SECONDS, MAX_SECONDS)
    detector = WhisperLanguageDetector(settings.language_detector_model, "int8", CPU_THREADS,
                                       settings.language_detection_windows,
                                       settings.language_detection_window_seconds,
                                       settings.language_detection_threshold)
    transcriber = WhisperTranscriber(model=settings.whisper_model_en, compute_type=settings.whisper_compute_type_en,
                                     language="en", beam_size=settings.whisper_beam_size, cpu_threads=CPU_THREADS)
    items = calls()
    owner = assign(items, workers)
    out_path = OUT.with_name(f"{OUT.stem}.w{worker}.jsonl")
    done = {json.loads(line)["id"] for line in out_path.open(encoding="utf-8")} if out_path.is_file() else set()
    mine = [i for i in items if owner[i["id"]] == worker and i["id"] not in done]
    print(f"worker {worker}: {len(mine)} calls to do", flush=True)
    with out_path.open("a", encoding="utf-8") as out, tempfile.TemporaryDirectory() as workdir:
        for item in mine:
            source = Path(item["files"][0])
            if item["kind"] == "segments":
                source = Path(workdir) / "joined.wav"
                concat(item["files"], source)
            normalized = Path(workdir) / "normalized.wav"
            info = audio.normalize(source, normalized)
            decision = detector.detect_file(normalized)
            row = {"id": item["id"], "title": item["title"], "label": item["label"], "kind": item["kind"],
                   "audioSeconds": round(info.duration_seconds, 2),
                   "detectedLanguage": decision.detected_language, "languageProbability": decision.probability,
                   "languageVotes": [[v.language, v.probability] for v in decision.votes]}
            if decision.detected_language != "en":
                row |= {"skipped": "not English", "text": None}
            else:
                started = time.perf_counter()
                transcript = transcriber.transcribe(normalized)
                row |= {"model": transcriber.name, "text": transcript.text.strip(),
                        "segments": [[s.start, s.end, s.text] for s in transcript.segments],
                        "sttSeconds": round(time.perf_counter() - started, 2)}
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            out.flush()
            print(f"worker {worker}: {item['title'][:50]} {row['audioSeconds'] / 60:.1f} min "
                  f"lang={decision.detected_language} stt={row.get('sttSeconds', '-')} s", flush=True)
    return 0


def merge() -> int:
    rows = {}
    for part in sorted(OUT.parent.glob(f"{OUT.stem}.w*.jsonl")):
        for line in part.open(encoding="utf-8"):
            row = json.loads(line)
            rows[row["id"]] = row
    expected = {i["id"] for i in calls()}
    missing = sorted(expected - set(rows))
    OUT.write_text("".join(json.dumps(rows[k], ensure_ascii=False) + "\n" for k in sorted(rows)), encoding="utf-8")
    print(json.dumps({"calls": len(rows), "missing": missing}))
    return 1 if missing else 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", type=int, default=0)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--merge", action="store_true")
    args = parser.parse_args()
    if args.list:
        items = calls()
        owner = assign(items, args.workers)
        for item in items:
            print(json.dumps({k: item.get(k) for k in ("id", "title", "label", "kind", "segment_folder", "segment_gaps")}
                             | {"files": len(item["files"]), "est_minutes": item["est_minutes"],
                                "worker": owner[item["id"]]}, ensure_ascii=False))
        return 0
    if args.merge:
        return merge()
    return run(args.worker, args.workers)


if __name__ == "__main__":
    sys.exit(main())
