# KẾ HOẠCH HỖ TRỢ CUỘC GỌI TIẾNG ANH — IVPDS

> Trạng thái: **ĐÃ DUYỆT (2026-12-07)** — D1–D6 đã chốt, **E0 XONG** (README đã cập nhật, xem `docs/E0_README_PROPOSAL.md`). **E1: đã triển khai, chờ user duyệt** (2026-12-08; còn NOT VERIFIED: transcript tiếng Anh từ audio **thật**, chờ duyệt nguồn audio). E2: dừng theo quyết định user (2026-12-08), D2 = distil-large-v3, WER NOT VERIFIED. **E3 XONG** (2026-12-08): 8 nguồn đã duyệt, đã tải bằng `ai/tools/nlp_en_fetch.py`, provenance ở `ai/data/raw/PROVENANCE_en.json`. **E4 XONG** (user duyệt 2026-12-08, xem `docs/E4_EN_TEST_REPORT.md`). **E5 XONG** (user chuyển sang E6 2026-12-08; bản dịch từ youtube_calls bị loại ở E6 theo QA). **E6 XONG** (user chuyển sang E7 2026-12-08). **E7: đã dựng, chờ user duyệt** (2026-12-08): `ai/app/rules_en.py` (EnglishRuleEngine, ruleset 2026.12.1-en, dùng chung bộ máy với `app/rules.py`; kết quả tiếng Việt không đổi), `tests/test_rules_en.py`, `tools/evaluate_rules.py --language en`, dòng đã dùng để chỉnh luật ở `ai/data/rule_tuning_rows_en.json`, kết quả chạy một lần trên test EN đóng băng ở `ai/data/rule_eval_en_test.json`. Bổ sung theo yêu cầu user (2026-12-08): luật robocall (ruleset 2026.12.2-en) chỉnh trên `validation_en_robocall.jsonl` (200 tin nhắn do Claude viết, không vào train); train/validation dựng lại với cuộc gọi bình thường giữ trọn độ dài (tối đa 1.500 từ) và 384 hội thoại dài do Claude viết (`ai/data/en_authored/long_train_*.json`); chạy test đóng băng lần 2 ở `ai/data/rule_eval_en_test_v2.json` (recall cuộc gọi thật 12,2% -> 34,5%; lần xem test thứ hai, có thể lạc quan). **Chia lại robocall theo kịch bản** (user duyệt 2026-12-08, `ai/tools/en_robocall_resplit.py`, seed 20261209): 113 kịch bản -> `data/processed/tune_en_robocall_real.jsonl` (327 cuộc thật, chỉ chỉnh luật, không train), 112 kịch bản ở lại test; `test_real_calls_en.jsonl` đóng băng lại (505 dòng, SHA mới trong MANIFEST, bản cũ ở `data/processed/archive/`). Ruleset 2026.12.3-en; chạy một lần trên test mới: `ai/data/rule_eval_en_test_v3.json` (recall cuộc gọi thật 60,9%, báo nhầm 5/377; không so trực tiếp được với v1/v2). **E8 XONG** (user xác nhận 2026-12-08, đã kiểm lại: hash 4 file test khớp MANIFEST_en_test.json, artifact `nlp_config.json` có `language: en`, `word_segmentation: false`, số trong `training/reports/distilroberta-en-all/metrics.json` khớp báo cáo; `docs/E8_EN_REPORT.md`). **E9 XONG** (user duyệt 2026-12-08, quyết định GIỮ chốt chặn cuộc gọi dài; `docs/E9_EN_REPORT.md`). **E10 XONG** (user duyệt 2026-12-08, `docs/E10_EN_REPORT.md`). **E11 XONG** (user duyệt 2026-12-08, `docs/E11_EN_REPORT.md`; admin API lọc ngôn ngữ đã kiểm tra với backend thật; mobile đã chạy thật trên emulator (EN 96 HIGH, VI 100 HIGH, có ảnh); giao diện admin trong trình duyệt NOT VERIFIED). **E12 XONG** (user duyệt 2026-12-08, `docs/E12_EN_FINAL_REPORT.md`; English support = PARTIALLY VERIFIED). E10: V10 migration, `language` vi/en/auto ở upload/live/lịch sử, chuyển tiếp sang AI; `./mvnw verify` 196 tests pass; migration trên DB cũ OK; robocall thật tiếng Anh qua API thật -> 96 HIGH. E9:: `AI_NLP_MODEL_DIR_EN`, kiểm ngôn ngữ artifact, Risk Engine theo ngôn ngữ (vi 2026.10.2 không đổi; en 2026.12.1-en = vi + chốt cuộc gọi dài), pytest 780 passed / 1 xfailed; test cuộc gọi thật EN: recall 81,3%, báo nhầm 7/377; chốt cuộc gọi dài làm sót thêm 3 cuộc thật trên test — user quyết GIỮ: chọn `ai/models/distilroberta-en-all` (selection macro F1 0,947); test cuộc gọi thật P 0,979 / R 0,742 / F1 0,844 (baseline F1 0,733); ablation cho thấy dữ liệu dịch giúp trên cuộc gọi thật. Trước đó E6 (2026-12-08): `ai/tools/dataset_prepare_en.py` -> `data/processed/train_en.jsonl` (18.012) / `validation_en.jsonl` (3.131) + `AUDIT_en.json`; synthetic 65,8% / 65,3%; lớp PHISHING 100% synthetic. Trước đó E5: đã dịch (2026-12-08): 9.558 hội thoại dịch Việt→Anh (`ai/data/synthetic/en_translated_from_vi.jsonl`, báo cáo `TRANSLATE_REPORT.json`), QA 100 mẫu do Claude chấm (không phải người): 24 tốt / 69 dùng được / 7 hỏng (7%, đạt ngưỡng ≤ 10%), xem `en_translation_qa_result.json`. Chưa đưa vào train. Bộ sinh tiếng Anh gốc (`dataset_synthesize_en.py`, tùy chọn) NOT IMPLEMENTED.
> Phạm vi dịch dữ liệu: **theo mục E5 của file này** (user chốt 2026-12-07). Không dịch `adamtc_scam_dialogues`, `vlsp_ordinary_speech` và các tập đánh giá tiếng Việt. Chỗ nào trong `claudeDeThemDataSetENG.txt` mâu thuẫn với plan thì làm theo plan.
> Phương án đã chọn: **A — giữ PhoBERT cho tiếng Việt, thêm một NLP Model riêng cho tiếng Anh.**
> Ngày lập: 2026-12-07.

