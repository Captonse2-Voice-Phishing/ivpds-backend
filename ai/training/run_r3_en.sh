#!/bin/sh
# R4 của docs/PLAN_EN_R3.md: train lại NLP tiếng Anh trên train_en_r3 với đúng cấu hình E8 (run_e8_en.sh), rồi so sánh
# với model hiện tại CHỈ trên tập validation. Không chấm tập test nào. Chạy trong ivpds/train:dev với --gpus all, từ ai/.
set -e
python -m training.baseline baseline-en-all-r3 --language en --train-file train_en_r3
python -m training.finetune --model models/base_en/distilroberta-base --name distilroberta-en-all-r3 --language en \
  --train-file train_en_r3 --batch-size 16 --bf16
python -m training.evaluate --name distilroberta-en-all-r3 --language en
python -m training.r3_en_check --old distilroberta-en-all --new distilroberta-en-all-r3 \
  --baselines baseline-en-all baseline-en-all-r3
echo R3-R4-DONE
