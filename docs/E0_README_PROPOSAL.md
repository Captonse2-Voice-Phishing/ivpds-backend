# E0 — ĐỀ XUẤT SỬA README: HỖ TRỢ CUỘC GỌI TIẾNG ANH

> Trạng thái: **ĐÃ DUYỆT và đã áp dụng vào README.md (2026-12-07).**
> Kế hoạch tổng: `docs/PLAN_ENGLISH_SUPPORT.md`. Ngày: 2026-12-07.

---

## 1. Lý do

README hiện giới hạn hệ thống ở tiếng Việt (§2 "Hỗ trợ tiếng Việt tốt", §8 "Chuyển audio tiếng Việt thành transcript").
User muốn phân tích được cả cuộc gọi tiếng Anh. Không sửa README thì mọi code tiếng Anh sẽ không truy xuất được về requirement (CLAUDE.md §1, §6).

## 2. Tác động

| Tầng | Thay đổi | Mức |
|---|---|---|
| FFmpeg | không đổi | — |
| Phát hiện ngôn ngữ | **mới**: Whisper `base` đa ngôn ngữ, bỏ phiếu trên 3 đoạn 30 s | thêm thành phần |
| STT | tiếng Việt giữ PhoWhisper; **thêm** Whisper tiếng Anh | thêm model |
| Rule Engine | giữ luật tiếng Việt; **thêm** bộ luật tiếng Anh, dùng chung danh sách indicator | thêm module |
| NLP Model | giữ PhoBERT; **thêm** model tiếng Anh riêng (phương án A) | thêm artifact |
| Risk Engine | cùng công thức; ngưỡng/trọng số hiệu chỉnh **riêng theo ngôn ngữ** | cấu hình |
| API (FastAPI ↔ Spring) | thêm trường **tùy chọn** `language`, `detectedLanguage`, `languageProbability`, `languageSource` | tương thích ngược |
| Database | Flyway migration mới: cột `language` (mặc định `'vi'`) | không đổi bảng |
| Mobile / Admin | hiển thị ngôn ngữ, cho phép chọn tay; admin lọc theo ngôn ngữ | UI nhỏ |
| Tài nguyên | thêm ~1–1,5 GB RAM cho các model mới (đo thật ở E1) | vận hành |

**Không thay đổi:** kiến trúc Modular Monolith, stack công nghệ (vẫn Whisper / Transformers / PyTorch / scikit-learn), danh sách bảng, luồng tiếng Việt.

## 3. Phương án đã chọn

Phương án A + các quyết định D1–D6 (ghi trong `PLAN_ENGLISH_SUPPORT.md` mục 2). Không thêm công nghệ lớn ngoài README.

## 4. Rủi ro

- Dữ liệu train tiếng Anh gần như toàn synthetic → kết luận chất lượng chỉ dựa trên tập cuộc gọi thật (E4).
- Phát hiện ngôn ngữ sai với cuộc gọi trộn Anh–Việt → có trạng thái `UNCERTAIN` + người dùng xác nhận.
- RAM Docker hiện 8 GB → có thể cần tăng.

---

## 5. Các thay đổi đề xuất cho README.md

### 5.1 Mục 1 — sơ đồ kiến trúc (dòng ~28–32)

```diff
                            +------+------+
                            |             |
-                        Whisper       NLP / Rules
+                Language Detection       |
+                           |             |
+                   Whisper (vi / en)  NLP / Rules (vi / en)
                            |             |
                            +------> Risk Engine
```

### 5.2 Mục 2 — bảng công nghệ

```diff
-| Speech-to-Text | **Whisper** | Hỗ trợ tiếng Việt tốt, có thể chạy/test local |
+| Speech-to-Text | **Whisper** | Hỗ trợ tiếng Việt (PhoWhisper) và tiếng Anh (Whisper gốc); tự phát hiện ngôn ngữ; chạy/test local |
```

### 5.3 Mục 3 — Mobile, phạm vi chính

```diff
 - Ghi âm hoặc upload audio.
+- Hệ thống tự nhận biết cuộc gọi tiếng Việt hay tiếng Anh; người dùng có thể chọn ngôn ngữ thủ công và xác nhận khi hệ thống không chắc chắn.
 - Gửi yêu cầu phân tích cuộc gọi.
```

### 5.4 Mục 4 — Admin Web, phạm vi chính

```diff
 - Xem chi tiết kết quả phân tích.
+- Lọc và thống kê kết quả phân tích theo ngôn ngữ cuộc gọi (tiếng Việt / tiếng Anh).
```

### 5.5 Mục 6 — Database (thêm sau danh sách bảng)

```diff
+Mỗi cuộc gọi lưu ngôn ngữ đã dùng để phân tích (`vi` hoặc `en`) và nguồn của giá trị đó
+(người dùng chọn / hệ thống tự phát hiện). Dữ liệu cũ mặc định là `vi`.
```

### 5.6 Mục 8 — AI Pipeline

```diff
 Audio
   |
   v
 FFmpeg
   |
   v
+Language Detection (vi / en)
+  |
+  v
 Whisper
   |
   v
 Transcript
```