---

## 0. Hiện trạng thực tế (đã kiểm tra trong repo)

| Thành phần | Hiện tại | File |
|---|---|---|
| STT | PhoWhisper-medium int8, `language="vi"` cố định | `ai/app/stt.py`, `ai/app/config.py` |
| Rule Engine | luật tiếng Việt, `RULESET_VERSION = "2026.10.6"` | `ai/app/rules.py` |
| NLP Model | `vinai/phobert-base-v2` + pyvi (artifact `phobert-base-r6`) | `ai/app/nlp.py`, `ai/models/` |
| Risk Engine | không phụ thuộc ngôn ngữ | `ai/app/risk.py` |
| Live | WebSocket, gọi Whisper từng câu | `ai/app/live.py` |
| DB | Flyway V1 → V9, chưa có cột ngôn ngữ | `backend/src/main/resources/db/migration/` |

**Thành phần tập train hiện tại (`data/processed/train.jsonl`, 18.068 mẫu):**

| Nguồn | Synthetic | Số mẫu | Ghi chú quan trọng cho tiếng Anh |
|---|---|---|---|
| `ivpds_generated_vi` | true | 11.452 | sinh bằng `tools/dataset_synthesize_vi*.py` — kịch bản Việt Nam |
| `adamtc_scam_dialogues` | true | 3.882 | **bản thân đã là tiếng Việt DỊCH MÁY từ tiếng Anh** |
| `vlsp_ordinary_speech` | false | 2.055 | lời nói tiếng Việt thật, chỉ có NORMAL |
| `ivpds_handwritten_vi` | true | 629 | viết tay, bối cảnh Việt Nam |
| `youtube_calls` | 10 thật + 40 synthetic | 50 | cuộc gọi lừa đảo Việt Nam |

Hệ quả cho kế hoạch:
1. **~88% dữ liệu train là synthetic.** Dịch sang tiếng Anh thì dataset tiếng Anh sẽ gần như **100% synthetic**.
2. **Không dịch ngược `adamtc_scam_dialogues`** (Anh → Việt → Anh làm mất chất lượng). Phải tìm **bản gốc tiếng Anh** của nó (NOT VERIFIED: chưa xác định repo gốc).
3. Repo đã từng dùng 2 nguồn **tiếng Anh gốc** (chỉ làm test, sau khi dịch sang Việt) trong `tools/translated_calls_fetch.py`:
   `shakeleoatmeal/phone-scam-detection-synthetic` (MIT, 1.800 hội thoại máy sinh) và `BothBosu/youtube-scam-conversations` (Apache-2.0, 20 cuộc gọi thật).
   Với tiếng Anh, đây là **dữ liệu bản ngữ** — nhưng việc dùng lại cho mục đích mới (train/test tiếng Anh) **phải được user duyệt lại**.
4. `vlsp_ordinary_speech` là lời nói tiếng Việt; dịch sang tiếng Anh không tạo ra "lời nói tiếng Anh thật". Lớp NORMAL tiếng Anh cần nguồn hội thoại tiếng Anh thật riêng.

---

## 1. Tổng quan các bước

```text
E0  Duyệt thay đổi kiến trúc/README                        [GATE: user duyệt]
E1  Hạ tầng ngôn ngữ + STT tiếng Anh + tự phát hiện ngôn ngữ (không cần dataset)
E2  Đánh giá STT tiếng Anh trên audio thật                  [GATE: duyệt nguồn audio]
E3  Tìm & đánh giá dataset tiếng Anh (Phase 9A)            [GATE: DATASET APPROVAL]
E4  Dựng & ĐÓNG BĂNG tập test tiếng Anh                     (trước mọi bước train)
E5  Dịch dataset Việt → Anh (synthetic)                     [GATE: duyệt công cụ dịch + mẫu QA]
E6  Chuẩn bị dataset tiếng Anh: audit, dedup, split, leakage
E7  Rule Engine tiếng Anh                                   (song song từ sau E1)
E8  Train NLP tiếng Anh: baseline → fine-tune → đánh giá
E9  Tích hợp model EN vào AI service + hiệu chỉnh Risk Engine
E10 Backend Spring Boot + Flyway
E11 Mobile + Admin
E12 E2E tiếng Anh + báo cáo cuối
```

Thứ tự bắt buộc: **E4 (đóng băng test) phải xong trước E8 (train)**. E5 có thể chạy song song với E4, nhưng không được nhìn kết quả trên test EN để chỉnh dữ liệu dịch.

Sau mỗi bước: báo cáo theo mục 48 của CLAUDE.md rồi **DỪNG**, chờ lệnh `Continue E<n>`.

---

## 2. Quyết định cần user chốt trước

| # | Câu hỏi | Đề xuất |
|---|---|---|
| D1 | Chọn ngôn ngữ thế nào? | Người dùng chọn `vi`/`en` trong app; `auto` (Whisper detect) là tùy chọn phụ, mặc định `vi` |
| D2 | Model STT tiếng Anh? | Chọn sau khi đo ở E2 trong: `distil-large-v3`, `large-v3-turbo`, `medium.en`, `small.en` |
| D3 | Công cụ dịch Việt → Anh? | `Helsinki-NLP/opus-mt-vi-en` (Apache-2.0, chạy offline, cùng họ với công cụ repo đã dùng). Cân nhắc LLM nếu chất lượng thấp. **Tránh NLLB** (license CC-BY-NC, không dùng thương mại) |
| D4 | Có "bản địa hóa" khi dịch không? | Có, một phần: map tên ngân hàng/cơ quan VN → tên trung tính ("your bank", "the police"); giữ nguyên kịch bản |
| D5 | Model nền NLP tiếng Anh? | Thử `microsoft/deberta-v3-base`, `roberta-base`, `distilroberta-base` (nhẹ cho CPU); chọn theo kết quả |
| D6 | Sửa README? | Thêm mục "English call support" — vì README hiện ghi "Vietnamese Transcript" |

