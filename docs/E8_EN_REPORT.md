# E8 — NLP Model tiếng Anh (2026-12-08)

Trạng thái: **XONG** (user xác nhận 2026-12-08). Model được chọn: `ai/models/distilroberta-en-all` (distilbert/distilroberta-base @ fb53ab88, Apache-2.0).
Tích hợp vào service là bước E9 (chưa làm).

## Cách làm
- Code: `training/common.py` (LANGUAGES, TRAIN_SUBSETS, load_selection_en, check_frozen, by_length), `baseline.py` / `finetune.py` / `evaluate.py` có `--language en`;
  tiếng Việt giữ nguyên luồng cũ. Script: `training/run_e8_en.sh` (+ `run_e8_en_resume.sh`), `training/e8_select.py`, `training/run_e8_en_tests.sh`.
- Model nền tải trên host: `tools/nlp_en_models_fetch.py` (commit cố định, kiểm SHA) -> `ai/models/base_en/`.
- Tập chọn model (1.607 mẫu, không train): validation_en_context (100) + cuộc gọi NORMAL thật của validation_en + validation_en_robocall (200, Claude viết) + tune_en_robocall_real (tối đa 3 cuộc/kịch bản).
- Thứ tự: train tất cả -> chọn trên tập chọn model -> ghi `training/reports/e8-en-selection.json` -> mới chấm test đóng băng (hash kiểm với MANIFEST_en_test.json), một lần.
- Seed 20261009; max_length 256, stride 128, tối đa 6 đoạn/cuộc/epoch, AdamW lr 2e-5, bf16; GPU RTX 3050 Laptop 4 GB.
- train_en 18.344 (NORMAL 11.640 / PHISHING 6.704; synthetic 66,4%), validation_en 3.190.

## Chọn model (macro F1 trên tập chọn model)
| Model | Dữ liệu | Selection macro F1 | FP | FN |
|---|---|---|---|---|
| **distilroberta** | gộp | **0,9473** | 21 | 41 |
| distilroberta | chỉ dịch | 0,9264 | 23 | 62 |
| TF-IDF + LogReg | gộp | 0,9142 | 6 | 89 |
| roberta-base | gộp | 0,9141 | 11 | 85 |
| deberta-v3-base | gộp (2 epoch) | 0,9058 | 4 | 99 |
| TF-IDF + LogReg | chỉ dịch | 0,8148 | 218 | 34 |
| distilroberta | chỉ tiếng Anh gốc | 0,7017 | 0 | 264 |
| TF-IDF + LogReg | chỉ tiếng Anh gốc | 0,6285 | 0 | 307 |

## Test đóng băng (chạy một lần, sau khi chọn)
| Model | test_real_calls_en P / R / F1 (FP, FN) | test_en_native_synth F1 | test_en_context F1 |
|---|---|---|---|
| **distilroberta gộp (chọn)** | 0,979 / 0,742 / **0,844** (2, 33) | 0,982 | 0,954 |
| baseline gộp | 1,000 / 0,578 / 0,733 (0, 54) | 0,989 | 0,952 |
| roberta-base gộp | 0,988 / 0,625 / 0,766 (1, 48) | 0,978 | 0,969 |
| deberta-v3-base gộp | 0,895 / 0,602 / 0,720 (9, 51) | 0,982 | 0,985 |
| distilroberta chỉ dịch | 0,927 / 0,695 / 0,795 (7, 39) | 0,688 | 0,952 |
| distilroberta chỉ gốc | 0,957 / 0,172 / 0,291 (1, 106) | 0,994 | 0,951 |

Model chọn trên test_real_calls_en: robocall 87/108, youtube_scam 8/20; báo nhầm 2/176 CallHome, 0/200 AIxBlock.
Theo độ dài (cuộc thật): <100 từ FN 17/100; 100–399 từ FP 2, FN 10; >=400 từ FN 6/10.
So sánh: Rule Engine 2026.12.3-en trên cùng tập: recall 0,609, FP 5.

## Kiểm tra theo kế hoạch
1. Hash test khớp manifest: kiểm trong `training.common.check_frozen` trước khi chấm — PASS.
2. Nạp lại artifact bằng `app.nlp.TextClassifier`: số trong bảng là từ `training.evaluate` (chính TextClassifier). Selection macro F1 lúc train (bf16) 0,9482, lúc nạp lại (fp32) 0,9473 — chênh do kiểu số. Nạp được trên image service CPU (`ivpds/ai:test`).
3. Chênh F1 test tổng hợp (0,982) và test thật (0,844) = 13,8 điểm (< 15): không thuộc KNOWN LIMITATION theo ngưỡng, nhưng recall youtube_scam chỉ 40%.
4. Ablation: dữ liệu dịch CÓ giúp trên cuộc gọi thật: F1 0,291 (chỉ gốc) -> 0,795 (chỉ dịch) -> 0,844 (gộp).

## Phân tích lỗi (10 FP + 10 FN, model chọn)
- FN robocall ngắn, transcript STT méo ("So, Shell, C. Cure..."), hoặc chỉ còn đoạn cuối "press 1 / call us" (4 mẫu).
- FN robocall nội dung lạ với train: lãnh sự quán Trung Quốc, giảm 50% Comcast, "Officer Amanda Barnes" (p ≤ 0,001).
- FN youtube (lừa kiểu khách gọi vào: "Thank you for calling PayPal, how may I help you", gia hạn Norton): dữ liệu train có hàng nghìn cuộc tổng đài thật mở đầu như vậy và đều NORMAL.
- FP CallHome: 2 cuộc trò chuyện gia đình dài (p 0,94–0,95), không có tín hiệu lừa đảo rõ.
- FP test_en_native_synth: 5/8 mẫu shakeleoatmeal/bothbosu_single_agent có nhãn NORMAL nhưng nội dung giống lừa đảo (SSA "verify", "remote in") — nghi nhãn gốc sai; KHÔNG sửa nhãn test.
- FP test_en_context: tin y tá bệnh viện (p 0,93).
- Case F ("I logged into my bank and entered my own one time code") model cho PHISHING 0,986: NLP một mình không xử lý ngữ cảnh này; Rule Engine không bắn, Risk Engine (E9) phải kết hợp.

## Sự cố
- deberta-v3: checkpoint lưu float16, transformers 5 nạp nguyên kiểu -> loss NaN. Sửa: nạp float32.
- deberta-v3 chậm (tràn VRAM 4 GB): dùng gradient checkpointing; lần chạy đầu treo ở epoch 2 sau khi chấm điểm -> thêm `torch.cuda.empty_cache()`, chạy lại 2 epoch.
