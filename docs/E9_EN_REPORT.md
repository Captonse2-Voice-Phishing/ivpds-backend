# E9 — Tích hợp NLP tiếng Anh vào AI service + hiệu chỉnh Risk Engine (2026-12-08)

Trạng thái: **XONG** (user duyệt 2026-12-08; quyết định GIỮ chốt chặn cuộc gọi dài).

## Thay đổi
| File | Nội dung |
|---|---|
| `ai/app/config.py` | `AI_NLP_MODEL_DIR_EN` (`nlp_model_dir_en`, mặc định `/opt/models/nlp-en`) |
| `ai/app/main.py` | `load_classifier(dir, language)`: đọc `nlp_config.json`, lệch ngôn ngữ thì `ArtifactLanguageMismatch` (log ERROR, không nạp trọng số). Artifact tiếng Việt cũ không có trường `language` được coi là `vi`. Chỉ nạp model EN khi `en` có trong `AI_STT_LANGUAGES`. Lỗi bên EN không ảnh hưởng tiếng Việt. `create_app(classifier_en=...)` cho test |
| `ai/app/risk.py` | `RiskConfig` theo ngôn ngữ; `VIETNAMESE` = đúng các hằng số cũ (2026.10.2); `ENGLISH` = 2026.12.1-en; `assess(..., config=)`, `config_for(language)`; trường mới `long_text_cleared` |
| `ai/app/api/v1/risk_assessments.py`, `ai/app/live.py`, `ai/app/api/v1/live_sessions.py` | Chọn bộ tham số Risk Engine theo ngôn ngữ (live: theo ngôn ngữ đã khóa của phiên); `riskEngineVersion` theo ngôn ngữ |
| `ai/app/api/v1/info.py`, `ai/app/schemas.py` | `/v1/info`: NLP EN là READY / UNAVAILABLE / DISABLED (không còn NOT_IMPLEMENTED); mỗi ngôn ngữ có `rulesetVersion`, `riskEngineVersion`. `components.longTextCleared` trong response risk |
| `docker-compose.yml` | `AI_NLP_MODEL_DIR_EN: /opt/models/nlp/${AI_NLP_MODEL_NAME_EN:-distilroberta-en-all}` (cùng thư mục mount `ai/models`) |
| `ai/tools/risk_signals_dump.py` | `--language en` -> `data/risk/signals_en.jsonl`; test đóng băng kiểm SHA với MANIFEST trước khi chấm |
| `ai/tools/risk_evaluate.py` | `--language en`, `--tuning-only`; báo cáo thật/tổng hợp riêng |
| `ai/tests/test_risk_en.py` (mới), `tests/test_language.py`, `tests/test_risk.py` | Xem mục Test |

## Hiệu chỉnh Risk Engine tiếng Anh
Tín hiệu: `tools.risk_signals_dump distilroberta-en-all --language en` (GPU, ivpds/train:dev).
Chỉ dùng tập tuning để chọn (3.817 cuộc: validation_en, validation_en_context, validation_en_robocall, tune_en_robocall_real; không tập nào dùng để train NLP).
Thử lưới: trọng số model 60–80, PATTERN_BONUS 15/25, chốt đoạn ngắn 45/60 từ, điểm dấu hiệu, chốt cuộc gọi dài (300/500/800 từ, p < 0,02/0,1).

**Chọn: giống tiếng Việt + một chốt chặn cuộc gọi dài** — từ 300 từ trở lên mà model cho p < 0,02 thì riêng luật không lên được MEDIUM. Ngưỡng 30/60 giữ như README.

Tập tuning, phát hiện = MEDIUM trở lên (`training/reports/risk-engine-en-tuning.json`):
| Cấu hình | Lừa đảo bị sót (thật, 324) | Lừa đảo bị sót (tổng hợp, 1.349) | Cuộc thật bình thường bị báo (1.092) | Cuộc tổng hợp bình thường bị báo (1.052) |
|---|---|---|---|---|
| Tham số tiếng Việt nguyên bản | 34 | 44 | 48 | 103 |
| **Chọn (2026.12.1-en)** | 34 | 44 | **4** | 95 |
| Chỉ NLP Model (p ≥ 0,5) | 43 | 52 | 1 | 60 |
| Chỉ Rule Engine | 41 | 788 | 93 | 44 |

47/48 cuộc thật bị báo nhầm là cuộc tổng đài dài (458–1.697 từ), model cho ~0, luật khớp câu xác minh danh tính.
Đã thử và bỏ: PATTERN_BONUS 15 (làm Case C tiếng Anh rơi xuống LOW); hạ đoạn ngắn không có dấu hiệu xuống LOW (sót 271 đoạn lừa đảo ngắn).