```diff
 ### Whisper

-Chuyển audio tiếng Việt thành transcript để AI tiếp tục phân tích.
+Chuyển audio tiếng Việt hoặc tiếng Anh thành transcript để AI tiếp tục phân tích.
+Tiếng Việt dùng model Whisper huấn luyện thêm cho tiếng Việt (PhoWhisper); tiếng Anh dùng model Whisper gốc.
+
+### Language Detection
+
+Trước khi nhận dạng, hệ thống xác định ngôn ngữ của cuộc gọi bằng một model Whisper đa ngôn ngữ nhỏ.
+Khi không đủ chắc chắn, kết quả được đánh dấu để người dùng xác nhận; người dùng luôn có thể chọn ngôn ngữ thủ công.
```

```diff
 Rule Engine phù hợp với các pattern dễ xác định và có ưu điểm là dễ giải thích.
+
+Rule Engine có bộ luật riêng cho tiếng Việt và tiếng Anh, cùng dùng một danh sách indicator.
```

```diff
-Có thể nghiên cứu các model phù hợp tiếng Việt như **PhoBERT**.
+Có thể nghiên cứu các model phù hợp tiếng Việt như **PhoBERT**.
+
+Với tiếng Anh, dùng một NLP Model riêng (ví dụ DeBERTa-v3 / RoBERTa) được fine-tune trên dữ liệu tiếng Anh;
+model tiếng Việt và tiếng Anh được huấn luyện, đánh giá và báo cáo metric tách biệt.
```

### 5.7 Mục 9 — Risk Engine

```diff
 Các ngưỡng này cần được điều chỉnh sau khi AI Team đánh giá trên dataset thực tế.
+Công thức dùng chung cho mọi ngôn ngữ; ngưỡng và trọng số được hiệu chỉnh riêng cho từng ngôn ngữ.
```

### 5.8 Mục 10 — API Contract

```diff
 {
   "transcript": "...",
+  "language": "en",
+  "languageSource": "AUTO",
   "riskScore": 85,
```

### 5.9 Mục 11 — Testing

```diff
 Các metric AI cần theo dõi:
+(báo cáo riêng cho từng ngôn ngữ)
```

### 5.10 Mục 16 — Stack chốt

```diff
 Speech-to-Text:
-Whisper
+Whisper (PhoWhisper cho tiếng Việt, Whisper gốc cho tiếng Anh, tự phát hiện ngôn ngữ)
```

---

## 6. Kiểm tra: requirement cũ có bị mất không

| Requirement hiện có trong README | Sau thay đổi | Ghi chú |
|---|---|---|
| Kiến trúc Client–Server + Modular Monolith + AI service riêng | Còn nguyên | |
| Stack §2 / §16 | Còn nguyên | chỉ mở rộng mô tả dòng Whisper |
| Mobile §3, Admin §4 | Còn nguyên | thêm 1 dòng mỗi mục |
| Backend modules §5 | Còn nguyên | không thêm module |
| 12 bảng DB §6 | Còn nguyên | thêm cột qua Flyway |
| MinIO §7 | Còn nguyên | |
| Pipeline §8 (FFmpeg → Whisper → Rule + NLP → Risk) | Còn nguyên | thêm bước phát hiện ngôn ngữ trước Whisper |
| Whisper hỗ trợ tiếng Việt | Còn nguyên | PhoWhisper giữ nguyên làm model tiếng Việt |
| 6 indicator của Rule Engine | Còn nguyên | dùng chung cho tiếng Anh |
| PhoBERT cho tiếng Việt | Còn nguyên | |
| Risk Engine + ngưỡng 0–29 / 30–59 / 60–100 | Còn nguyên | ngưỡng tiếng Anh hiệu chỉnh riêng khi có bằng chứng |
| API contract §10 | Còn nguyên | chỉ thêm trường tùy chọn |
| Testing §11, Docker §12, Git §13, AWS §15 | Còn nguyên | |

Không requirement nào bị xóa hoặc đổi nghĩa.

---

## 7. Việc khác đã làm trong E0

Sửa đường dẫn cũ `D:/Capstone2/ai` → `E:/Captonse2/Voice-Phishing/ivpds-backend/ai` (chỉ trong comment và tài liệu, không đổi logic):
16 file trong `ai/` (28 chỗ) + `docs/PROMPT_MOBILE.md` (2 chỗ). Kiểm tra: `python -m py_compile` 13 file .py trong image `ivpds/ai:dev` → exit 0; `rg "Capstone2"` không còn chỗ nào ngoài tài liệu kế hoạch.

## 8. Phát hiện khi kiểm tra môi trường

- Image local chỉ có `ivpds/ai:dev`; **chưa có** `ivpds/ai:test` và `ivpds/train:dev` mà các lệnh trong `training/README.md` dùng → sẽ build ở E1/E2/E8 khi cần.
- Chạy lệnh `docker run -w /work` từ **Git Bash** bị đổi đường dẫn thành `D:/App/Git/Git/work` → phải đặt `MSYS_NO_PATHCONV=1`. Chạy từ **PowerShell** không bị.

---

## TRẠNG THÁI: ĐÃ DUYỆT (APPROVE README, 2026-12-07) — đã áp dụng vào README.md

Trả lời một trong:
- `APPROVE README` → tôi áp dụng đúng các thay đổi mục 5 vào README.md.
- `APPROVE README với sửa: ...` → ghi phần muốn đổi.
- `REJECT`.
