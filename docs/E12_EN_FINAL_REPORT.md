# E12 — E2E tiếng Anh + báo cáo cuối hỗ trợ cuộc gọi tiếng Anh (2026-12-08)

Trạng thái: **XONG** (user duyệt 2026-12-08). Kết luận chung: **English support = PARTIALLY VERIFIED** (không phải VERIFIED; lý do ở mục 4).

## 1. E2E chạy thật hôm nay (docker compose: backend, AI service, PostgreSQL, MinIO)
Tất cả là audio thật; robocall `1017758` thuộc tập tune (không thuộc test đóng băng). Bằng chứng: scratchpad `e12_e2e.json`, `e12_live_en.txt`, `e12_live_auto.txt` và ảnh E11.

| Luồng | Đầu vào | Kết quả |
|---|---|---|
| Upload EN | robocall chuyển sang **mp3** (FFmpeg phải giải mã), `language=en` | COMPLETED, en/USER, **96 HIGH**, ACCOUNT_LOCK_THREAT + CALL_HANDOFF + URGENCY, distil-large-v3 + distilroberta-en-all + rules 2026.12.3-en + risk 2026.12.1-en; MinIO `audio/mpeg`, 20,487 s |
| Upload VI | `scam_2p_bank_otp.phone.wav` chuyển sang **m4a/AAC**, `language=vi` | COMPLETED, vi/USER, **92 HIGH**, ACCOUNT_LOCK_THREAT + BANK_IMPERSONATION + URGENCY, PhoWhisper + PhoBERT r6 + risk 2026.10.2; 57,472 s |
| Lịch sử (user) | `?language=en` / `?language=vi` | mỗi cuộc chỉ nằm trong đúng bộ lọc của nó |
| Admin API | `/admin/calls?language=en|vi` (tài khoản admin user cung cấp) | như trên |
| Mobile (E11, emulator) | wav EN chọn English, wav VI chọn Tiếng Việt | 96 HIGH / 100 HIGH, lịch sử ghi "Tiếng Anh" |
| **Live EN** | robocall PCM 16 kHz qua `tools/live_call_demo.py --language en` (đóng vai app) | alert MEDIUM ở giây 4,9, alert HIGH ở giây 18,2; FINAL **96 HIGH**; lưu en/USER, source LIVE, WAV 20,487 s; độ trễ chữ 6,2–9,2 s |
| **Live auto** | cùng audio, `--language auto` | sự kiện `language`: en, AUTO, p 0,979 ở giây 19,4; FINAL 96 HIGH; lưu en/AUTO |

Nhận xét thật:
- VI: bản m4a mất dấu hiệu OTP_REQUEST (92 thay vì 100 của bản wav) do transcript khác sau khi nén AAC. Vẫn HIGH.
- Live auto: AI chỉ khóa ngôn ngữ sau ~10 s lời nói, nên câu đầu và cảnh báo đầu tiên đến trễ hơn (+19,5 s so với +8,3 s khi chọn en).
- Live auto: `transcripts.stt_model` trống (sự kiện `language` của AI không có sttModel) — KNOWN LIMITATION từ E10.
- Lần chạy live auto đầu tiên: container không gọi được `host.docker.internal` (timeout, backend không nhận request); chạy lại thì được. Lỗi mạng môi trường thử, không phải lỗi hệ thống.

## 2. Số liệu AI tiếng Anh (từ E7–E9, không chạy lại test đóng băng)
**Dữ liệu train EN** (`train_en.jsonl`): 18.344 mẫu = 6.162 thật (đều NORMAL) + 12.182 synthetic (5.478 NORMAL, 6.704 PHISHING).
**Synthetic 66,4%. 100% mẫu PHISHING để train là synthetic** (dịch VI→EN + Claude viết); không có cuộc lừa đảo tiếng Anh thật nào trong train.
validation_en: 3.190 (1.089 thật / 2.101 synthetic).

**Test thật đóng băng `test_real_calls_en`: 505 cuộc (128 lừa đảo, 377 bình thường).** Lừa đảo gồm robocall 108 + youtube_scam 20 — chỉ 2 nguồn, robocall chiếm 84%.
| Thành phần | Precision | Recall | F1 | FP / 377 | FN / 128 |
|---|---|---|---|---|---|
| Rule Engine 2026.12.3-en | — | 0,609 | — | 5 | 50 |
| NLP distilroberta-en-all | 0,979 | 0,742 | 0,844 | 2 | 33 |
| **Risk Engine 2026.12.1-en (MEDIUM+)** | 0,937 | **0,813** | ≈0,870 | 7 (HIGH 2) | 24 |
NLP theo nguồn: robocall 87/108, **youtube_scam 8/20 (40%)**.

