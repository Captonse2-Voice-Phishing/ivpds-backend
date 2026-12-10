# Báo cáo R3: NLP Model tiếng Anh `distilroberta-en-all-r3`

> Ngày: 2026-12-10. Plan: `docs/PLAN_EN_R3.md` (nối tiếp `docs/PLAN_EN_TWOWAY_DATA.md`).
> Trạng thái: **TÍCH HỢP XONG**. AI service dùng r3 làm NLP Model tiếng Anh mặc định. English support vẫn **PARTIALLY VERIFIED**.

## 1. Đã làm

| Vòng | Dữ liệu train thêm | Kết quả |
|---|---|---|
| E8 (model cũ) | Không có cuộc lừa đảo thật (PHISHING 100% synthetic) | youtube_scam 8/20 |
| r2 (T1–T6) | 411 cuộc lừa đảo hai chiều thật (rivalcults, UCI Beat Scams, sumitkant) | **Không chọn**: báo nhầm cuộc gọi gia đình 2 → 19/176 |
| **r3 (R1–R6)** | r2 + **924 cuộc gọi bình thường tự nhiên** (Switchboard / SwDA) | **Chọn ở R5 (quyết định của user)** |

Cấu hình train giống E8: distilroberta-base @ fb53ab88, seed 20261009, max_length 256, stride 128, lr 2e-5, bf16, batch 16, 3 epoch. Train trên RTX 3050 Laptop 4 GB, mất 30,6 phút.

## 2. Quyết định chọn model: ghi rõ ngoại lệ

- Quy tắc ghi trước khi train có 4 điều kiện. r3 đạt 3 và **trượt điều kiện 4**: recall robocall thật trên tập chọn model giảm 3,72 điểm %, ngưỡng là 3. Theo quy tắc thì giữ model cũ (`training/reports/r3-en-selection.json`).
- User **chưa chốt** A (giữ model cũ) hay B (chọn r3) trước khi chấm test. Tập test được chấm một lần ở R5, sau đó user chọn **B (r3)**.
- Hệ quả: **tập test đã tham gia vào quyết định chọn model, nên các số test dưới đây không còn là ước lượng độc lập hoàn toàn** và có thể lạc quan.

## 3. Kết quả (chấm một lần, R5; `training/reports/r3-en-tests.json`)

| test_real_calls_en (505 cuộc thật), Risk Engine 2026.12.1-en | E8 | **r3** |
|---|---|---|
| Lừa đảo phát hiện (MEDIUM+) | 104/128 (81,3%) | **108/128 (84,4%)** |
| youtube_scam (hai chiều) | 12/20 | **19/20** |
| robocall | **92/108** | 89/108 |
| Báo nhầm / 377 cuộc bình thường | 7 | 7 |
| NLP riêng: P / R / F1 | 0,979 / 0,742 / 0,844 | 0,981 / 0,805 / 0,884 |

| test_en_callfriend (MỚI: 459 đoạn từ 40 cuộc gọi người thân) | E8 | r3 |
|---|---|---|
| Risk Engine báo nhầm | **4 (0,9%)** | 14 (3,1%) |
| Cuộc có ít nhất 1 đoạn NLP báo nhầm | **1/40** | 5/40 |

Test synthetic (NLP F1): test_en_context 0,954 → 0,969; test_en_native_synth 0,982 → 0,996.

**Đánh giá:** r3 bắt được nhiều cuộc lừa đảo hội thoại thật hơn hẳn. Đổi lại, nó bỏ sót thêm 3 robocall và báo nhầm nhiều hơn trên cuộc gọi người thân (0,9% → 3,1% số đoạn).

## 4. Tích hợp (R6)

| File | Thay đổi |
|---|---|
| `docker-compose.yml` | `AI_NLP_MODEL_DIR_EN` mặc định `distilroberta-en-all-r3`. Quay lại model cũ: `AI_NLP_MODEL_NAME_EN=distilroberta-en-all` |
| `ai/app/config.py` | Chú thích |
| `ai/tests/test_risk_en.py` | Lỗi đã biết của E9 (Case B chấm cao hơn Case C) **đã hết với r3**. Test chỉ còn đánh dấu xfail khi mount model E8 |
| `ai/training/common.py`, `finetune.py`, `baseline.py` | Thêm `--train-file` (mặc định không đổi), thêm 2 tập validation mới |
| Mới | `tools/nlp_en_r3_fetch.py`, `tools/dataset_prepare_en_r3.py`, `training/run_r3_en.sh`, `training/r3_en_check.py`, `training/r3_en_tests.py` |

Model cũ `ai/models/distilroberta-en-all` vẫn được giữ nguyên.

## 5. Test

**pytest:**
- Lệnh: `docker run --rm -v ai:/app -v ai/models:/opt/models/nlp:ro -v ai/models/stt:/opt/models/stt:ro -e AI_NLP_MODEL_DIR=/opt/models/nlp/phobert-base-r6 -e AI_NLP_MODEL_DIR_EN=/opt/models/nlp/distilroberta-en-all-r3 ivpds/ai:test python -m pytest`
- Môi trường: image `ivpds/ai:test` dựng lại, Docker Desktop 8 GB.
- Kết quả: **781 passed, 0 failed, 0 skipped**, 108,9 giây. Trước đây (E9) là 780 passed + 1 xfailed.
- Với model E8: `tests/test_risk_en.py` cho 24 passed + 1 xfailed, giữ đúng như trước.

**E2E** (Docker Compose thật: backend + AI + PostgreSQL + MinIO):
- `/v1/info`: en `nlpModel` = `distilbert/distilroberta-base (2026.12.09-distilroberta-en-all-r3)`, mọi thành phần READY.
- Đăng ký → đăng nhập → `POST /api/v1/calls` (robocall thật `1017758_normalized.wav`, thuộc tập tune, `language=en`) → `POST /analyses` → `latest`:
  - kết quả: COMPLETED, en/USER, **97 HIGH**, ACCOUNT_LOCK_THREAT + CALL_HANDOFF + URGENCY, `modelProbability` 0,99996;
  - `details.nlpModelVersion` = `2026.12.09-distilroberta-en-all-r3`;
  - transcript đúng ("You have an automatic utility outage...").
- Dữ liệu thử còn lại trong DB dev: 2 tài khoản `r6-check*@example.com`, 1 cuộc gọi.

## 6. Chưa xác minh / hạn chế

- Số test **không độc lập hoàn toàn** (mục 2).
- youtube_scam chỉ có 20 cuộc, CallFriend chỉ có 40 cuộc: khoảng tin cậy rộng.
- NOT VERIFIED:
  - E2E chỉ chạy 1 audio tiếng Anh (robocall).
  - Chưa chạy lại E2E với cuộc lừa đảo hai chiều qua Whisper, `language=auto`, live WebSocket và mobile.
  - Chưa chạy lại `./mvnw verify` (backend không đổi code).
- Transcript dùng để train và test là do người gõ. Lúc chạy thật, model nhận transcript Whisper, nên độ chính xác trên âm thanh hai chiều thật chưa đo riêng.
- `validation_en_twoway_real` cùng nguồn với dữ liệu train mới, nên số validation lạc quan.
- Trên Switchboard, 207/233 người nói của validation cũng có trong train.