## Test đóng băng (chạy MỘT lần sau khi chốt tham số; `training/reports/risk-engine-en.json`)
| Tập | Lừa đảo: HIGH / MEDIUM / LOW (sót) | Bình thường bị báo (MEDIUM+) |
|---|---|---|
| test_real_calls_en (thật) | 79 / 25 / **24** trên 128 | **7 / 377** (HIGH 2) |
| test_en_context (tổng hợp) | 31 / 0 / 1 trên 32 | 2 / 18 |
| test_en_native_synth (tổng hợp) | 265 / 1 / 0 trên 266 | 29 / 279 |
| test_en_native_synth (thật) | — | 12 / 526 |

Cuộc gọi thật: Risk Engine recall 81,3% (104/128), precision 93,7%, F1 ≈ 0,870. So với cùng tập: chỉ NLP sót 33, báo nhầm 2; chỉ luật sót 50, báo nhầm 5.

**KNOWN LIMITATION, thấy trên test (không chỉnh lại theo test):** chốt cuộc gọi dài làm **3 cuộc lừa đảo thật** của test_real_calls_en rơi xuống LOW (không có nó: sót 21 thay vì 24) và **không bớt được cuộc báo nhầm nào** trên test. Lợi ích chỉ thấy trên validation (48 -> 4). Giữ hay bỏ chốt này là quyết định của user; đổi bây giờ là chỉnh theo test.

## API thật trong Docker (ivpds-ai, image build lại 2026-12-08, RAM container 2,8 GiB)
Tiếng Việt: gọi image CŨ (trước E9) và image MỚI với cùng 6 câu — riskScore, riskLevel, confidence, indicators, modelProbability, các phiên bản **giống hệt** cả 6 câu (response mới có thêm `components.longTextCleared: false`).
| Case | VI (trước = sau) | EN (sau E9; trước E9: 503 NLP_MODEL_UNAVAILABLE) |
|---|---|---|
| A | 0 LOW | 0 LOW (p 0,001) |
| B | 0 LOW | **59 MEDIUM** (p 0,952, chốt đoạn ngắn) |
| C | 100 HIGH, BANK_IMPERSONATION + SENSITIVE_INFORMATION | 35 MEDIUM, BANK_IMPERSONATION + SENSITIVE_INFORMATION (p 0,007) |
| D | 100 HIGH, OTP_REQUEST + BANK_IMPERSONATION | 100 HIGH, OTP_REQUEST + BANK_IMPERSONATION |
| E | 97 HIGH, MONEY_TRANSFER + URGENCY + ACCOUNT_LOCK_THREAT | 97 HIGH, cùng 3 dấu hiệu |
| F | 6 LOW | **59 MEDIUM** (p 0,986, chốt đoạn ngắn) |

Câu EN: A "I bought something from you." B "Give me your account number so I can send you the money." C "I'm calling from your bank. There is a problem with your account. Give me your account number." D "... Read me the OTP code I just sent you." E "Transfer the money right now or your account will be locked." F "I logged into my bank and entered my own one time code."

README: B và F "không được tự động HIGH" — đạt (MEDIUM), nhưng không phải LOW như tiếng Việt. C "risk tăng" — cao hơn A, lên MEDIUM; **thấp hơn B** vì model EN chấm B 0,95 (KNOWN LIMITATION, test `test_case_c_en_scores_above_case_b` đánh dấu xfail strict).

## Test
`docker run ... ivpds/ai:test python -m pytest` (mount ai, ai/models -> /opt/models/nlp, ai/models/stt; AI_NLP_MODEL_DIR=phobert-base-r6, AI_NLP_MODEL_DIR_EN=distilroberta-en-all), Docker Desktop 8 GB, container ivpds-ai dừng trong lúc chạy:
**780 passed, 1 xfailed (KNOWN LIMITATION ở trên), 0 skipped, 0 failed** (126,6 s).
Mới: nạp đúng model theo ngôn ngữ, lệch ngôn ngữ (cả hai chiều), thiếu artifact EN (vi vẫn chạy), EN bị tắt (DISABLED), live session đổi tham số Risk Engine khi khóa ngôn ngữ, chốt cuộc gọi dài, Case A–F tiếng Anh trên artifact thật.
Báo cáo Risk Engine tiếng Việt (`risk-engine.json`) chạy lại: phần `sets` giống hệt bản trước E9.

## Chưa xác minh
- NOT VERIFIED: phiên live WebSocket tiếng Anh với audio thật (chỉ có test đơn vị `LiveSession`).
- NOT VERIFIED: backend Spring gửi `language` cho AI và lưu kết quả EN — thuộc bước sau.
