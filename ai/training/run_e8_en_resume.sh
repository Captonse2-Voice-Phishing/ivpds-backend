#!/bin/sh
# Chạy tiếp run_e8_en.sh sau khi lần chạy deberta đầu tiên bị treo ở epoch 2 (tràn bộ nhớ GPU 4 GB, 2026-12-08).
# deberta chạy lại với 2 epoch (các model khác đều đạt điểm chọn model cao nhất ở epoch 1) để tiết kiệm khoảng 1 giờ.
set -e
python -m training.finetune --model models/base_en/deberta-v3-base --name deberta-en-all --language en --batch-size 16 --bf16 \
  --gradient-checkpointing --epochs 2
for name in distilroberta-en-all distilroberta-en-native distilroberta-en-translated roberta-en-all deberta-en-all; do
  python -m training.evaluate --name $name --language en
done
echo E8-TRAINING-DONE
