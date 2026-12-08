#!/bin/sh
# Bước E2: đo 4 model nhận dạng tiếng Anh trên bộ data/stt_en/eval (âm thanh gốc và giả lập điện thoại).
# Chạy từ thư mục ai (Git Bash trên Windows cần MSYS_NO_PATHCONV=1):
#   docker run --rm -v "$PWD:/work" -v "$PWD/models/stt:/opt/models/stt:ro" -w /work ivpds/ai:test sh training/run_stt_en.sh
set -eu
# Công cụ đo không gọi API nào, nhưng cấu hình của service bắt buộc có khóa: dùng một giá trị giả chỉ cho lần đo.
export AI_API_KEY="${AI_API_KEY:-evaluation-only-not-a-secret}"
OUT=training/reports/stt-en
mkdir -p "$OUT"
MANIFEST=${MANIFEST:-data/stt_en/eval/manifest.jsonl}
for model in faster-whisper-small.en faster-whisper-medium.en faster-distil-whisper-large-v3 faster-whisper-large-v3-turbo; do
  for variant in original phone; do
    flag=""; [ "$variant" = phone ] && flag="--phone"
    name="$model.$variant"
    if [ -s "$OUT/$name.summary.json" ]; then echo "skip $name"; continue; fi
    echo "=== $name $(date -u +%FT%TZ)"
    python -m tools.evaluate_stt --manifest "$MANIFEST" --language en --model "/opt/models/stt/$model" $flag \
      --out "$OUT/$name.samples.jsonl" > "$OUT/$name.stdout"
    tail -1 "$OUT/$name.stdout" > "$OUT/$name.summary.json" && rm "$OUT/$name.stdout"
    cat "$OUT/$name.summary.json"
  done
done