### Quyết định của user (2026-12-07)

| # | Quyết định |
|---|---|
| D1 | **Tự phát hiện ngôn ngữ** khi upload (mặc định), người dùng có thể chọn tay để ghi đè. Cách làm: model Whisper đa ngôn ngữ nhỏ (`base`) chạy `detect_language` trên 3 đoạn 30 s rải đều cuộc gọi rồi bỏ phiếu; xác suất < ngưỡng (đề xuất 0,8) hoặc hai đoạn ra hai ngôn ngữ khác nhau → `UNCERTAIN`, dùng `vi` và gắn cờ cho người dùng xác nhận. Live: phát hiện trên ~10 s lời nói đầu tiên rồi khóa ngôn ngữ cho cả phiên. Không dùng PhoWhisper hay distil-large-v3 để phát hiện (một cái chỉ học tiếng Việt, một cái chỉ học tiếng Anh). Ngưỡng chốt bằng số đo thật ở E2. |
| D2 | Đồng ý: `distil-large-v3` tạm thời, chốt sau E2 |
| D3 | Đồng ý: `Helsinki-NLP/opus-mt-vi-en` |
| D4 | Có bản địa hóa, thêm mục ánh xạ khi cần |
| D5 | Ứng viên chính `microsoft/deberta-v3-base`; dự phòng `distilroberta-base` nếu độ trễ CPU ở chế độ live quá cao; `roberta-base` làm mốc so sánh. Chọn cuối cùng theo số đo E8 |
| D6 | Đồng ý |
| D7 (2026-12-08, sau E1) | AI service mặc định `language=vi` khi không gửi (giữ nguyên luồng cũ); mặc định `auto` của D1 do app/backend gửi (E10/E11). Model STT tiếng Anh + model phát hiện ngôn ngữ tải trên host bằng `ai/tools/stt_models_fetch.py` và mount vào `/opt/models/stt` (Docker trên máy dev không tải được từ huggingface.co do chứng chỉ tự ký). |
| D8 (2026-12-08) | User yêu cầu tìm và dùng **càng nhiều nguồn công khai càng tốt**; vẫn qua cổng duyệt CLAUDE.md §15. |
| D2 chốt (2026-12-08) | User chọn thẳng **distil-large-v3**, bỏ đo so sánh (trước đó đã ủy quyền Claude chọn theo số liệu, rồi đổi ý). WER tiếng Anh của model này: NOT VERIFIED. Số liệu tham khảo duy nhất (small.en) ở ai/training/reports/stt-en/README.md. |
| E3 duyệt (2026-12-08) | User APPROVE: TRAIN = BothBosu ×3 (scam-dialogue, single-agent, multi-agent), shakeleoatmeal/phone-scam-detection-synthetic, Harper Valley, AIxBlock/92k-real-world-call-center-scripts-english, NatCS/DSTC11; CHỈ TEST = BothBosu/youtube-scam-conversations, Robocall Audio Dataset (CC BY-ND, chỉ dùng nội bộ), CallHome English (TalkBank). Chi tiết: docs/E3_DATASET_EN_PROPOSAL.md. menaattia/phone-scam-dataset: KHÔNG dùng (không có license). |
| E2 duyệt (2026-12-08) | User duyệt nguồn audio đo WER: Harper Valley, Earnings-22, AMI, LibriSpeech, People's Speech, CallHome English (audio HF + transcript TalkBank; dự án phi thương mại). Chỉ dùng đo STT. Provenance: `ai/data/raw/stt_en/PROVENANCE.json`. |

**Môi trường:** RAM 16 GB (Docker Desktop đang cấp 8 GB, 16 CPU), GPU NVIDIA RTX 3050 Laptop **4 GB VRAM** (driver 610.62). Fine-tune deberta-v3-base trên 4 GB: `bf16`, batch 4–8 + gradient accumulation, max_length 256. Đường dẫn chạy docker: `E:/Captonse2/Voice-Phishing/ivpds-backend/ai` (các chỗ ghi `D:/Capstone2` trong comment/README đã được sửa ở E0).

**User ủy quyền (2026-12-07):** Claude tự tìm audio tiếng Anh, tự soạn hội thoại viết tay tiếng Anh, tự kiểm tra bản dịch (không cần người chấm). Hệ quả bắt buộc ghi rõ:
- QA bản dịch = kiểm tra tự động + Claude tự đọc 100 mẫu; ghi `qa_reviewer: "claude (not human)"` trong báo cáo.
- Hội thoại viết tay do Claude soạn được đánh dấu `synthetic=true`, `author="claude"`, soạn và **đóng băng trước** khi dịch dữ liệu train, dùng kịch bản/văn phong khác nguồn train. Vì cùng một tác giả soạn test và chuẩn bị train, kết luận cuối dựa chủ yếu vào **tập cuộc gọi thật** (`test_real_calls_en`).
- Nguồn audio/dataset tìm được vẫn phải qua cổng duyệt của CLAUDE.md §15 (user chỉ cần trả lời `APPROVE ...`).

---

## 3. Chi tiết từng bước

Mỗi bước gồm: **Mục tiêu → Việc làm → Prompt thực hiện → Prompt kiểm tra → Tiêu chí DONE**.
Prompt được viết để dán nguyên văn cho Claude Code (tuân thủ CLAUDE.md).

---

### E0 — Duyệt thay đổi kiến trúc

**Mục tiêu:** có quyết định bằng văn bản cho D1–D6 và bản sửa README.

