#!/bin/sh
# T5 của docs/PLAN_EN_TWOWAY_DATA.md: train lại NLP tiếng Anh trên train_en_r2 với đúng cấu hình E8 (run_e8_en.sh), rồi
# so sánh với model hiện tại CHỈ trên tập validation. Không chấm tập test đóng băng. Chạy trong ivpds/train:dev với
# --gpus all, từ thư mục ai.
set -e
python -m training.baseline baseline-en-all-r2 --language en --train-file train_en_r2
python -m training.finetune --model models/base_en/distilroberta-base --name distilroberta-en-all-r2 --language en \
  --train-file train_en_r2 --batch-size 16 --bf16
python -m training.evaluate --name distilroberta-en-all-r2 --language en
python -m training.twoway_en_check --old distilroberta-en-all --new distilroberta-en-all-r2 \
  --old-baseline baseline-en-all --new-baseline baseline-en-all-r2
echo TWOWAY-T5-DONE