## 3. Requirement Traceability Matrix — hỗ trợ tiếng Anh
| Requirement (README sau D6) | Code | Test | Evidence | Status |
|---|---|---|---|---|
| STT tiếng Anh (Whisper gốc) | `ai/app/stt*`, distil-large-v3 | pytest (E1) | Transcript đúng trên robocall thật (upload mp3/wav, live); **WER tiếng Anh chưa đo** (E2 dừng theo quyết định user) | **PARTIAL** |
| Tự nhận ngôn ngữ + xác nhận khi không chắc | `ai/app/language*`, `languageConfirmationRequired` | pytest (E1), backend/mobile test | auto đúng en trên 1 audio thật (upload + live, p 0,979); **độ chính xác nhận ngôn ngữ trên tập thật: NOT VERIFIED** | **PARTIAL** |
| Chọn ngôn ngữ thủ công (D1) | backend `CallLanguages`, mobile `callLanguageStore` | JUnit, jest | Emulator: English/Tiếng Việt, nhớ lựa chọn; 400 với `fr` | **PASS** (upload); live trên mobile **NOT IMPLEMENTED** |
| Rule Engine tiếng Anh | `ai/app/rules_en.py` | pytest | recall 60,9%, FP 5/377 trên test thật | **PASS** (có hạn chế: robocall một chiều, câu xác minh danh tính) |
| NLP Model tiếng Anh riêng, metric tách biệt | `ai/models/distilroberta-en-all-r3` (từ 2026-12-10, `docs/R3_EN_REPORT.md`; trước đó `distilroberta-en-all`) | `training.r3_en_tests`, pytest 781 pass | NLP F1 0,884, youtube_scam 17/20; Risk 108/128, FP 7/377; CallFriend FP 14/459 đoạn | **PARTIAL** (số test không độc lập hoàn toàn: chọn model sau khi xem test; youtube_scam chỉ 20 cuộc) |
| Risk Engine theo ngôn ngữ | `ai/app/risk.py` (`ENGLISH`) | pytest 780 pass + 1 xfail (E9) | recall 81,3%, FP 7/377; Case A–F | **PARTIAL** (KNOWN LIMITATION: B, F lên MEDIUM; C < B; chốt cuộc gọi dài làm sót 3 cuộc thật) |
| API/DB lưu ngôn ngữ | V10, `AiClient`, `AnalysisProcessor` | `./mvnw verify` 196 pass | Migration trên DB cũ; E2E mục 1 | **PASS** |
| Live tiếng Anh | `LiveCallSocketHandler`, `ai/app/live.py` | JUnit (stub), pytest | 2 phiên thật qua backend (en, auto) | **PASS** (1 audio; auto: cảnh báo đầu trễ, sttModel trống) |
| Mobile hiển thị ngôn ngữ | `ivpds-user-app` | jest 279 pass, tsc | Ảnh emulator E11 | **PASS** |
| Admin cột/lọc ngôn ngữ, model đã dùng | `ivpds-admin-web` | vitest 20 pass, tsc, build | API thật qua proxy Vite; **chưa xem giao diện trong trình duyệt** | **PARTIAL** |
| Lọc/thống kê theo ngôn ngữ | history/admin `?language=` | JUnit | Mục 1 | **PASS** (lọc); thống kê (dashboard) theo ngôn ngữ **NOT IMPLEMENTED** |
| Tiếng Việt không bị ảnh hưởng | — | toàn bộ test VI cũ pass | E9: 6 case VI giống hệt trước/sau; E2E VI mục 1 | **PASS** |

## 4. Vì sao không ghi "English support VERIFIED"
- Test thật có 505 cuộc nhưng chỉ **128 cuộc lừa đảo từ 2 nguồn**, 84% là robocall một chiều. Kiểu lừa đảo hội thoại hai chiều (giả danh ngân hàng, công an, hỗ trợ kỹ thuật) chỉ có 20 mẫu (youtube_scam) và NLP chỉ bắt được 8.
- Không có cuộc lừa đảo tiếng Anh thật nào trong dữ liệu train.
- WER tiếng Anh và độ chính xác tự nhận ngôn ngữ chưa đo.
- E2E thật chỉ dùng 1 audio tiếng Anh (robocall) cho upload và live.

## 5. Kết quả test cuối (lệnh thật)
| Phần | Lệnh | Kết quả | Lần chạy |
|---|---|---|---|
| AI | `docker run ... ivpds/ai:test python -m pytest` | 780 passed, 1 xfailed | E9, 2026-12-08 (code AI không đổi sau đó, trừ tool demo) |
| Backend | `JAVA_HOME=jdk-25 ./mvnw -B verify` | 196 passed | E10, 2026-12-08 |
| Mobile | `npx tsc --noEmit`, `npx jest` | 0 lỗi; 279 passed | E11, 2026-12-08 |
| Admin | `npm run typecheck`, `vitest run`, `lint`, `build` | 0 lỗi; 20 passed; build OK | E11, 2026-12-08 |

## 6. Thay đổi trong E12
- `ai/tools/live_call_demo.py`: thêm `--language vi|en|auto`, in sự kiện `language`, in ngôn ngữ và risk engine đã lưu.
- File tạm `ai/data/live_en_robocall.raw`, `ai/data/e12_en.mp3`, `ai/data/e12_vi.m4a` (sinh từ audio có sẵn; có thể xóa).
- Dữ liệu thử thêm vào DB dev (người dùng `e10-check-*`): 2 upload + 2 live.

## 7. Việc nên làm tiếp (đề xuất, chưa làm)
1. Thu thêm cuộc lừa đảo tiếng Anh thật hai chiều (có license) cho test, rồi cho train.
2. Đo WER tiếng Anh và độ chính xác tự nhận ngôn ngữ trên audio thật.
3. Bản địa hóa câu giải thích dấu hiệu cho cuộc gọi tiếng Anh (ví dụ "Chuyển máy ... 'cán bộ'").
4. Màn hình live trên mobile (kèm chọn ngôn ngữ); gửi `sttModel` trong sự kiện `language` của AI.
5. Thống kê dashboard admin theo ngôn ngữ.
