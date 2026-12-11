#!/bin/sh
# Bước E8: NLP Model tiếng Anh. Chạy trong ivpds/train:dev với --gpus all, từ thư mục ai. Model nền tải sẵn trên host bằng
# tools/nlp_en_models_fetch.py (Docker không tới được huggingface.co). Các bước train/chọn model KHÔNG chấm tập test đóng
# băng; tập test chỉ được chấm sau khi đã ghi quyết định chọn model (training/reports/e8-en-selection.json), xem
# training/run_e8_en_tests.sh.
set -e
mkdir -p training/reports/e8-logs
for subset in all native translated; do
  python -m training.baseline baseline-en-$subset --language en --train-subset $subset
done
for subset in all native translated; do
  python -m training.finetune --model models/base_en/distilroberta-base --name distilroberta-en-$subset --language en \
    --train-subset $subset --batch-size 16 --bf16
done
python -m training.finetune --model models/base_en/roberta-base --name roberta-en-all --language en --batch-size 16 --bf16
python -m training.finetune --model models/base_en/deberta-v3-base --name deberta-en-all --language en --batch-size 16 --bf16 \
  --gradient-checkpointing
for name in distilroberta-en-all distilroberta-en-native distilroberta-en-translated roberta-en-all deberta-en-all; do
  python -m training.evaluate --name $name --language en
done
echo E8-TRAINING-DONE
