#!/bin/sh
# Bước E8, phần chấm test: chỉ chạy SAU training/e8_select.py (quyết định đã ghi trong training/reports/e8-en-selection.json).
# Chấm một lần trên tập test tiếng Anh đóng băng (hash được kiểm với MANIFEST_en_test.json): model được chọn, baseline để so
# sánh, và các model ablation (để trả lời: dữ liệu dịch có giúp trên cuộc gọi thật không). Không chỉnh gì sau bước này.
set -e
test -f training/reports/e8-en-selection.json
for subset in all native translated; do
  python -m training.baseline baseline-en-$subset --language en --train-subset $subset --include-tests
done
for name in distilroberta-en-all distilroberta-en-native distilroberta-en-translated roberta-en-all deberta-en-all; do
  python -m training.evaluate --name $name --language en --include-tests
done
echo E8-TESTS-DONE