**Prompt thực hiện**
```text
Đọc README.md, CLAUDE.md và docs/PLAN_ENGLISH_SUPPORT.md.
Soạn đề xuất thay đổi README cho tính năng "English call support" theo CLAUDE.md §45:
lý do, tác động lên từng tầng (STT, Rule Engine, NLP, Risk, API, DB, Mobile, Admin), phương án,
rủi ro. Chỉ soạn diff đề xuất cho README, KHÔNG sửa file. Liệt kê lại các quyết định D1–D6
kèm đề xuất. DỪNG và chờ tôi duyệt.
```

**Prompt kiểm tra**
```text
Kiểm tra đề xuất README: có giữ nguyên toàn bộ requirement tiếng Việt không? Có requirement nào bị xóa
hoặc đổi nghĩa không? Pipeline tiếng Việt có còn đúng như cũ không? Trả lời bằng bảng
requirement cũ → còn/không → ghi chú.
```

**DONE khi:** user trả lời duyệt D1–D6, README được cập nhật đúng bản đã duyệt.

---

### E1 — Hạ tầng ngôn ngữ + STT tiếng Anh (AI service)

**Mục tiêu:** API nhận tham số `language` (`vi` | `en`), có Whisper tiếng Anh; luồng tiếng Việt không đổi.

**Việc làm**
- Phát hiện ngôn ngữ theo D1: `app/language.py` (Whisper `base` đa ngôn ngữ), `language=auto` là mặc định khi upload; response có `detectedLanguage`, `languageProbability`, `languageSource` (`USER` | `AUTO` | `FALLBACK`).
- `config.py`: thêm `whisper_model_en`, `whisper_compute_type_en`, `stt_languages` (bật/tắt từng ngôn ngữ), `stt_lazy_load_en`.
- `main.py`: nạp transcriber theo ngôn ngữ (`dict[str, Transcriber]`); thiếu model EN → `en` trả 503 `STT_UNAVAILABLE`, `vi` vẫn chạy.
- `transcription.py`, `api/v1/transcriptions.py`: form field `language` (mặc định `vi`); response có `language`.
- `classifications`, `risk_assessments`, `live_sessions`: nhận `language`. Khi NLP/Rule EN chưa có → trả rõ ràng (503 hoặc component UNAVAILABLE), **không** chạy luật tiếng Việt lên văn bản tiếng Anh.
- `/v1/info`: trạng thái từng thành phần **theo từng ngôn ngữ**.
- `Dockerfile`: tùy chọn đóng gói sẵn model EN (CTranslate2 int8).
- Chế độ live: điều chỉnh `max_new_tokens` cho tiếng Anh (tốc độ token/giây khác tiếng Việt) — có test.

**Prompt thực hiện**
```text
Thực hiện E1 trong docs/PLAN_ENGLISH_SUPPORT.md. Đọc trước: app/config.py, app/main.py, app/stt.py,
app/transcription.py, app/live.py, app/schemas.py, app/api/v1/*.py và tests liên quan.
Thêm tham số language (vi|en, mặc định vi) xuyên suốt API, nạp WhisperTranscriber riêng cho tiếng Anh
(model đặt bằng AI_WHISPER_MODEL_EN, mặc định distil-large-v3; cho phép lazy-load).
Ràng buộc:
- Hành vi với language=vi phải giữ nguyên 100% (cùng response, cùng test).
- Khi chưa có Rule Engine/NLP tiếng Anh: không được chạy luật/model tiếng Việt lên văn bản tiếng Anh;
  trả trạng thái UNAVAILABLE/503 rõ ràng, không trả risk giả.
- Không thêm dependency mới ngoài faster-whisper đã có.
Viết pytest cho: tham số mặc định, language không hợp lệ (422), en khi model EN không nạp được (503),
vi không bị ảnh hưởng khi EN lỗi, /v1/info báo đúng theo ngôn ngữ, live session với language=en.
Chạy toàn bộ pytest, báo cáo theo CLAUDE.md §41 và §48, rồi DỪNG.
```

**Prompt kiểm tra**
```text
Review E1:
1. Chạy lại toàn bộ pytest, báo Total/Passed/Failed/Skipped thật.
2. So sánh OpenAPI trước/sau: liệt kê mọi thay đổi contract; xác nhận chỉ là thêm trường tùy chọn.
3. Gửi 1 file audio tiếng Việt thật với language=vi và không có language: transcript phải giống hệt trước E1.
4. Gửi 1 file audio tiếng Anh thật với language=en: ghi transcript, thời gian xử lý, model, lỗi quan sát được.
5. Tìm mọi chỗ còn hard-code "vi" hoặc giả định tiếng Việt trong app/ (rg) và giải thích từng chỗ.
6. Đo RAM của container khi nạp cả 2 model.
Không sửa code trong bước review; chỉ báo cáo KNOWN BUG nếu có.
```

**DONE khi:** pytest pass; luồng `vi` không đổi (có bằng chứng); `en` cho ra transcript từ audio thật; RAM được ghi lại.

---

### E2 — Đánh giá STT tiếng Anh

**Mục tiêu:** chọn model STT tiếng Anh bằng số đo thật (WER, tốc độ trên CPU).

**Việc làm**
- Mở rộng `tools/evaluate_stt.py`: tham số `--language en`, chuẩn hóa văn bản tiếng Anh khi tính WER (chữ thường, bỏ dấu câu, số → chữ nhất quán).
- Bộ audio: ưu tiên **giọng điện thoại / hội thoại** (8 kHz, nhiễu), không chỉ giọng đọc sạch. Nguồn phải qua duyệt.
- So sánh: `small.en`, `medium.en`, `distil-large-v3`, `large-v3-turbo` — WER, real-time factor, RAM, có/không chế độ live.

