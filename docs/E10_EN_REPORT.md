# E10 — Backend Spring Boot + Flyway: ngôn ngữ cuộc gọi (2026-12-08)

Trạng thái: **XONG** (user duyệt 2026-12-08).

## Thay đổi
| File | Nội dung |
|---|---|
| `db/migration/V10__call_language.sql` | `call_records.language` varchar(8) NOT NULL DEFAULT 'vi', CHECK vi/en/auto. `transcripts`: `language_source` (USER/DEFAULT/AUTO/FALLBACK, null cho dữ liệu cũ), `language_confirmation_required` boolean NOT NULL DEFAULT false, CHECK `language` vi/en |
| `call/CallLanguages.java` (mới) | vi (mặc định) / en / auto; sai -> 400 `INVALID_LANGUAGE` |
| `call/CallRecord`, `CallResponse`, `CallController`, `CallService` | Upload nhận `language`; response có `language` |
| `analysis/AiClient` | `transcribe(..., language)` gửi form field `language`; kiểm tra AI trả `language` là vi/en và đúng ngôn ngữ đã yêu cầu (trừ auto), sai -> `AI_SERVICE_INVALID_RESPONSE`. `assessRisk(text, language, ...)` gửi `language` (thứ tự trường cố định) |
| `analysis/AnalysisProcessor` | Lấy ngôn ngữ của cuộc gọi, gửi khi nhận dạng; đánh giá rủi ro theo ngôn ngữ AI thực sự dùng; lưu nguồn và cờ xác nhận. Lỗi 503 của AI (`NLP_MODEL_UNAVAILABLE`, `RULE_ENGINE_UNAVAILABLE`, `STT_UNAVAILABLE`) -> FAILED kèm mã, không có kết quả rủi ro |
| `analysis/Transcript`, `AnalysisResponse` | `languageSource`, `languageConfirmationRequired` |
| `analysis/LiveCallController`, `LiveCallTickets`, `LiveCallSocketHandler`, `LiveCallRecorder` | Mở live nhận `language`; backend mở `/v1/live-sessions?language=...`; với auto đọc sự kiện `language`/`final` của AI để lưu ngôn ngữ đã khóa |
| `history/CallHistoryQueries`, `HistoryResponse`, `HistoryController`, `admin/AdminCallController` | Lịch sử có `language` (người dùng chọn) và `analysis.language`, `analysis.languageConfirmationRequired`; lọc `?language=` (cho E11 admin) |
| `docs/API_BACKEND.md`, `docs/LIVE_CALL_API.md` | Tài liệu trường `language` |

## Test
`JAVA_HOME=jdk-25 ./mvnw -B verify` (target Java 21, Testcontainers PostgreSQL 17 + MinIO, Docker Desktop): **196 tests, 0 failures, 0 errors, 0 skipped — BUILD SUCCESS**.
Mới/sửa (AI service thay bằng stub HTTP/WebSocket CHỈ trong test):
- `AiClientTest` (+4): gửi language vi/en; auto đọc ngôn ngữ phát hiện + nguồn + cờ xác nhận; AI trả ngôn ngữ khác yêu cầu / ngoài vi-en / thiếu -> INVALID_RESPONSE; risk EN gửi `language: en`, giữ mã 503 `NLP_MODEL_UNAVAILABLE`.
- `AnalysisIntegrationTest` (+5): upload `en` -> phân tích EN, DB `en/USER`, lịch sử + lọc ngôn ngữ; EN + AI 503 -> FAILED, không có risk_results, transcript giữ; `auto` -> FALLBACK + cờ xác nhận, risk gửi `vi`; không gửi -> vi; `fr` -> 400, không lưu gì.
- `LiveCallIntegrationTest` (+4): mặc định `?language=vi`; auto -> lưu `en/AUTO` từ sự kiện của AI; `en` + lỗi `NLP_MODEL_UNAVAILABLE` -> FAILED, không risk; `fr` -> 400.
- `CallLanguageMigrationTest` (mới): PostgreSQL thật, migrate tới V9, chèn dữ liệu cũ, migrate lên V10 -> cũ = 'vi', nguồn null, cờ false; CHECK chặn 'fr', transcript 'auto', nguồn lạ.
- `SchemaMigrationTest`: danh sách version thêm "10".

## Kiểm tra trên hệ thống thật (docker compose, 2026-12-08)
- **Migration trên DB có dữ liệu cũ**: Flyway "Migrating schema public to version 10 - call language" thành công; 8 `call_records` cũ -> `vi`; 8 `transcripts` cũ -> `vi`, nguồn null, cờ false.
- **API thật** (backend + AI service thật, người dùng test `e10-check-*@example.com`):

| Upload | Kết quả |
|---|---|
| Robocall THẬT tiếng Anh (`robocall/audio/1017758_normalized.wav`, thuộc tập tune, không phải test đóng băng), `language=en` | COMPLETED, language en / USER, **96 HIGH**, ACCOUNT_LOCK_THREAT + CALL_HANDOFF + URGENCY, STT distil-large-v3, NLP distilroberta-en-all, risk 2026.12.1-en. Transcript: "You have an automatic utility outage within the next 30 to 45 minutes. Due to past due balance on your account. ... please press 1 ..." |
| Cùng file, `language=auto` | COMPLETED, language en / **AUTO**, 96 HIGH (cùng kết quả) |
| `scam_2p_bank_otp.phone.wav` (tiếng Việt), không gửi language | COMPLETED, vi / USER, 100 HIGH, PhoWhisper + PhoBERT + risk 2026.10.2 |
| `language=fr` | 400 INVALID_LANGUAGE |

- **OpenAPI trước/sau** (`/v3/api-docs`): chỉ THÊM, không xóa/đổi: query `language` ở POST /api/v1/calls, GET /api/v1/history, GET /api/v1/admin/calls; `OpenRequest.language`, `CallResponse.language`, `AnalysisResponse.languageSource/languageConfirmationRequired`, `AnalysisSummary.language/languageConfirmationRequired`, `HistoryResponse.language`.

## Ghi chú / hạn chế
- Không gửi `language` thì backend lưu `vi` và gửi rõ `language=vi` sang AI, nên `languageSource` là USER (không phải DEFAULT). Hành vi phân tích giống trước E10.
- OpenAPI mô tả `language` của POST /api/v1/calls như query param; gửi dạng form field multipart cũng được (test dùng form field).
- Live `auto`: AI service không gửi `sttModel` trong sự kiện `language`, nên `details.sttModel` của cuộc gọi live auto có thể null.
- NOT VERIFIED: phiên live tiếng Anh với audio thật qua backend thật (chỉ có test tích hợp với stub WebSocket).
- Dữ liệu thử còn trong DB dev: 1 người dùng `e10-check-*@example.com` và 3 cuộc gọi.
- Bằng chứng phụ cho E1: lần đầu có transcript tiếng Anh từ **audio thật** (1 robocall) qua toàn pipeline.
