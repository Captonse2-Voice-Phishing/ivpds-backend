# E4 — Tập test tiếng Anh đã đóng băng (2026-12-08)

Trạng thái: **đã dựng, chờ user duyệt**. Manifest: `ai/data/processed/MANIFEST_en_test.json` (SHA-256 từng file).
Danh sách khóa cho test (E5+ phải loại khỏi train): `ai/data/processed/en_test_reserved.json` (1.827 id nguồn).

| File | Mẫu | PHISHING / NORMAL | Thật / synthetic | Số từ TB |
|---|---|---|---|---|
| test_real_calls_en.jsonl | 617 | 238 / 379 | 617 / 0 | 192 |
| validation_en_context.jsonl | 100 | 62 / 38 | 0 / 100 (Claude viết) | 43 |
| test_en_context.jsonl | 50 | 32 / 18 | 0 / 50 (Claude viết) | 84 |
| test_en_native_synth.jsonl | 1.071 | 266 / 805 | 526 nhập vai (Harper, NatCS) / 545 LLM | 257 |

test_real_calls_en theo nguồn: YouTube scam 20 (transcript người chép), robocall FTC 218 PHISHING + 3 NORMAL
(audio chạy lại qua pipeline của service: FFmpeg + distil-large-v3; nhãn do Claude gán, `labels_claude.json`),
CallHome 176 NORMAL (250 từ đầu, transcript TalkBank), AIxBlock 200 NORMAL (20 cuộc/zip, 250 từ đầu, ASR của dataset).

Kiểm tra:
- SHA-256 khớp manifest; file đặt read-only; `tests/test_en_test_build.py` 7 passed.
- Gần trùng (5-gram Jaccard ≥ 0,8): trong test 0 (đã bỏ 4 robocall trùng kịch bản); test↔train 6 cặp AIxBlock → 6 cuộc train đó đã chuyển vào danh sách khóa.
- Phát hiện: `BothBosu/scam-dialogue` và `single-agent` chứa cùng hội thoại (chỉ khác nhãn người nói): 6.600 mẫu synthetic chỉ còn 5.454 cụm khác nhau.
- PII: số điện thoại/email thật trong cuộc gọi thật đã thay bằng 555-0100 / "an email address" (45 chỗ). Tập synthetic chứa số giả do LLM sinh (555-555-1234, 987-65-4321, 4532010123456789…), không phải dữ liệu thật — NOT VERIFIED từng số.
- 20 mẫu ngẫu nhiên đọc lại: nhãn hợp lý; ghi nhận rủi ro dưới đây (không sửa nhãn).

Hạn chế:
- Lừa đảo thật gần như toàn là **robocall độc thoại** (218); hội thoại lừa đảo thật chỉ có 20 (YouTube scam-baiting).
- NORMAL của AIxBlock là nhãn theo nguồn: một số cuộc gọi bán hàng outbound (Medicare, bảo hiểm) có lời mời gần giống robocall lừa đảo — có thể là ca khó thật, cũng có thể nhiễu nhãn.
- Thay chỗ PII đã che của AIxBlock bằng giá trị cố định tạo câu không tự nhiên ("Alex Alex", "Springfield Springfield").
- validation_en_context ngắn hơn test_en_context (43 so với 84 từ).
- Bản quyền video YouTube gốc: NOT VERIFIED. Robocall: CC BY-ND, chỉ dùng nội bộ.