**Prompt thực hiện**
```text
Thực hiện E2. Bước 1: đề xuất 2–4 nguồn audio tiếng Anh có transcript chuẩn để đo WER (ưu tiên giọng
điện thoại/hội thoại), trình bày theo bảng CLAUDE.md §14 (license, số giờ, loại giọng, PII). DỪNG chờ duyệt.
Bước 2 (sau khi tôi duyệt): mở rộng tools/evaluate_stt.py cho tiếng Anh, chạy 4 model ứng viên trên
cùng bộ audio, ghi kết quả vào training/reports/stt-en/ (metrics.json + bảng markdown): WER, CER,
RTF trên CPU, RAM, ví dụ lỗi. Thêm một lượt chạy ở chế độ live (transcribe_samples) cho model tốt nhất.
Không bịa WER; mọi số phải từ lần chạy thật, có lệnh chạy kèm theo.
```

**Prompt kiểm tra**
```text
Kiểm tra báo cáo training/reports/stt-en: chạy lại phép đo cho 1 model trên 5 file ngẫu nhiên và
so khớp WER với báo cáo. Xác nhận cách chuẩn hóa văn bản giống nhau cho mọi model.
Xác nhận bộ audio đo WER KHÔNG trùng với audio sẽ dùng làm test set NLP ở E4.
```

**DONE khi:** có bảng so sánh thật, user chọn model (D2), cấu hình mặc định được cập nhật.

---

### E3 — Tìm & đánh giá dataset tiếng Anh (Phase 9A)

**Mục tiêu:** danh sách nguồn tiếng Anh gốc đã được user duyệt.

**Cần tìm**
1. **Bản gốc tiếng Anh của `adamtc/scam_dialogues`** — để dùng thay cho việc dịch ngược.
2. Xác nhận lại `shakeleoatmeal/phone-scam-detection-synthetic` và `BothBosu/youtube-scam-conversations` cho mục đích mới.
3. Cuộc gọi lừa đảo tiếng Anh **thật** (transcript/audio) — cho tập test.
4. Hội thoại điện thoại tiếng Anh **bình thường thật** — cho lớp NORMAL (thay vai trò của VLSP).

**Prompt thực hiện**
```text
Thực hiện E3 (Phase 9A cho tiếng Anh) theo CLAUDE.md §11–§15.
Tìm và đánh giá nguồn cho 4 nhu cầu ở mục E3 của docs/PLAN_ENGLISH_SUPPORT.md.
Với adamtc/scam_dialogues: tìm bằng chứng về bộ dữ liệu tiếng Anh gốc mà nó được dịch từ đó
(dataset card, commit, paper); nếu không tìm được ghi UNKNOWN / NOT VERIFIED.
Mỗi dataset điền đủ bảng §14 (license, synthetic hay thật, số mẫu, nhãn, phân bố lớp, PII, leakage risk
với dữ liệu tiếng Việt hiện có — đặc biệt các nguồn đã có bản dịch trong data/extra_tests/).
Đề xuất nguồn nào dùng cho TRAIN, nguồn nào CHỈ dùng cho TEST.
KHÔNG tải dataset. Kết thúc bằng khối "DATASET APPROVAL REQUIRED" và DỪNG.
```

**Prompt kiểm tra**
```text
Với từng dataset trong đề xuất E3: mở lại URL chính thức và xác minh license, số mẫu, ngôn ngữ.
Đánh dấu mục nào không xác minh được. Kiểm tra có dataset nào vừa được đề xuất cho TRAIN vừa đã
xuất hiện (dạng dịch) trong tập test tiếng Việt không — nếu có, nêu rủi ro rò rỉ.
```

**DONE khi:** user trả lời `APPROVE ...`; `data/raw/PROVENANCE_en.json` ghi repo, revision, license, SHA-256, ngày duyệt.

---

### E4 — Dựng & ĐÓNG BĂNG tập test tiếng Anh

**Mục tiêu:** tập test độc lập, ưu tiên dữ liệu thật, được khóa trước khi train.

**Các tập**
| Tập | Nội dung | Vai trò |
|---|---|---|
| `test_real_calls_en.jsonl` | cuộc gọi lừa đảo thật (+ bình thường thật nếu có) → Whisper EN | **số chính để kết luận** |
| `validation_en_context.jsonl` | ~100 hội thoại tiếng Anh viết tay, khác nguồn train | chọn model (vai trò như `validation_vi_context`) |
| `test_en_context.jsonl` | ~50 hội thoại viết tay, tách biệt hoàn toàn | test |
| `test_en_native_synth.jsonl` | phần held-out từ nguồn tiếng Anh gốc đã duyệt | test phụ |

**Quy tắc**
- Mỗi file có `MANIFEST_en_test.json` chứa SHA-256; mọi bước sau kiểm tra hash, lệch → dừng.
- Ghi rõ `synthetic` cho từng mẫu; nội dung viết tay là synthetic.
- Transcript cuộc gọi thật: chạy Whisper EN, sửa lỗi nghe nhầm bằng file corrections riêng (giống `youtube_calls_corrections.json`), không sửa nhãn.

**Prompt thực hiện**
```text
Thực hiện E4. Chỉ dùng nguồn đã được duyệt ở E3.
Tạo tools/en_test_build.py sinh các tập ở mục E4, mỗi dòng có các trường giống data/processed/*.jsonl
cộng thêm "language": "en". Với cuộc gọi thật: chuyển audio → transcript bằng Whisper EN đã chọn ở E2,
ghi lỗi nghe nhầm vào data/en_calls_corrections.json.
Ghi MANIFEST_en_test.json (SHA-256 từng file, số mẫu, phân bố nhãn, real/synthetic).
Báo cáo số liệu thật: số mẫu, NORMAL/PHISHING, real/synthetic, độ dài trung bình.
Sau bước này các file test là READ-ONLY. DỪNG.
```

