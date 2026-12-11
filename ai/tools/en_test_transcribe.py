"""E4: nhận dạng audio robocall đã chọn bằng đúng pipeline của AI service (FFmpeg chuẩn hóa + Whisper tiếng Anh).

Chạy trong container AI service (mount data/ và models/stt):
    docker run --rm -e AI_API_KEY=evaluation-only-not-a-secret -v "<ai>:/work" -v "<ai>/models/stt:/opt/models/stt:ro" \
        -w /work ivpds/ai:test python -m tools.en_test_transcribe
Kết quả: data/raw/nlp_en/robocall/transcripts_whisper_en.jsonl (một dòng mỗi cuộc, có tên model và thời gian xử lý).
Chạy lại thì bỏ qua cuộc đã có.
"""

import json
import sys
import tempfile
import time
from pathlib import Path

from app.audio import AudioProcessor
from app.config import Settings
from app.stt import WhisperTranscriber

RAW = Path("data/raw/nlp_en/robocall")
OUT = RAW / "transcripts_whisper_en.jsonl"


def main() -> int:
    settings = Settings()
    audio = AudioProcessor(settings.audio_processing_timeout_seconds, settings.max_audio_seconds)
    transcriber = WhisperTranscriber(model=settings.whisper_model_en, compute_type=settings.whisper_compute_type_en,
                                     language="en", beam_size=settings.whisper_beam_size,
                                     cpu_threads=settings.whisper_cpu_threads)
    done = {json.loads(line)["id"] for line in OUT.open(encoding="utf-8")} if OUT.is_file() else set()
    selected = json.loads((RAW / "selected.json").read_text(encoding="utf-8"))
    with OUT.open("a", encoding="utf-8") as out, tempfile.TemporaryDirectory() as workdir:
        for number, item in enumerate(selected, 1):
            if item["id"] in done:
                continue
            source = RAW / "audio" / Path(item["file_name"]).name
            normalized = Path(workdir) / "normalized.wav"
            info = audio.normalize(source, normalized)
            started = time.perf_counter()
            transcript = transcriber.transcribe(normalized)
            out.write(json.dumps({"id": item["id"], "model": transcriber.name, "text": transcript.text.strip(),
                                  "audioSeconds": round(info.duration_seconds, 2),
                                  "sttSeconds": round(time.perf_counter() - started, 2)}, ensure_ascii=False) + "\n")
            out.flush()
            if number % 20 == 0:
                print(f"{number}/{len(selected)}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