**Prompt kiểm tra**
```text
Kiểm tra E4: (1) tính lại SHA-256 và so với manifest; (2) tìm trùng/gần trùng (MinHash hoặc
n-gram Jaccard ≥ 0.8) giữa các tập test EN với nhau và với mọi nguồn dự kiến dùng train;
(3) lấy ngẫu nhiên 20 mẫu, đọc và xác nhận nhãn hợp lý — chỉ BÁO CÁO, không sửa nhãn;
(4) xác nhận không file test nào chứa PII thật (số điện thoại, số tài khoản thật).
```

**DONE khi:** manifest khóa; báo cáo rò rỉ = 0 (hoặc đã loại bỏ và ghi lại).

---

### E5 — Dịch dataset Việt → Anh

**Mục tiêu:** bổ sung dữ liệu train tiếng Anh từ dữ liệu Việt, đánh dấu rõ synthetic.

**Phạm vi dịch**
| Nguồn | Dịch? | Lý do |
|---|---|---|
| `ivpds_generated_vi` | Có (hoặc viết generator tiếng Anh tương ứng — xem dưới) | kịch bản lừa đảo đa dạng |
| `ivpds_handwritten_vi` | Có | chất lượng cao |
| `youtube_calls` (vi) | Có | kịch bản thật |
| `adamtc_scam_dialogues` | **Không** — dùng bản gốc tiếng Anh nếu E3 tìm được | tránh dịch ngược |
| `vlsp_ordinary_speech` | **Không** | không tạo ra lời nói tiếng Anh thật; NORMAL lấy từ nguồn E3 |
| `validation_vi_context`, `test_vi_context`, `test_real_calls` | **Không** | là tập đánh giá tiếng Việt |

Phương án thay thế cho `ivpds_generated_vi`: viết `tools/dataset_synthesize_en.py` dựa trên cấu trúc của `dataset_synthesize_vi.py` nhưng dùng kịch bản lừa đảo phổ biến bằng tiếng Anh (IRS/SSA, tech support, gift card, grandparent, bank fraud alert, delivery) → văn tự nhiên hơn bản dịch máy. **Đề xuất làm cả hai** và so sánh ở E8.

**Định dạng mỗi dòng (bổ sung)**
```json
{"id": "en-tr-<id gốc>", "language": "en", "synthetic": true,
 "source": "translated_from_vi:<nguồn gốc>", "translated_from_id": "<id gốc>",
 "translator": "Helsinki-NLP/opus-mt-vi-en", "translator_revision": "<hash>",
 "localized": true, "cluster": "<giữ nguyên cluster gốc>", "label": 1, "label_name": "PHISHING",
 "text": "...", "text_plain": "..."}
```

**Quy tắc chất lượng**
- Dịch theo lượt lời, giữ cấu trúc người nói; giữ nguyên `cluster` để split theo hội thoại.
- Bản địa hóa (D4) bằng bảng ánh xạ có version (`data/en_localization_map.json`), không sửa tay từng câu.
- Lọc tự động: còn ký tự tiếng Việt có dấu, câu lặp, tỉ lệ độ dài bất thường, bản dịch rỗng.
- QA người: lấy ngẫu nhiên 100 mẫu (cân bằng nhãn/nguồn), chấm 3 mức (tốt / dùng được / hỏng) + "nhãn còn đúng không". Tỉ lệ hỏng > 10% → đổi công cụ dịch.

**Prompt thực hiện**
```text
Thực hiện E5. Đọc tools/translated_calls_fetch.py để tái sử dụng cách dịch đã có (chiều ngược lại).
Tạo tools/dataset_translate_vi_en.py: dịch các nguồn được đánh dấu "Có" trong bảng E5 từ
data/processed/train.jsonl và validation.jsonl (giữ nguyên split và cluster), dùng công cụ dịch đã duyệt ở D3,
áp bảng bản địa hóa data/en_localization_map.json. Ghi ra data/synthetic/en_translated_from_vi.jsonl
theo đúng định dạng ở mục E5. Chạy bộ lọc tự động và ghi data/synthetic/TRANSLATE_REPORT.json
(số dịch, số bị lọc theo từng lý do, thời gian, phần cứng).
Xuất data/synthetic/en_translation_qa_sample.csv (100 mẫu) để tôi chấm tay.
KHÔNG đưa vào train cho tới khi tôi chấm xong QA. Viết pytest cho bộ lọc và bảng bản địa hóa. DỪNG.
```

**Prompt kiểm tra**
```text
Kiểm tra E5: (1) đếm số dòng đầu vào/đầu ra theo nguồn và nhãn, giải thích mọi chênh lệch;
(2) xác nhận không có dòng nào từ các tập *_vi_context, test_real_calls, adamtc hay vlsp bị dịch;
(3) xác nhận mỗi dòng có synthetic=true, translated_from_id trỏ tới id tồn tại;
(4) tìm gần trùng giữa en_translated_from_vi.jsonl và các tập test EN đã đóng băng ở E4;
(5) tổng hợp kết quả QA tay của tôi: tỉ lệ tốt/dùng được/hỏng, số mẫu nhãn bị đổi nghĩa.
```

**DONE khi:** QA tay đạt ngưỡng; báo cáo real/synthetic rõ ràng.

---

### E6 — Chuẩn bị dataset tiếng Anh

**Mục tiêu:** `train_en.jsonl`, `validation_en.jsonl` + `AUDIT_en.json`.

**Prompt thực hiện**
```text
Thực hiện E6. Mở rộng tools/dataset_prepare.py (hoặc tạo dataset_prepare_en.py dùng chung hàm) để gộp:
nguồn tiếng Anh gốc đã duyệt + en_translated_from_vi.jsonl (+ synthesize_en nếu có).
Chạy đủ các kiểm tra CLAUDE.md §18: missing, duplicate, near-duplicate, empty, ngôn ngữ (phát hiện mẫu
không phải tiếng Anh), mất cân bằng lớp, PII, leakage. Split theo cluster; mẫu dịch giữ split của bản gốc.
Loại mọi mẫu gần trùng với các tập test EN đã đóng băng (kiểm tra hash manifest trước).
Ghi data/processed/AUDIT_en.json và báo cáo: Real / Synthetic / Total / Synthetic % cho từng split,
theo nguồn và theo nhãn. DỪNG.
```

**Prompt kiểm tra**
```text
Kiểm tra E6: (1) không cluster nào xuất hiện ở hai split; (2) không mẫu train nào gần trùng test EN;
(3) tỉ lệ synthetic từng split khớp AUDIT_en.json; (4) chạy dataset audit lại từ đầu và so số liệu;
(5) liệt kê limitation (vd: lớp NORMAL ít dữ liệu thật).
```

---

### E7 — Rule Engine tiếng Anh (chạy song song từ sau E1)

**Mục tiêu:** `app/rules_en.py` dùng chung `Indicator`, `Severity`, `Turn`; có versioning riêng.

**Việc làm**
- Tách phần dùng chung (enum, dataclass, interface) khỏi `rules.py` nếu cần — không đổi hành vi tiếng Việt.
- Luật tiếng Anh có ngữ cảnh: chủ thể (I/my/me vs you/your), phủ định (never, don't share), kể lại vs yêu cầu.
- Kịch bản bổ sung: IRS/SSA/police (`AUTHORITY_IMPERSONATION`, `LEGAL_THREAT`), tech support + AnyDesk/TeamViewer (`REMOTE_ACCESS_REQUEST`), gift card/crypto/wire (`UNUSUAL_PAYMENT`), grandparent/kidnap (`HARM_THREAT`), "don't tell anyone" (`SECRECY_DEMAND`).
- Tests tương đương Case A–F của CLAUDE.md §31 bằng tiếng Anh.

**Prompt thực hiện**
```text
Thực hiện E7. Đọc toàn bộ app/rules.py và tests/test_rules*.py trước.
Tạo app/rules_en.py dùng chung Indicator/Severity/Turn với rules.py (tách module chung nếu cần, chứng minh
bằng test rằng kết quả tiếng Việt không đổi). Viết luật tiếng Anh có ngữ cảnh cho mọi Indicator.
Test bắt buộc (tests/test_rules_en.py), mỗi indicator có positive / negative / context / false-positive / edge:
 A "I'd like to buy your product."                                    → không HIGH
 B "Send me your account number so I can transfer the money."         → không tự động HIGH
 C "I'm calling from your bank. There's a problem with your account. Give me your account number." → risk tăng
 D "I'm calling from your bank. There's a problem with your account. Read me the code we just sent." → HIGH
 E "Transfer the money now or your account will be locked."           → URGENCY, ACCOUNT_LOCK_THREAT, MONEY_TRANSFER
 F "I logged into my bank and entered my own one-time code."          → không HIGH
Chạy tools/evaluate_rules.py --language en trên validation_en_context (KHÔNG dùng test EN để chỉnh luật).
Ghi các dòng đã dùng để chỉnh luật vào data/rule_tuning_rows_en.json. DỪNG.
```

**Prompt kiểm tra**
```text
Kiểm tra E7: chạy toàn bộ pytest (cả test_rules.py tiếng Việt). Chạy rule engine EN một lần duy nhất trên
test EN đã đóng băng, báo precision/recall từng indicator và 10 lỗi tiêu biểu. Xác nhận không mẫu test nào
nằm trong rule_tuning_rows_en.json.
```

---

### E8 — Train NLP Model tiếng Anh

**Mục tiêu:** artifact `models/<en-model>/` với `nlp_config.json` có `"language": "en"`, `"word_segmentation": false`.

**Thí nghiệm (theo thứ tự)**
1. Baseline TF-IDF + LogReg (`training/baseline.py --language en`).
2. Fine-tune `distilroberta-base`, `roberta-base`, `microsoft/deberta-v3-base`.
3. Ablation dữ liệu: (a) chỉ tiếng Anh gốc, (b) chỉ dữ liệu dịch, (c) gộp — để biết dữ liệu dịch có thật sự giúp ích trên **dữ liệu thật**.
4. Chọn model trên `validation_en_context` (+ phần NORMAL thật), không trên validation dịch.

**Prompt thực hiện**
```text
Thực hiện E8. Đọc training/common.py, baseline.py, finetune.py, evaluate.py, run_round7.sh.
Thêm tham số --language en (EVALUATION_SETS và SELECTION_SET riêng cho tiếng Anh), không phá luồng tiếng Việt.
Chạy: baseline; fine-tune 3 model nền ở mục E8; ablation dữ liệu (a)(b)(c). Seed cố định, ghi đủ CLAUDE.md §24.
Chọn model trên validation_en_context. Chỉ SAU khi chọn xong mới chạy test EN đã đóng băng, một lần.
Báo cáo từng tập RIÊNG BIỆT (đặc biệt test_real_calls_en): precision, recall, F1, confusion matrix,
FP/FN; error analysis theo CLAUDE.md §26 (10 FP + 10 FN). So sánh với baseline.
Không sửa nhãn test, không chỉnh threshold trên test. DỪNG.
```

**Prompt kiểm tra**
```text
Kiểm tra E8: (1) xác nhận hash các file test khớp manifest trước khi đánh giá; (2) nạp artifact bằng
app.nlp.TextClassifier và chạy lại evaluate cho model được chọn — số phải khớp báo cáo;
(3) nếu chênh lệch giữa test dịch và test thật > 15 điểm F1, ghi rõ là KNOWN LIMITATION;
(4) kiểm tra ablation: dữ liệu dịch có cải thiện trên test thật không? Báo cáo trung thực cả khi không.
```

**DONE khi:** đủ điều kiện "Đối với AI" trong CLAUDE.md §44, cho tiếng Anh.

---

### E9 — Tích hợp NLP EN vào AI service + hiệu chỉnh Risk Engine

**Prompt thực hiện**
```text
Thực hiện E9. Thêm AI_NLP_MODEL_DIR_EN; main.py nạp TextClassifier theo ngôn ngữ; kiểm tra
nlp_config.json["language"] khớp với ngôn ngữ được cấu hình (lệch → không nạp, báo lỗi).
Classification/risk/live chọn Rule Engine + NLP theo language. Risk Engine dùng chung công thức;
hiệu chỉnh trọng số/ngưỡng riêng cho tiếng Anh bằng tools/risk_evaluate.py --language en trên validation EN,
lưu cấu hình theo ngôn ngữ, không đổi cấu hình tiếng Việt. Cập nhật /v1/info và docker-compose (mount artifact EN).
Pytest: nạp đúng model theo ngôn ngữ, lệch ngôn ngữ, thiếu artifact EN, vi không đổi. DỪNG.
```

**Prompt kiểm tra**
```text
Kiểm tra E9: chạy pytest; gọi API thật trong docker với 6 câu Case A–F tiếng Anh và 6 câu tiếng Việt,
ghi riskScore/riskLevel/indicators thật. Kết quả tiếng Việt phải giống trước E9. Báo cáo ngưỡng risk EN
cùng bằng chứng đã dùng để chọn.
```

---

### E10 — Backend Spring Boot + Flyway

**Việc làm**
- `V10__call_language.sql`: thêm cột `language VARCHAR(8) NOT NULL DEFAULT 'vi'` (+ CHECK `IN ('vi','en')`) vào bảng phù hợp (`call_records` và/hoặc `transcripts`, live calls).
- DTO/Controller nhận `language`; AI client chuyển tiếp; OpenAPI cập nhật.
- Lỗi 503 từ AI cho `en` → trạng thái phân tích FAILED rõ ràng, **không** tạo risk giả.

**Prompt thực hiện**
```text
Thực hiện E10. Đọc migration V1–V9, module call/audio/analysis, AI client và test hiện có.
Thêm V10 migration, trường language trong DTO/entity/OpenAPI, chuyển tiếp tới AI service.
Test: JUnit + Mockito cho AI client (en OK, en 503, language không hợp lệ), Testcontainers cho migration
và luồng upload→phân tích với language=en (AI service mock ở mức HTTP chỉ trong test, ghi rõ).
Chạy ./mvnw verify (hoặc lệnh build hiện có) và báo cáo thật. DỪNG.
```

**Prompt kiểm tra**
```text
Kiểm tra E10: chạy migration trên DB có dữ liệu cũ → bản ghi cũ có language='vi'. Gọi API backend thật
(docker compose) với audio tiếng Anh, kiểm tra bản ghi DB và response. So OpenAPI trước/sau.
```

---

### E11 — Mobile + Admin

**Prompt thực hiện**
```text
Thực hiện E11. Mobile (ivpds-user-app): thêm chọn ngôn ngữ cuộc gọi (vi/en) khi upload và khi bắt đầu live,
lưu lựa chọn gần nhất bằng Zustand, gửi qua API thật; hiển thị ngôn ngữ ở kết quả/lịch sử.
Admin (ivpds-admin-web): cột/bộ lọc ngôn ngữ, hiển thị model STT/NLP đã dùng.
Thêm/ cập nhật test hiện có, chạy test và typecheck, báo cáo thật. DỪNG.
```

**Prompt kiểm tra**
```text
Kiểm tra E11: chạy test + typecheck cả hai app; chạy app với backend thật, upload 1 audio tiếng Anh và
1 tiếng Việt, chụp màn hình kết quả và lịch sử; admin lọc theo ngôn ngữ đúng.
```

---

### E12 — E2E tiếng Anh + báo cáo cuối

**Prompt thực hiện**
```text
Thực hiện E12. Chạy E2E đầy đủ (CLAUDE.md §40) cho cả vi và en: upload audio thật → FFmpeg → Whisper →
Rule + NLP → Risk → DB → History → Mobile/Admin; và một phiên live tiếng Anh.
Cập nhật Requirement Traceability Matrix với các dòng English support.
Báo cáo cuối: mỗi phần PASS/PARTIAL/FAIL/NOT VERIFIED/BLOCKED; ghi rõ số liệu NLP EN trên test thật
và tỉ lệ synthetic của dữ liệu train EN.
```

**Prompt kiểm tra**
```text
Audit cuối: đối chiếu từng dòng RTM với file code, test, evidence thật. Mọi dòng thiếu evidence phải
là NOT VERIFIED. Không được đánh dấu "English support VERIFIED" nếu test_real_calls_en chưa chạy
hoặc quá nhỏ để kết luận (ghi rõ số mẫu).
```

---

## 4. Rủi ro chính

| Rủi ro | Ảnh hưởng | Giảm thiểu |
|---|---|---|
| Dữ liệu train EN gần 100% synthetic | Model tốt trên giấy, kém thực tế | Test thật đóng băng (E4), ablation (E8), báo cáo riêng |
| Kịch bản Việt ≠ kịch bản lừa đảo tiếng Anh | Bỏ sót kiểu lừa đảo phương Tây | Nguồn EN gốc (E3) + generator EN (E5) |
| Dịch máy sai nghĩa/đổi nhãn | Nhãn nhiễu | Lọc tự động + QA tay 100 mẫu |
| Thiếu NORMAL tiếng Anh thật | Báo nhầm nhiều | Nguồn hội thoại thường thật (E3) |
| RAM/CPU khi nạp 2 Whisper + 2 NLP | Chậm, OOM | Lazy-load, int8, đo ở E1 |
| Thay đổi contract API | Vỡ mobile/admin | Trường mới đều tùy chọn, mặc định `vi` |
| License (NLLB CC-BY-NC, YouTube) | Pháp lý | Kiểm tra ở E3/D3, không đưa nội dung có bản quyền vào git |

---

## 5. Trả lời câu hỏi "làm cái nào trước?"

```text
E0 (duyệt) → E1 (STT EN + language) → E3 (duyệt nguồn EN) → E4 (đóng băng test EN)
                                    ↘ E7 (Rule EN, song song)
           E5 (dịch VI→EN) có thể bắt đầu sau E3, nhưng chỉ được đưa vào train sau khi E4 đã đóng băng.
```
